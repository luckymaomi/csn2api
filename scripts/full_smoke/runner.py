"""编排：起 start_all → 灌凭据 → 按系统分派用例 → 落盘汇总。"""

from __future__ import annotations

import socket
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Mapping

from .cases import caac, lock, oa, portal, soc
from .credentials import SYSTEM_IDS
from .dates import LockWindow, build_lock_window
from .http_util import post_json
from .report import CaseResult, SmokeReport, redact


ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class SmokeConfig:
    credentials: Mapping[str, str]
    staff_number: str = "298838"
    staff_name: str = "桂宇博"
    include_lock: bool = True
    lock_window: LockWindow | None = None
    build: bool = False
    report_path: Path | None = None


def _ensure_import_paths() -> None:
    shared = ROOT / "public" / "tool" / "app" / "_shared"
    scripts = ROOT / "scripts"
    for path in (ROOT, shared, scripts):
        value = str(path)
        if value not in sys.path:
            sys.path.insert(0, value)


def _create_runtime(build: bool):
    _ensure_import_paths()
    from start_all import build_dist, close_runtime, create_runtime

    dist_root = ROOT / "dist"
    if build or not (dist_root / "runtime-tools.json").is_file():
        build_dist(ROOT)
    if not (dist_root / "runtime-tools.json").is_file():
        raise RuntimeError("缺少 dist/runtime-tools.json，请先构建")
    supervisor, gateway = create_runtime(
        dist_root,
        host="127.0.0.1",
        port=0,
        idle_timeout_seconds=3600,
    )
    return supervisor, gateway, close_runtime


def _import_credentials(base_url: str, credentials: Mapping[str, str]) -> dict[str, object]:
    systems = [
        {"systemId": system_id, "credentials": value}
        for system_id, value in credentials.items()
        if value
    ]
    bundle = {
        "format": "csn2api-cookie-bundle",
        "schemaVersion": 1,
        "systems": systems,
    }
    return post_json(base_url, "/__runtime__/credentials", bundle, timeout=180)


def run_full_smoke(config: SmokeConfig) -> int:
    report = SmokeReport()
    report.meta = {
        "staffNumber": config.staff_number,
        "staffName": config.staff_name,
        "includeLock": config.include_lock,
        "systemsProvided": sorted(
            system_id for system_id, value in config.credentials.items() if value
        ),
    }
    window = config.lock_window or build_lock_window()
    if config.include_lock:
        report.meta["lockWindow"] = window.label

    provided = {system_id for system_id, value in config.credentials.items() if value}
    for system_id, label in SYSTEM_IDS:
        if system_id not in provided:
            report.add(
                CaseResult(
                    system_id,
                    "credentials",
                    "SKIP",
                    f"未提供 {label} 凭据",
                    0.0,
                )
            )

    if not provided:
        print("没有任何系统凭据，无法冒烟。")
        report_path = config.report_path or (ROOT / "_tmp" / "full_smoke_result.json")
        report.write_json(report_path)
        print(f"结果已写：{report_path}")
        return 2

    supervisor = None
    gateway = None
    server_thread: threading.Thread | None = None
    close_runtime = None
    temp_dirs: list[TemporaryDirectory] = []
    try:
        supervisor, gateway, close_runtime = _create_runtime(config.build)
        server_thread = threading.Thread(
            target=gateway.serve_forever,
            name="full-smoke-gateway",
            daemon=True,
        )
        server_thread.start()
        base_url = f"http://127.0.0.1:{gateway.server_address[1]}"
        report.meta["baseUrl"] = base_url
        print(f"统一入口已起：{base_url}")

        for entry, target in supervisor.targets.items():
            manager = getattr(getattr(target, "server", None), "run_manager", None)
            if manager is None:
                continue
            temp = TemporaryDirectory(prefix=f"full-smoke-{entry}-")
            temp_dirs.append(temp)
            if hasattr(manager, "app_directory"):
                manager.app_directory = Path(temp.name)
            elif hasattr(manager, "output_directory"):
                manager.output_directory = Path(temp.name)

        loaded = _import_credentials(base_url, config.credentials)
        imported = set(loaded.get("imported") or [])
        failed = loaded.get("failed") or []
        report.meta["imported"] = sorted(imported)
        if failed:
            report.meta["importFailed"] = [
                {"systemId": item.get("systemId"), "error": redact(item.get("error"))}
                for item in failed
                if isinstance(item, dict)
            ]
        print(f"账号池导入：{', '.join(sorted(imported)) or '无'}")

        staff = (config.staff_number, config.staff_name)
        if "flight-portal" in imported:
            portal.run_readonly(base_url, report, staff)
            if config.include_lock:
                print(f"锁班窗口：{window.label}")
                lock.run_write(base_url, report, staff, window)
            else:
                report.add(
                    CaseResult(
                        "flight-portal",
                        "app.lock-entry.write",
                        "SKIP",
                        "本轮未授权锁班写操作",
                        0.0,
                    )
                )
        if "caac-fsop" in imported:
            caac.run_readonly(base_url, report, staff)
        if "oa" in imported:
            oa.run_readonly(base_url, report)
        if "soc" in imported:
            soc.run_readonly(base_url, report)

    except Exception as error:  # noqa: BLE001
        report.add(CaseResult("runtime", "start_all", "FAIL", redact(error), 0.0))
    finally:
        if gateway is not None and server_thread is not None:
            try:
                gateway.shutdown()
            except Exception:
                pass
            server_thread.join(timeout=8)
        if supervisor is not None and gateway is not None and close_runtime is not None:
            try:
                close_runtime(supervisor, gateway)
            except Exception:
                pass
        elif gateway is not None:
            try:
                gateway.server_close()
            except Exception:
                pass
        elif supervisor is not None:
            try:
                supervisor.stop_all()
            except Exception:
                pass
        for temp in temp_dirs:
            try:
                temp.cleanup()
            except Exception:
                pass
        if gateway is not None:
            try:
                address = gateway.server_address
                with socket.socket() as probe:
                    probe.settimeout(1)
                    if probe.connect_ex(address) == 0:
                        print("清理异常：统一网关端口仍在监听")
            except Exception:
                pass

    report_path = config.report_path or (ROOT / "_tmp" / "full_smoke_result.json")
    report.write_json(report_path)
    print(
        f"\n汇总 PASS={report.passed} FAIL={report.failed} SKIP={report.skipped} → {report_path}"
    )
    return report.exit_code()
