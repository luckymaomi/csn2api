from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime
from pathlib import Path

from csn2api_runtime.batch_reset import apply_batch_reset
from csn2api_runtime.shared_sessions import keepalive_status_for

from .exporter import BASE_HEADERS, ResultExporter, build_export_row
from .portal_client import PortalClient, PortalSessionExpired


MODE_LABELS = {
    "all": "全部（机长+副驾驶）",
    "pic": "机长 PC-PIC",
    "cp": "副驾驶 PC-CP",
}


class RunManager:
    def __init__(self, app_directory: Path, client: PortalClient | None = None) -> None:
        self.app_directory = app_directory.resolve()
        self.client = client or PortalClient()
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._path: Path | None = None
        self._preview_headers = list(BASE_HEADERS)
        self._preview_rows: list[dict[str, str]] = []
        self._preview_version = 0
        self._state: dict[str, object] = self._initial_state()

    def _initial_state(self) -> dict[str, object]:
        return {
            "phase": "waiting_credentials",
            "message": "等待验证登录凭据",
            "mode": "all",
            "session": {
                "verified": False,
                "verifiedAt": "",
                "cookieCount": 0,
                "identity": None,
                "keepAlive": keepalive_status_for(self.client, False),
            },
            "progress": {"total": 0, "completed": 0, "success": 0, "failed": 0, "current": ""},
            "logs": [],
            "resultTable": {"total": 0, "version": 0},
            "downloads": {"excel": False},
            "totalFromServer": 0,
        }

    def _running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def _log(self, level: str, message: str) -> None:
        self._state["logs"].append(  # type: ignore[union-attr]
            {"level": level, "message": message, "time": datetime.now().strftime("%H:%M:%S")}
        )

    def _set_unverified(self) -> None:
        self._state["session"] = {"verified": False, "verifiedAt": "", "cookieCount": 0, "identity": None}

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            state = copy.deepcopy(self._state)
            session = state.get("session")
            if isinstance(session, dict):
                session["keepAlive"] = keepalive_status_for(self.client, bool(session.get("verified")))
            verified = bool(session and session.get("verified"))
            state.update({
                "canVerify": not self._running(),
                "canRun": verified and not self._running(),
                "canStop": self._running(),
                "canReset": True,
            })
            return state

    def verify_credentials(self, text: str) -> dict[str, object]:
        with self._lock:
            if self._running():
                raise RuntimeError("任务运行中，不能更换凭据")
            self._state["phase"], self._state["message"] = "verifying_credentials", "正在验证菊芳登录凭据"
        try:
            summary = self.client.load_credentials(text)
        except Exception as error:
            with self._lock:
                self._set_unverified()
                self._state["phase"], self._state["message"] = "waiting_credentials", str(error)
                self._log("error", str(error))
            raise
        with self._lock:
            self._state["session"] = {
                "verified": True,
                "verifiedAt": summary["verifiedAt"],
                "cookieCount": summary["cookieCount"],
                "identity": None,
            }
            self._state["totalFromServer"] = summary.get("total", 0)
            self._state["phase"] = "credentials_ready"
            self._state["message"] = f"凭据有效，人员列表探针报告 {summary.get('total', 0)} 人"
            self._log("success", str(self._state["message"]))
            state = self.snapshot()
            state["credentials"] = self.client.copyable_credentials
            return state

    def _persist(self, exporter: ResultExporter, index: int, row: dict[str, str]) -> None:
        exporter.append(row)
        preview = build_export_row(index, row)
        with self._lock:
            self._preview_rows.append(preview)
            self._preview_version += 1
            self._state["resultTable"] = {"total": len(self._preview_rows), "version": self._preview_version}

    def _worker(self, run_id: str, mode: str) -> None:
        exporter = ResultExporter(self.app_directory / "results" / run_id, run_id)
        try:
            def on_page(page: int, count: int, total: int) -> None:
                if self._stop_event.is_set():
                    return
                with self._lock:
                    self._state["progress"] = {
                        "total": total,
                        "completed": 0,
                        "success": 0,
                        "failed": 0,
                        "current": f"分页拉取第 {page} 页（本页 {count} / 合计 {total}）",
                    }

            rows, reported = self.client.fetch_export_rows(mode, on_page=on_page)
            if self._stop_event.is_set():
                with self._lock:
                    self._state["phase"] = "terminated"
                    self._state["message"] = "任务已终止，未写出结果"
                    self._log("warning", str(self._state["message"]))
                return

            with self._lock:
                self._path = exporter.path
                self._state["progress"] = {
                    "total": len(rows),
                    "completed": 0,
                    "success": 0,
                    "failed": 0,
                    "current": "正在写入 Excel",
                }
                self._log("info", f"列表拉取完成：接口合计 {reported}，展开行数 {len(rows)}")

            for index, row in enumerate(rows, 1):
                if self._stop_event.is_set():
                    break
                self._persist(exporter, index, row)
                with self._lock:
                    self._state["progress"] = {
                        "total": len(rows),
                        "completed": index,
                        "success": index,
                        "failed": 0,
                        "current": row.get("被检查人") or str(index),
                    }

            path = exporter.finalize()
            with self._lock:
                self._path = path
                completed = len(self._preview_rows)
                self._state["progress"] = {
                    "total": len(rows),
                    "completed": completed,
                    "success": completed,
                    "failed": 0,
                    "current": "",
                }
                self._state["downloads"] = {"excel": completed > 0}
                if self._stop_event.is_set():
                    self._state["phase"] = "terminated"
                    self._state["message"] = f"任务已终止，已保存 {completed} 行"
                else:
                    self._state["phase"] = "completed"
                    self._state["message"] = f"拉取完成：写出 {completed} 行（接口合计 {reported}）"
                self._log("success", str(self._state["message"]))
        except PortalSessionExpired as error:
            self.client.invalidate_credentials()
            with self._lock:
                self._set_unverified()
                self._state["phase"] = "session_expired"
                self._state["message"] = str(error)
                self._log("error", str(error))
        except Exception as error:
            with self._lock:
                self._state["phase"] = "failed"
                self._state["message"] = f"批次失败：{error}"
                self._log("error", str(self._state["message"]))

    def run(self, mode: str = "all") -> dict[str, object]:
        normalized = (mode or "all").strip().lower() or "all"
        if normalized not in MODE_LABELS:
            raise ValueError("熟练检查范围只能是全部／机长／副驾驶")
        with self._lock:
            if self._running():
                raise RuntimeError("已有任务运行中")
            session = self._state.get("session")
            if not isinstance(session, dict) or not session.get("verified"):
                raise RuntimeError("请先验证登录凭据")
            run_id = f"{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:8]}"
            self._stop_event = threading.Event()
            self._path = None
            self._preview_headers = list(BASE_HEADERS)
            self._preview_rows = []
            self._preview_version = 0
            self._state.update({
                "phase": "running",
                "message": f"开始拉取熟练检查：{MODE_LABELS[normalized]}",
                "mode": normalized,
                "progress": {"total": 0, "completed": 0, "success": 0, "failed": 0, "current": "正在准备分页"},
                "resultTable": {"total": 0, "version": 0},
                "downloads": {"excel": False},
                "runId": run_id,
                "logs": [],
            })
            self._log("info", str(self._state["message"]))
            self._thread = threading.Thread(
                target=self._worker,
                args=(run_id, normalized),
                name="caac-pc-check-runner",
                daemon=True,
            )
            self._thread.start()
            return self.snapshot()

    def results_page(self, offset: int = 0, limit: int = 50) -> dict[str, object]:
        safe_offset = max(0, int(offset))
        safe_limit = max(1, min(200, int(limit)))
        with self._lock:
            return {
                "columns": list(self._preview_headers),
                "rows": copy.deepcopy(self._preview_rows[safe_offset:safe_offset + safe_limit]),
                "offset": safe_offset,
                "limit": safe_limit,
                "total": len(self._preview_rows),
                "version": self._preview_version,
            }

    def stop(self) -> dict[str, object]:
        with self._lock:
            self._stop_event.set()
            if not self._running():
                self._state["phase"], self._state["message"] = "terminated", "当前没有运行中的任务"
            else:
                self._state["phase"], self._state["message"] = "stopping", "正在停止后续请求"
            return self.snapshot()

    def reset_batch(self) -> dict[str, object]:
        if self._running():
            with self._lock:
                self._stop_event.set()
                thread = self._thread
            if thread is not None:
                thread.join(timeout=35)
        with self._lock:
            session = self._state.get("session")
            total_from_server = self._state.get("totalFromServer", 0)
            self._state = apply_batch_reset(
                self._initial_state(),
                session if isinstance(session, dict) else None,
                preserve={"totalFromServer": total_from_server} if total_from_server else None,
            )
            self._path = None
            self._preview_headers = list(BASE_HEADERS)
            self._preview_rows = []
            self._preview_version = 0
            self._thread = None
            self._stop_event = threading.Event()
            return self.snapshot()

    def download_path(self) -> Path | None:
        with self._lock:
            return self._path if self._path and self._path.is_file() else None

    def shutdown(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=35)
        self.client.close()
