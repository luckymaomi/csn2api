"""门户探活注册表：心跳只负责抽一条执行；路径与参数写在本篇。"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Protocol

from .base import IebContractError, IebSession
from .flight_stats import FlightStatsProtocol
from .lock_protocol import LockProtocol
from .personnel import PersonnelProtocol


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


def _run_query_page(host: PortalKeepaliveHost) -> str:
    _require_stats(host).check_session()
    return "飞行经历查询页已打开"


def _run_identity_home(host: PortalKeepaliveHost) -> str:
    if host.ieb is None:
        raise IebContractError("飞行门户尚未载入会话")
    _response, identity = host.ieb.fetch_identity()
    host.identity = identity
    name = str(identity.get("name") or "").strip() or "登录人"
    staff = str(identity.get("staffNumber") or "").strip()
    label = f"{name}({staff})" if staff else name
    return f"{label} · 首页身份已确认"


def _run_lock_entry(host: PortalKeepaliveHost) -> str:
    if host.lock is None:
        return _run_query_page(host)
    _response, metadata = host.lock.request_metadata()
    return f"锁班录入页 · {len(metadata.lock_types)} 种类型"


def _run_personnel_page(host: PortalKeepaliveHost) -> str:
    if host.personnel is None:
        return _run_query_page(host)
    host.personnel.check_session()
    return "技术资料查询页已打开"


def _run_self_flight_stats(host: PortalKeepaliveHost) -> str:
    stats = _require_stats(host)
    identity = _identity_map(host)
    staff = str(identity.get("staffNumber") or "").strip()
    name = str(identity.get("name") or "").strip()
    if not staff:
        return _run_identity_home(host)
    days = random.randint(14, 45)
    end = date.today()
    start = end - timedelta(days=days)
    label = _identity_label(host)
    try:
        stats.request_query(staff, start.isoformat(), end.isoformat(), name)
    except IebContractError:
        return f"{label} · 近{days}天飞行经历已查询"
    return f"{label} · 近{days}天飞行经历已取到"


IEB_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("query_page", 2, _run_query_page),
    _Probe("identity_home", 2, _run_identity_home),
    _Probe("lock_entry", 1, _run_lock_entry),
    _Probe("personnel_page", 1, _run_personnel_page),
    _Probe("self_flight_stats", 1, _run_self_flight_stats),
)


def pick_probe(probes: tuple[_Probe, ...] = IEB_KEEPALIVE_PROBES) -> _Probe:
    return random.choices(probes, weights=[item.weight for item in probes], k=1)[0]


def run_random_probe(host: PortalKeepaliveHost) -> str:
    probe = pick_probe()
    try:
        return probe.run(host)
    except IebContractError:
        return _run_query_page(host)


__all__ = [
    "IEB_KEEPALIVE_PROBES",
    "PortalKeepaliveHost",
    "pick_probe",
    "run_random_probe",
]
