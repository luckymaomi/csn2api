"""菊芳／局方只读冒烟：名单、详情、按姓名导出工作台。"""

from __future__ import annotations

import base64
from io import BytesIO

from ..report import SmokeReport
from ._common import Staff, execute_api, post_app, require_ready, timed, wait_app


def run_readonly(base_url: str, report: SmokeReport, staff: Staff) -> None:
    _staff_number, staff_name = staff

    def session() -> str:
        session = require_ready(base_url, "caac-fsop")
        return f"ready cookieCount={session.get('cookieCount')}"

    timed(report, "caac-fsop", "account-pool.ready", session)

    def pilot_list() -> str:
        value = execute_api(base_url, "caac-pilot-export.pilot-list", {"page": 1, "rows": 5})
        return f"HTTP {value.get('status')}"

    timed(report, "caac-fsop", "api.pilot-list", pilot_list)

    def pilot_detail() -> str:
        value = execute_api(
            base_url,
            "caac-pilot-export.pilot-detail",
            {"pilotname": staff_name, "archiveNo": ""},
        )
        return f"HTTP {value.get('status')} name={staff_name}"

    timed(report, "caac-fsop", "api.pilot-detail", pilot_detail)

    def export_app() -> str:
        from openpyxl import Workbook

        entry = "http-caac-pilot-export-helper"
        workbook = Workbook()
        try:
            sheet = workbook.active
            sheet.append(["姓名", "档案号"])
            sheet.append([staff_name, ""])
            buffer = BytesIO()
            workbook.save(buffer)
            content = buffer.getvalue()
        finally:
            workbook.close()
        payload = {
            "mode": "selected",
            "excelName": "full-smoke-caac.xlsx",
            "excelBase64": base64.b64encode(content).decode("ascii"),
        }
        post_app(base_url, entry, "/api/check-data", payload)
        post_app(base_url, entry, "/api/run", payload)
        state = wait_app(base_url, entry, timeout_seconds=900)
        if state.get("phase") != "completed":
            raise RuntimeError(f"菊芳导出未完成：phase={state.get('phase')} {state.get('message')}")
        success = int((state.get("progress") or {}).get("success") or 0)
        return f"phase=completed success={success}"

    timed(report, "caac-fsop", "app.pilot-export.selected", export_app)
