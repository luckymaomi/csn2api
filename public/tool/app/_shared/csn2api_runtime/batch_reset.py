"""Shared helpers for clearing the current workbench batch without touching login."""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any


def reset_message(*, verified: bool) -> str:
    if verified:
        return "本页任务已重置，可重新上传或粘贴后继续"
    return "本页任务已重置；请先到统一会话管理验证登录"


def apply_batch_reset(
    initial_state: dict[str, object],
    session: dict[str, object] | None,
    *,
    preserve: dict[str, object] | None = None,
) -> dict[str, object]:
    """Build a fresh batch state while keeping the current login session summary."""
    state = copy.deepcopy(initial_state)
    kept = copy.deepcopy(session) if isinstance(session, dict) else {}
    state["session"] = kept
    verified = bool(kept.get("verified"))
    state["phase"] = "credentials_ready" if verified else "waiting_credentials"
    state["message"] = reset_message(verified=verified)
    state["logs"] = [
        {
            "level": "info",
            "message": "本页任务已重置",
            "time": datetime.now().strftime("%H:%M:%S"),
        }
    ]
    if preserve:
        for key, value in preserve.items():
            state[key] = copy.deepcopy(value)
    return state


def mark_can_reset(controls: dict[str, Any], *, running: bool) -> None:
    """Reset stays available even while idle; running batches are stopped first."""
    controls["canReset"] = True
    controls["canResetHint"] = "运行中将先终止再清空" if running else ""


__all__ = ["apply_batch_reset", "mark_can_reset", "reset_message"]
