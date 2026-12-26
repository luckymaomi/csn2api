"""飞行门户锁班写冒烟（可选）：+2 月月初 1～5 日；1～2 待审，3～5 通过。"""

from __future__ import annotations

from ..dates import LockWindow
from ..report import SmokeReport
from ._common import Staff, post_app, timed, wait_app


LOCK_TYPE = "地面休息"
REMARK = "全量冒烟"


def _paste_lines(staff: Staff, window: LockWindow, *, approve: bool) -> str:
    staff_number, staff_name = staff
    lines: list[str] = []
    for item in window.days:
        if item.approve != approve:
            continue
        day = item.day.isoformat()
        tag = "通过" if approve else "待审"
        lines.append(
            f"{staff_number}|{staff_name}|{LOCK_TYPE}|{day}|{day}||||{REMARK}-{tag}-{day}"
        )
    return "\n".join(lines)


def _run_batch(base_url: str, staff: Staff, window: LockWindow, *, approve: bool) -> str:
    entry = "http-lock-entry-helper"
    pasted = _paste_lines(staff, window, approve=approve)
    expected_days = sum(1 for item in window.days if item.approve == approve)
    if not pasted.strip() or expected_days == 0:
        return "无目标日"
    payload = {
        "inputMode": "paste",
        "pastedText": pasted,
        "commonReason": REMARK,
        "approveAfterSubmit": approve,
    }
    checked = post_app(base_url, entry, "/api/check-data", payload)
    check = ((checked.get("checks") or {}).get("data")) or {}
    if not check.get("ok") or int(check.get("validCount") or 0) < expected_days:
        raise RuntimeError(f"锁班预检失败：{check}")
    post_app(base_url, entry, "/api/run", payload)
    state = wait_app(base_url, entry, timeout_seconds=1200)
    phase = str(state.get("phase") or "")
    if phase != "completed":
        raise RuntimeError(f"锁班批次失败 phase={phase} {state.get('message')}")
    progress = state.get("progress") or {}
    success = int(progress.get("success") or 0)
    failed = int(progress.get("failed") or 0)
    results = [row for row in (state.get("results") or []) if isinstance(row, dict)]
    statuses = sorted({str(row.get("status") or "") for row in results})
    # 工作台：只提交 → status「成功」；提交并通过 → 另有「已通过并锁班」
    if approve:
        locked = sum(1 for row in results if str(row.get("status") or "") == "已通过并锁班")
        if locked < expected_days or failed:
            raise RuntimeError(
                f"通过锁班不足：expectedDays={expected_days} locked={locked} "
                f"failed={failed} statuses={statuses} message={state.get('message')}"
            )
        return f"phase=completed locked={locked}/{expected_days} statuses={statuses}"
    if success < expected_days or failed:
        raise RuntimeError(
            f"待审提交不足：expectedDays={expected_days} success={success} "
            f"failed={failed} statuses={statuses} message={state.get('message')}"
        )
    return f"phase=completed success={success}/{expected_days} statuses={statuses}"


def run_write(base_url: str, report: SmokeReport, staff: Staff, window: LockWindow) -> None:
    timed(
        report,
        "flight-portal",
        "app.lock-entry.submit-pending-days",
        lambda: _run_batch(base_url, staff, window, approve=False),
        write=True,
    )
    timed(
        report,
        "flight-portal",
        "app.lock-entry.submit-approve-days",
        lambda: _run_batch(base_url, staff, window, approve=True),
        write=True,
    )
