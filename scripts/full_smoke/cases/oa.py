"""OA 只读冒烟：账号池就绪、待办扫描、数量接口。默认不点已阅（写生产）。"""

from __future__ import annotations

from ..report import SmokeReport
from ._common import execute_api, post_app, require_ready, skip, timed


def run_readonly(base_url: str, report: SmokeReport) -> None:
    def session() -> str:
        session = require_ready(base_url, "oa")
        identity = session.get("identity") or {}
        return f"ready，{identity.get('name') or '已登录'}"

    timed(report, "oa", "account-pool.ready", session)

    def scan() -> str:
        entry = "http-oa-read-helper"
        state = post_app(base_url, entry, "/api/scan", {})
        scan = state.get("scan") or {}
        return (
            f"total={scan.get('total')} eligible={scan.get('eligibleCount')} "
            f"skipped={scan.get('skippedCount')}"
        )

    timed(report, "oa", "app.oa-read.scan", scan)

    def count_api() -> str:
        value = execute_api(base_url, "oa-read.count", {})
        return f"HTTP {value.get('status')}"

    timed(report, "oa", "api.oa-read.count", count_api)
    skip(report, "oa", "app.oa-read.have-read", "已阅属写生产，全量冒烟默认不跑")
