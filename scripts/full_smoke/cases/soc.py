"""SOC 只读冒烟：账号池就绪与工作台状态。置位提交属写生产，默认跳过。"""

from __future__ import annotations

from ..report import SmokeReport
from ._common import get_app, require_ready, skip, timed


def run_readonly(base_url: str, report: SmokeReport) -> None:
    def session() -> str:
        session = require_ready(base_url, "soc")
        identity = session.get("identity") or {}
        return f"ready，{identity.get('name') or '已登录'}"

    timed(report, "soc", "account-pool.ready", session)

    def status() -> str:
        entry = "http-soc-positioning-helper"
        state = get_app(base_url, entry, "/api/status")
        verified = (state.get("session") or {}).get("verified")
        return f"workbench verified={verified} phase={state.get('phase')}"

    timed(report, "soc", "app.status", status)
    skip(report, "soc", "app.positioning.submit", "置位属写生产，全量冒烟默认不跑")
