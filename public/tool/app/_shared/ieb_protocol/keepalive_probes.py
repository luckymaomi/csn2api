"""门户探活注册表：心跳抽一条真实只读请求；摘要落到具体对象，近 10 次去重。"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Protocol

from .base import IebContractError, IebSession
from .flight_stats import FlightStatsProtocol
from .lock_protocol import LockProtocol
from .personnel import PersonnelProtocol

_RECENT_LIMIT = 10
_recent_probe_ids: deque[str] = deque(maxlen=_RECENT_LIMIT)
_recent_summary_keys: deque[str] = deque(maxlen=_RECENT_LIMIT)


class PortalKeepaliveHost(Protocol):
    """账号池 adapter 需要暴露给探活的最小面。"""

    ieb: IebSession | None
    identity: dict[str, str] | None
    flight_stats: FlightStatsProtocol | None
    lock: LockProtocol | None
    personnel: PersonnelProtocol | None


@dataclass(frozen=True)
class _Probe:
    id: str
    weight: int
    run: Callable[[PortalKeepaliveHost], str]


def _require_stats(host: PortalKeepaliveHost) -> FlightStatsProtocol:
    if host.flight_stats is None:
        raise IebContractError("飞行门户尚未载入飞行经历协议")
    return host.flight_stats


def _identity_map(host: PortalKeepaliveHost) -> dict[str, str]:
    if host.identity:
        return host.identity
    if host.ieb is not None and host.ieb.identity:
        return host.ieb.identity
    return {}


def _identity_label(host: PortalKeepaliveHost) -> str:
    identity = _identity_map(host)
    name = str(identity.get("name") or "").strip()
    staff = str(identity.get("staffNumber") or identity.get("employeeId") or "").strip()
    if name and staff:
        return f"{name}({staff})"
    return name or staff or "当前登录人"


def _remember_summary(summary: str) -> str:
    key = str(summary or "").strip()
    if key:
        _recent_summary_keys.append(key)
    return key


def _run_query_page(host: PortalKeepaliveHost) -> str:
    _require_stats(host).check_session()
    return _remember_summary("飞行经历查询页已打开")


def _run_identity_home(host: PortalKeepaliveHost) -> str:
    if host.ieb is None:
        raise IebContractError("飞行门户尚未载入会话")
    _response, identity = host.ieb.fetch_identity()
    host.identity = identity
    return _remember_summary(f"{_identity_label(host)} 首页身份已确认")


def _run_lock_entry(host: PortalKeepaliveHost) -> str:
    if host.lock is None:
        return _run_query_page(host)
    _response, metadata = host.lock.request_metadata()
    return _remember_summary(f"锁班录入页已打开，当前 {len(metadata.lock_types)} 种类型")


def _run_personnel_page(host: PortalKeepaliveHost) -> str:
    if host.personnel is None:
        return _run_query_page(host)
    host.personnel.check_session()
    return _remember_summary("技术资料查询页已打开")


def _pick_duration_field(row: dict[str, object]) -> str:
    for key in ("飞行经历", "飞行时间", "总飞行时间", "机长时间", "经历时间"):
        value = str(row.get(key) or "").strip()
        if value:
            return f"{key} {value}"
    for key, value in row.items():
        text = str(value or "").strip()
        if key in {"员工号", "姓名", "开始日期", "结束日期"} or not text:
            continue
        return f"{key} {text}"
    return ""


def _run_self_flight_stats(host: PortalKeepaliveHost) -> str:
    stats = _require_stats(host)
    identity = _identity_map(host)
    staff = str(identity.get("staffNumber") or "").strip()
    name = str(identity.get("name") or "").strip()
    if not staff:
        return _run_identity_home(host)
    # 窗口略抖，避免摘要键总撞车
    for _ in range(6):
        days = random.randint(14, 45)
        end = date.today()
        start = end - timedelta(days=days)
        label = _identity_label(host)
        summary = f"{label} 近{days}天飞行经历"
        if summary in set(_recent_summary_keys):
            continue
        try:
            _response, _headers, row = stats.request_query(
                staff, start.isoformat(), end.isoformat(), name
            )
            detail = _pick_duration_field(row) if isinstance(row, dict) else ""
            if detail:
                summary = f"{label} 近{days}天{detail}"
            if summary in set(_recent_summary_keys):
                continue
            return _remember_summary(summary)
        except IebContractError:
            return _remember_summary(f"{label} 近{days}天飞行经历已查询")
    return _run_query_page(host)


IEB_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("query_page", 2, _run_query_page),
    _Probe("identity_home", 2, _run_identity_home),
    _Probe("lock_entry", 1, _run_lock_entry),
    _Probe("personnel_page", 1, _run_personnel_page),
    _Probe("self_flight_stats", 2, _run_self_flight_stats),
)


def pick_probe(probes: tuple[_Probe, ...] = IEB_KEEPALIVE_PROBES) -> _Probe:
    recent = set(_recent_probe_ids)
    candidates = [item for item in probes if item.id not in recent] or list(probes)
    chosen = random.choices(candidates, weights=[item.weight for item in candidates], k=1)[0]
    _recent_probe_ids.append(chosen.id)
    return chosen


def run_random_probe(host: PortalKeepaliveHost) -> str:
    probe = pick_probe()
    try:
        return probe.run(host)
    except IebContractError:
        return _run_query_page(host)


def reset_probe_memory() -> None:
    _recent_probe_ids.clear()
    _recent_summary_keys.clear()


def reset_probe_memory_for_tests() -> None:
    reset_probe_memory()


__all__ = [
    "IEB_KEEPALIVE_PROBES",
    "PortalKeepaliveHost",
    "pick_probe",
    "reset_probe_memory",
    "reset_probe_memory_for_tests",
    "run_random_probe",
]
