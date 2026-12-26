"""飞行门户只读冒烟：经历／明细／人员／培训／锁班类型加载。"""

from __future__ import annotations

from datetime import date, timedelta

from ..dates import recent_months
from ..report import SmokeReport
from ._common import Staff, execute_api, post_app, require_ready, timed, wait_app


def run_readonly(base_url: str, report: SmokeReport, staff: Staff) -> None:
    staff_number, staff_name = staff
    today = date.today()
    start = (today - timedelta(days=30)).isoformat()
    end = today.isoformat()

    def session() -> str:
        session = require_ready(base_url, "flight-portal")
        identity = session.get("identity") or {}
        return f"ready，登录人 {identity.get('name') or ''}({identity.get('staffNumber') or ''})"

    timed(report, "flight-portal", "account-pool.ready", session)

    def stats_api() -> str:
        value = execute_api(
            base_url,
            "flight-stats.query",
            {"staffNum": staff_number, "startStr": start, "endStr": end},
        )
        return f"HTTP {value.get('status')} endpoint={value.get('endpointId')}"

    timed(report, "flight-portal", "api.flight-stats.query", stats_api)

    def stats_app() -> str:
        entry = "http-flight-stats-helper"
        payload = {
            "inputMode": "paste",
            "pastedText": f"员工号 姓名 开始日期 结束日期\n{staff_number} {staff_name} {start} {end}",
            "scope": "all",
        }
        post_app(base_url, entry, "/api/check-data", payload)
        post_app(base_url, entry, "/api/run", payload)
        state = wait_app(base_url, entry)
        if state.get("phase") != "completed":
            raise RuntimeError(f"工作台未完成：phase={state.get('phase')} {state.get('message')}")
        success = int((state.get("progress") or {}).get("success") or 0)
        return f"phase=completed success={success}"

    timed(report, "flight-portal", "app.flight-stats.run", stats_app)

    for month in recent_months(today, 2):

        def detail_api(month: str = month) -> str:
            value = execute_api(
                base_url,
                "flight-detail.query-month",
                {"staffNum": staff_number, "staffName": staff_name, "startStr": month},
            )
            return f"{month} HTTP {value.get('status')}"

        timed(report, "flight-portal", f"api.flight-detail.{month}", detail_api)

    def detail_app() -> str:
        entry = "http-flight-detail-helper"
        months = recent_months(today, 2)
        # 工作台粘贴月份必须 YYYY/M；同一人一行起止月，不能拆成多行（会按员工号去重）
        start_month = months[0].replace("-", "/")
        end_month = months[-1].replace("-", "/")
        payload = {
            "inputMode": "paste",
            "pastedText": (
                "员工号\t姓名\t开始年月\t结束年月\n"
                f"{staff_number}\t{staff_name}\t{start_month}\t{end_month}"
            ),
        }
        checked = post_app(base_url, entry, "/api/check-data", payload)
        check = ((checked.get("checks") or {}).get("data")) or {}
        if not check.get("ok") or int(check.get("validCount") or 0) < 1:
            raise RuntimeError(f"航班明细预检失败：{check}")
        post_app(base_url, entry, "/api/run", payload)
        state = wait_app(base_url, entry)
        if state.get("phase") != "completed":
            raise RuntimeError(f"航班明细未完成：phase={state.get('phase')} {state.get('message')}")
        success = int((state.get("progress") or {}).get("success") or 0)
        return f"phase=completed success={success} months={start_month}~{end_month}"

    timed(report, "flight-portal", "app.flight-detail.run", detail_app)

    def personnel_app() -> str:
        entry = "http-qualification-query-helper"
        payload = {"inputMode": "paste", "pastedText": f"{staff_number} {staff_name}"}
        post_app(base_url, entry, "/api/check-data", payload)
        post_app(base_url, entry, "/api/run", payload)
        state = wait_app(base_url, entry)
        if state.get("phase") != "completed":
            raise RuntimeError(f"人员查询未完成：phase={state.get('phase')} {state.get('message')}")
        success = int((state.get("progress") or {}).get("success") or 0)
        return f"phase=completed success={success}"

    timed(report, "flight-portal", "app.personnel-info.run", personnel_app)

    for endpoint, key in (
        ("personnel-info.basic", "staffNum"),
        ("personnel-info.technical", "staffNum"),
        ("personnel-info.operation", "empid"),
        ("personnel-info.training-experiences", "staffNum"),
    ):

        def personnel_api(endpoint: str = endpoint, key: str = key) -> str:
            value = execute_api(base_url, endpoint, {key: staff_number})
            return f"HTTP {value.get('status')}"

        timed(report, "flight-portal", f"api.{endpoint}", personnel_api)

    def training_app() -> str:
        entry = "http-training-arrangement-helper"
        meta = post_app(base_url, entry, "/api/metadata/load", {})
        options = ((meta.get("metadata") or {}).get("options")) or []
        if not options:
            raise RuntimeError("训练类别选项为空")
        first = options[0]
        category = str(first.get("value") or "")
        post_app(
            base_url,
            entry,
            "/api/run",
            {
                "mode": "single",
                "category": category,
                "dateRange": "month",
                "endDate": today.isoformat(),
            },
        )
        state = wait_app(base_url, entry, timeout_seconds=900)
        if str(state.get("phase")) not in {"completed", "partial_failure"}:
            raise RuntimeError(f"训练安排未完成：phase={state.get('phase')} {state.get('message')}")
        return f"phase={state.get('phase')} category={first.get('label') or category}"

    timed(report, "flight-portal", "app.training-arrangement.run", training_app)

    def lock_metadata() -> str:
        entry = "http-lock-entry-helper"
        state = post_app(base_url, entry, "/api/metadata/load", {})
        count = int((state.get("session") or {}).get("typeCount") or 0)
        if count <= 0:
            from ..http_util import get_json

            value = get_json(base_url, "/api-docs/api/options/lock-types")
            rows = value.get("options") if isinstance(value, dict) else None
            if isinstance(rows, list) and rows:
                return f"API options={len(rows)}"
            raise RuntimeError("未拿到锁班类型")
        return f"typeCount={count}"

    timed(report, "flight-portal", "app.lock-entry.metadata", lock_metadata)
