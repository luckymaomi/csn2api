"""用例共用：计时落结果、账号池就绪、API／工作台请求。"""

from __future__ import annotations

import time
from typing import Any, Callable

from ..http_util import app_path, get_json, post_json, wait_phase
from ..report import CaseResult, SmokeReport, redact


Staff = tuple[str, str]  # (员工号, 姓名)


def timed(
    report: SmokeReport,
    system: str,
    name: str,
    fn: Callable[[], str],
    *,
    write: bool = False,
) -> None:
    started = time.perf_counter()
    try:
        detail = fn()
        report.add(
            CaseResult(
                system,
                name,
                "PASS",
                detail,
                round(time.perf_counter() - started, 2),
                write=write,
            )
        )
    except Exception as error:  # noqa: BLE001 - 单项失败继续跑后面的
        report.add(
            CaseResult(
                system,
                name,
                "FAIL",
                redact(error),
                round(time.perf_counter() - started, 2),
                write=write,
            )
        )


def skip(report: SmokeReport, system: str, name: str, reason: str) -> None:
    report.add(CaseResult(system, name, "SKIP", reason, 0.0))


def require_ready(base_url: str, system_id: str) -> dict[str, Any]:
    sessions = get_json(base_url, "/__runtime__/sessions")
    session = (sessions.get("sessions") or {}).get(system_id) or {}
    if session.get("ready") is not True:
        raise RuntimeError(f"账号池未就绪：{system_id}")
    return session


def execute_api(base_url: str, endpoint_id: str, parameters: dict[str, object]) -> dict[str, Any]:
    return post_json(
        base_url,
        "/api-docs/api/execute",
        {"endpointId": endpoint_id, "parameters": parameters},
        timeout=180,
    )


def wait_app(base_url: str, entry: str, *, timeout_seconds: float = 600) -> dict[str, Any]:
    return wait_phase(base_url, app_path(entry, "/api/status"), timeout_seconds=timeout_seconds)


def post_app(base_url: str, entry: str, suffix: str, payload: dict[str, object], *, timeout: float = 120) -> dict[str, Any]:
    return post_json(base_url, app_path(entry, suffix), payload, timeout=timeout)


def get_app(base_url: str, entry: str, suffix: str) -> dict[str, Any]:
    return get_json(base_url, app_path(entry, suffix))
