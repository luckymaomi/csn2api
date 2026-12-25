from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

from csn2api_runtime.batch_reset import apply_batch_reset

from .exporter import ResultExporter
from .input_data import read_input
from .models import Event, InputIssue, InputPayload, QueryRecord
from .portal_client import PortalClient, PortalSessionExpired
from .runner import BatchRunner
from .session_keepalive import random_keepalive_interval


RunnerFactory = Callable[..., BatchRunner]
ExporterFactory = Callable[..., ResultExporter]


class RunManager:
    def __init__(
        self,
        app_directory: Path,
        client: PortalClient | None = None,
        runner_factory: RunnerFactory = BatchRunner,
        exporter_factory: ExporterFactory = ResultExporter,
        keepalive_interval_factory: Callable[[], int] = random_keepalive_interval,
    ):
        self.app_directory = app_directory.resolve()
        self.client = client or PortalClient(keepalive_interval_factory=keepalive_interval_factory)
        keepalive = getattr(self.client, "keepalive", None)
        if keepalive is not None and client is not None:
            keepalive.interval_factory = keepalive_interval_factory
        self.runner_factory = runner_factory
        self.exporter_factory = exporter_factory
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._paths: dict[str, Path] = {}
        self._state = self._initial_state()

    def _initial_state(self) -> dict[str, object]:
        return {
            "phase": "waiting_credentials",
            "message": "等待验证登录 Cookie",
            "queryMode": "按输入顺序逐人查询",
            "session": {
                "verified": False,
                "verifiedAt": "",
                "cookieCount": 0,
                "identity": None,
                "keepAlive": self.client.keepalive.status(False) if hasattr(self.client, "keepalive") else {},
            },
            "checks": {
                "data": {
                    "checked": False,
                    "ok": False,
                    "validCount": 0,
                    "invalidCount": 0,
                    "errors": [],
                }
            },
            "progress": {"total": 0, "completed": 0, "success": 0, "failed": 0, "current": ""},
            "logs": [],
            "results": [],
            "downloads": {"excel": False, "report": False, "json": False},
        }

    def _is_running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _start_keepalive(self) -> None:
        keepalive = getattr(self.client, "keepalive", None)
        check = getattr(self.client, "check_session", None)
        if keepalive is None or not callable(check):
            return
        keepalive.record_success()
        keepalive.start(check, lambda error: isinstance(error, PortalSessionExpired), self._handle_keepalive_expired)

    def _stop_keepalive(self) -> None:
        keepalive = getattr(self.client, "keepalive", None)
        if keepalive is not None:
            keepalive.stop()

    def _handle_keepalive_expired(self) -> None:
        invalidate = getattr(self.client, "invalidate_credentials", None)
        if callable(invalidate):
            invalidate()
        with self._lock:
            self._stop_event.set()
            self._set_unverified()
            self._state["phase"] = "session_expired"
            self._state["message"] = "保活检查发现登录 Cookie 已失效，已停止后续查询"
            self._append_log("error", str(self._state["message"]))

    def _append_log(self, level: str, message: str) -> None:
        self._state["logs"].append(  # type: ignore[union-attr]
            {"level": level, "message": message, "time": datetime.now().strftime("%H:%M:%S")}
        )

    def _set_unverified(self) -> None:
        self._state["session"] = {
            "verified": False,
            "verifiedAt": "",
            "cookieCount": 0,
            "identity": None,
        }

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            state = copy.deepcopy(self._state)
            session = state.get("session")
            keepalive = getattr(self.client, "keepalive", None)
            if isinstance(session, dict) and keepalive is not None:
                session["keepAlive"] = keepalive.status(bool(session.get("verified")))
            running = self._is_running()
            verified = bool(state["session"]["verified"])  # type: ignore[index]
            state.update(
                {
                    "canVerify": not running,
                    "canCheckData": verified and not running,
                    "canRun": verified and not running,
                    "canStop": running,
                    "canReset": True,
                    "canReuseSession": verified and not running,
                }
            )
            return state

    def verify_credentials(self, credential_text: str) -> dict[str, object]:
        with self._lock:
            if self._is_running():
                raise RuntimeError("查询运行中，不能更换登录 Cookie")
            self._state["phase"] = "verifying_credentials"
            self._state["message"] = "正在验证登录 Cookie"
            self._append_log("info", "正在连接飞行门户技术资料查询页")
        self._stop_keepalive()
        try:
            summary = self.client.load_credentials(credential_text)
        except Exception as error:
            with self._lock:
                self.client.clear_credentials()
                self._set_unverified()
                self._state["phase"] = "waiting_credentials"
                self._state["message"] = str(error)
                self._append_log("error", str(error))
            raise
        with self._lock:
            self._state["session"] = {
                "verified": True,
                "verifiedAt": summary["verifiedAt"],
                "cookieCount": summary["cookieCount"],
                "identity": summary.get("identity"),
            }
            self._start_keepalive()
            self._state["phase"] = "credentials_ready"
            self._state["message"] = "登录 Cookie 有效，纯 HTTP 查询接口已就绪"
            self._append_log("success", str(self._state["message"]))
            state = self.snapshot()
            credentials = str(getattr(self.client, "copyable_credentials", "") or "")
            if credentials:
                state["credentials"] = credentials
            return state

    def _require_session(self) -> None:
        if not self._state["session"]["verified"]:  # type: ignore[index]
            raise RuntimeError("请先验证登录 Cookie")
        self.client.require_credentials()

    def check_data(self, payload: InputPayload) -> dict[str, object]:
        with self._lock:
            if self._is_running():
                raise RuntimeError("查询运行中，不能检查另一批数据")
            self._require_session()
            self._state["phase"] = "checking_data"
            self._state["message"] = "正在检查查询数据"
            self._append_log("info", "开始数据健康检查")
        records, issues = read_input(payload)
        errors = [str(issue) for issue in issues]
        with self._lock:
            check = {
                "checked": True,
                "ok": bool(records),
                "validCount": len(records),
                "invalidCount": len(issues),
                "errors": errors,
            }
            self._state["checks"] = {"data": check}
            self._state["phase"] = "data_checked"
            self._state["message"] = f"数据检查完成：有效 {len(records)} 条，无效 {len(issues)} 条"
            self._append_log("success" if records else "warning", str(self._state["message"]))
            for error in errors:
                self._append_log("warning", error)
            return self.snapshot()

    def _handle_event(self, event: Event) -> None:
        with self._lock:
            event_type = event.get("type")
            if event_type == "progress":
                self._state["progress"] = {
                    key: event.get(key, "" if key == "current" else 0)
                    for key in ("total", "completed", "success", "failed", "current")
                }
            elif event_type == "record_result":
                self._state["results"].append(  # type: ignore[union-attr]
                    {key: value for key, value in event.items() if key != "type"}
                )
            elif event_type == "log":
                self._append_log(str(event.get("level", "info")), str(event.get("message", "")))
            elif event_type == "result":
                self._paths = {
                    "excel": Path(str(event.get("excel", ""))),
                    "report": Path(str(event.get("report", ""))),
                    "json": Path(str(event.get("json", ""))),
                }
                self._state["downloads"] = {
                    "excel": bool(event.get("excel")),
                    "report": False,
                    "json": bool(event.get("json")),
                }

    def _worker(self, records: list[QueryRecord], issues: list[InputIssue], payload: InputPayload, run_id: str) -> None:
        exporter = self.exporter_factory(self.app_directory / "results" / run_id, run_id)
        runner = self.runner_factory(
            portal=self.client,
            exporter=exporter,
            stop_event=self._stop_event,
            emit=self._handle_event,
        )
        try:
            result = runner.run(records, issues)
            paths = exporter.finalize(
                total=result.total,
                success=result.success,
                failed=result.failed,
                input_errors=len(issues),
                interrupted=result.interrupted,
                input_source=payload.excel_name or "粘贴输入",
            )
            with self._lock:
                self._paths = {"excel": paths.excel, "report": paths.report, "json": paths.json}
                self._state["downloads"] = {"excel": True, "report": True, "json": True}
                self._state["progress"].update(  # type: ignore[union-attr]
                    {"success": result.success, "failed": result.failed, "current": ""}
                )
                if result.session_expired:
                    self.client.clear_credentials()
                    self._set_unverified()
                    self._state["phase"] = "failed"
                    self._state["message"] = "登录 Cookie 已失效，已停止派发后续人员并保存当前结果"
                    level = "error"
                elif result.interrupted:
                    self._state["phase"] = "terminated"
                    self._state["message"] = "查询已终止，当前结果已保存"
                    level = "warning"
                else:
                    self._state["phase"] = "completed"
                    self._state["message"] = f"查询完成：成功 {result.success}，失败 {result.failed}"
                    level = "success"
                self._append_log(level, str(self._state["message"]))
        except Exception as error:
            with self._lock:
                self._state["phase"] = "failed"
                self._state["message"] = f"批次查询失败：{error}"
                self._append_log("error", str(self._state["message"]))

    def run(self, payload: InputPayload) -> dict[str, object]:
        with self._lock:
            if self._is_running():
                raise RuntimeError("已有批次正在查询")
            self._require_session()
        records, issues = read_input(payload)
        if not records:
            raise ValueError("没有可查询的有效人员")
        run_id = f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"
        errors = [str(issue) for issue in issues]
        with self._lock:
            self._stop_event = threading.Event()
            self._paths = {}
            self._state.update(
                {
                    "phase": "running",
                    "message": f"开始查询 {len(records)} 人",
                    "runId": run_id,
                    "progress": {"total": len(records), "completed": 0, "success": 0, "failed": 0, "current": ""},
                    "results": [],
                    "logs": [],
                    "downloads": {"excel": False, "report": False, "json": False},
                    "checks": {
                        "data": {
                            "checked": True,
                            "ok": True,
                            "validCount": len(records),
                            "invalidCount": len(issues),
                            "errors": errors,
                        }
                    },
                }
            )
            self._append_log("info", str(self._state["message"]))
            for error in errors:
                self._append_log("warning", f"跳过无效数据：{error}")
            self._thread = threading.Thread(
                target=self._worker,
                args=(records, issues, payload, run_id),
                name="http-qualification-query-runner",
                daemon=True,
            )
            self._thread.start()
            return self.snapshot()

    def start(self, credential_text: str, payload: InputPayload) -> dict[str, object]:
        if credential_text.strip():
            self.verify_credentials(credential_text)
        with self._lock:
            self._require_session()
        self.check_data(payload)
        return self.run(payload)

    def stop(self) -> dict[str, object]:
        with self._lock:
            if not self._is_running():
                self._state["phase"] = "terminated"
                self._state["message"] = "当前没有运行中的查询"
                return self.snapshot()
            self._state["phase"] = "stopping"
            self._state["message"] = "已请求终止；当前 HTTP 请求结束后不再查询下一人"
            self._append_log("warning", str(self._state["message"]))
            self._stop_event.set()
            return self.snapshot()

    def reset_batch(self) -> dict[str, object]:
        if self._is_running():
            with self._lock:
                self._stop_event.set()
                thread = self._thread
            if thread is not None:
                thread.join(timeout=35)
        with self._lock:
            session = self._state.get("session")
            self._state = apply_batch_reset(
                self._initial_state(),
                session if isinstance(session, dict) else None,
            )
            self._paths = {}
            self._thread = None
            self._stop_event = threading.Event()
            return self.snapshot()

    def download_path(self, kind: str) -> Path | None:
        with self._lock:
            path = self._paths.get(kind)
            return path if path and path.is_file() else None

    def shutdown(self) -> None:
        with self._lock:
            self._stop_event.set()
            thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=35)
        self._stop_keepalive()
        self.client.close()
