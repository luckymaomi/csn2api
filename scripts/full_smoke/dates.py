"""锁班实战窗口：当前月 +2，取该月初 1～5 日。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class LockDayPlan:
    day: date
    approve: bool  # True=提交后通过；False=只提交留待审批


@dataclass(frozen=True)
class LockWindow:
    year: int
    month: int
    days: tuple[LockDayPlan, ...]

    @property
    def label(self) -> str:
        pending = [item.day.isoformat() for item in self.days if not item.approve]
        approved = [item.day.isoformat() for item in self.days if item.approve]
        return (
            f"{self.year}-{self.month:02d} 日1～5；"
            f"待审批 {', '.join(pending) or '无'}；"
            f"提交并通过 {', '.join(approved) or '无'}"
        )


def add_calendar_months(anchor: date, months: int) -> tuple[int, int]:
    total = anchor.year * 12 + (anchor.month - 1) + months
    year = total // 12
    month = total % 12 + 1
    return year, month


def build_lock_window(today: date | None = None) -> LockWindow:
    """例：12 月 → 次年 2 月初；2 月 → 4 月初。1～2 日待审，3～5 日通过。"""
    today = today or date.today()
    year, month = add_calendar_months(today, 2)
    days = tuple(
        LockDayPlan(date(year, month, day), approve=(day >= 3))
        for day in range(1, 6)
    )
    return LockWindow(year=year, month=month, days=days)


def recent_months(today: date | None = None, count: int = 2) -> list[str]:
    """航班明细用：含当月在内的最近 count 个自然月 YYYY-MM。"""
    today = today or date.today()
    months: list[str] = []
    year, month = today.year, today.month
    for _ in range(count):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    return list(reversed(months))
