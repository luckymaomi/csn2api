"""Verify API and workbench traffic through the start_all shared runtime."""

from __future__ import annotations

import socket
import sys
import threading
import time
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import requests

from .common import ROOT, redact

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _json_response(response: requests.Response, label: str) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as error:
        raise RuntimeError(f"{label} 未返回 JSON") from error
    if response.status_code != 200 or not isinstance(payload, dict):
        raise RuntimeError(f"{label} 返回 HTTP {response.status_code}")
    return payload


def _post(base_url: str, path: str, payload: dict[str, object]) -> dict[str, Any]:
    response = requests.post(f"{base_url}{path}", json=payload, timeout=90)
    return _json_response(response, path)


def _get(base_url: str, path: str) -> dict[str, Any]:
    response = requests.get(f"{base_url}{path}", timeout=30)
    return _json_response(response, path)


def _wait_for_workbench(base_url: str) -> dict[str, Any]:
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        state = _get(base_url, "/apps/http-flight-stats-helper/api/status")
        if state.get("phase") in {"completed", "failed", "session_expired", "partial_failure"}:
            return state
        time.sleep(0.25)
    raise TimeoutError("统一入口的工作台查询超时")


def _validate_stats(result: dict[str, Any]) -> tuple[list[str], dict[str, str]]:
    data = result.get("data")
    tables = data.get("tables") if isinstance(data, dict) else None
    if not isinstance(tables, list) or not tables or not isinstance(tables[0], dict):
        raise RuntimeError("飞行经历没有返回结构化表格")
    table = tables[0]
    columns = table.get("columns")
    rows = table.get("rows")
    if not isinstance(columns, list) or not isinstance(rows, list) or len(rows) != 1:
        raise RuntimeError("飞行经历表格结构异常")
    if "员工号" not in columns or not isinstance(rows[0], dict):
        raise RuntimeError("飞行经历结果缺少员工标识")
    return columns, rows[0]


def verify_start_all_shared(credentials: str, staff_number: str, staff_name: str) -> int:
    credentials = credentials.strip()
    if not credentials:
        print("真实验收未执行：本地凭据文件缺少 IEB 会话")
        return 2
    if not staff_number.strip() or not staff_name.strip():
        print("真实验收未执行：员工号和姓名不能为空")
        return 2

    from start_all import close_runtime, create_runtime

    dist_root = ROOT / "dist"
    supervisor = None
    gateway = None
    server_thread: threading.Thread | None = None
    stage = "启动统一运行时"
    try:
        supervisor, gateway = create_runtime(dist_root)
        server_thread = threading.Thread(
            target=gateway.serve_forever,
            name="start-all-shared-real-check",
            daemon=True,
        )
        server_thread.start()
        base_url = f"http://127.0.0.1:{gateway.server_address[1]}"
        target = supervisor.targets["http-flight-stats-helper"]
        manager = target.server.run_manager
        temp_results = TemporaryDirectory(prefix="csn2api-start-all-shared-")
        manager.app_directory = Path(temp_results.name)

        bundle = {
            "format": "csn2api-cookie-bundle",
            "schemaVersion": 1,
            "systems": [{"systemId": "flight-portal", "credentials": credentials}],
        }
        stage = "验证统一会话"
        loaded = _post(base_url, "/__runtime__/credentials", bundle)
        if loaded.get("failed") or "flight-portal" not in loaded.get("imported", []):
            errors = loaded.get("failed", [])
            detail = errors[0].get("error", "") if errors and isinstance(errors[0], dict) else "会话验证未成功"
            raise RuntimeError(f"统一会话验证失败：{redact(detail)}")

        shared_status = _get(base_url, "/__runtime__/sessions")
        session = shared_status.get("sessions", {}).get("flight-portal", {})
        if session.get("ready") is not True:
            raise RuntimeError("统一会话管理页未报告有效门户会话")

        today = date.today().isoformat()
        stage = "查询 API 飞行经历"
        api_result = _post(
            base_url,
            "/api-docs/api/execute",
            {
                "endpointId": "flight-stats.query",
                "parameters": {"staffNum": staff_number, "startStr": today, "endStr": today},
            },
        )
        api_columns, api_row = _validate_stats(api_result)

        workbench_status = _get(base_url, "/apps/http-flight-stats-helper/api/status")
        if workbench_status.get("session", {}).get("verified") is not True:
            raise RuntimeError("经历起落查询工作台没有观察到统一会话状态")
        if manager.client.protocol is not supervisor.shared_executor.adapters["flight-portal"].flight_stats:
            raise RuntimeError("经历起落查询工作台未绑定中心协议实例")

        input_payload = {
            "inputMode": "paste",
            "pastedText": f"员工号 姓名 开始日期 结束日期\n{staff_number} {staff_name} {today} {today}",
        }
        stage = "查询工作台经历起落"
        _post(base_url, "/apps/http-flight-stats-helper/api/check-data", input_payload)
        _post(base_url, "/apps/http-flight-stats-helper/api/run", input_payload)
        workbench_result = _wait_for_workbench(base_url)
        if workbench_result.get("phase") != "completed" or int(workbench_result.get("progress", {}).get("success", 0)) != 1:
            raise RuntimeError("经历起落查询工作台没有成功完成单人查询")
        result_rows = workbench_result.get("results", [])
        if not result_rows:
            raise RuntimeError("经历起落查询工作台没有返回查询结果")
        app_result = result_rows[0]
        app_columns = app_result.get("headers")
        app_values = app_result.get("values")
        if (app_columns, app_values) != (api_columns, api_row):
            raise RuntimeError("API 与工作台的经历起落结果不一致")

        print(f"[start_all] 统一会话验证通过，经历起落 API 与工作台结果一致，共 {len(api_columns)} 个字段。")
        return 0
    except Exception as error:  # noqa: BLE001 - report a redacted real-verification result
        print(f"[start_all] 真实验收失败，阶段 {stage}，错误类型 {type(error).__name__}")
        return 1
    finally:
        if gateway is not None:
            if server_thread is not None:
                gateway.shutdown()
        if server_thread is not None:
            server_thread.join(timeout=5)
        if supervisor is not None and gateway is not None:
            close_runtime(supervisor, gateway)
        elif gateway is not None:
            gateway.server_close()
        elif supervisor is not None:
            supervisor.stop_all()
        if "temp_results" in locals():
            temp_results.cleanup()
        if gateway is not None:
            address = gateway.server_address
            with socket.socket() as probe:
                probe.settimeout(1)
                if probe.connect_ex(address) == 0:
                    print("[start_all] 清理异常：统一网关端口仍在监听")

