"""门户探活：在已有只读接口里随机抽一条；近 10 次探活种类不重复。

不做「查登录人飞行经历」，也不固定某名飞行员；页面／选项类接口足够保活。
"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Callable, Protocol

from .base import IebContractError, IebSession
from .flight_detail import FlightDetailProtocol
from .flight_stats import FlightStatsProtocol
from .lock_protocol import LockProtocol
from .personnel import PersonnelProtocol
from .training_arrangement import TrainingArrangementProtocol

_RECENT_LIMIT = 10
_recent_probe_ids: deque[str] = deque(maxlen=_RECENT_LIMIT)
_recent_summary_keys: deque[str] = deque(maxlen=_RECENT_LIMIT)


class PortalKeepaliveHost(Protocol):
    ieb: IebSession | None
    identity: dict[str, str] | None
    flight_stats: FlightStatsProtocol | None
    flight_detail: FlightDetailProtocol | None
    lock: LockProtocol | None
    personnel: PersonnelProtocol | None
    training: TrainingArrangementProtocol | None


@dataclass(frozen=True)
class _Probe:
    id: str
    weight: int
    run: Callable[[PortalKeepaliveHost], str]


def _remember_summary(summary: str) -> str:
    key = str(summary or "").strip()
    if key:
        _recent_summary_keys.append(key)
    return key


def _login_label(host: PortalKeepaliveHost) -> str:
    identity = host.identity or {}
    if not identity and host.ieb is not None and host.ieb.identity:
        identity = host.ieb.identity
    name = str(identity.get("name") or "").strip()
    staff = str(identity.get("staffNumber") or identity.get("employeeId") or "").strip()
    if name and staff:
        return f"{name}({staff})"
    return name or staff or "当前登录人"


def _run_identity_home(host: PortalKeepaliveHost) -> str:
    if host.ieb is None:
        raise IebContractError("飞行门户尚未载入会话")
    _response, identity = host.ieb.fetch_identity()
    host.identity = identity
    return _remember_summary(f"登录人 {_login_label(host)} 首页身份已确认")


def _run_stats_query_page(host: PortalKeepaliveHost) -> str:
    if host.flight_stats is None:
        raise IebContractError("飞行门户尚未载入飞行经历协议")
    host.flight_stats.check_session()
    return _remember_summary("飞行经历查询页已打开")


def _run_detail_query_page(host: PortalKeepaliveHost) -> str:
    if host.flight_detail is None:
        raise IebContractError("飞行门户尚未载入航班明细协议")
    host.flight_detail.check_session()
    return _remember_summary("航班明细查询页已打开")


def _run_personnel_page(host: PortalKeepaliveHost) -> str:
    if host.personnel is None:
        raise IebContractError("飞行门户尚未载入人员协议")
    host.personnel.check_session()
    return _remember_summary("技术资料查询页已打开")


def _run_lock_entry(host: PortalKeepaliveHost) -> str:
    if host.lock is None:
        raise IebContractError("飞行门户尚未载入锁班协议")
    _response, metadata = host.lock.request_metadata()
    return _remember_summary(f"锁班录入页已打开，当前 {len(metadata.lock_types)} 种类型")


def _run_training_options(host: PortalKeepaliveHost) -> str:
    if host.training is None:
        raise IebContractError("飞行门户尚未载入训练安排协议")
    _response, options = host.training.request_options()
    return _remember_summary(f"训练安排页已打开，当前 {len(options)} 个类别")


def _run_training_arrangement_page(host: PortalKeepaliveHost) -> str:
    if host.training is None:
        raise IebContractError("飞行门户尚未载入训练安排协议")
    _response, options = host.training.request_options()
    if not options:
        raise IebContractError("训练类别为空")
    option = random.choice(options)
    end = date.today()
    start = end - timedelta(days=31)
    _page_response, page = host.training.request_page(option.value, start, end, 1)
    count = len(page.rows)
    return _remember_summary(f"训练安排「{option.label}」近月第1页 {count} 条")


# 权重相同：纯随机抽种类；近 10 次同 id 不重复
IEB_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("identity_home", 1, _run_identity_home),
    _Probe("stats_query_page", 1, _run_stats_query_page),
    _Probe("detail_query_page", 1, _run_detail_query_page),
    _Probe("personnel_page", 1, _run_personnel_page),
    _Probe("lock_entry", 1, _run_lock_entry),
    _Probe("training_options", 1, _run_training_options),
    _Probe("training_arrangement_page", 1, _run_training_arrangement_page),
)


def pick_probe(probes: tuple[_Probe, ...] = IEB_KEEPALIVE_PROBES) -> _Probe:
    recent = set(_recent_probe_ids)
    candidates = [item for item in probes if item.id not in recent] or list(probes)
    chosen = random.choice(candidates)
    _recent_probe_ids.append(chosen.id)
    return chosen


def run_random_probe(host: PortalKeepaliveHost) -> str:
    probe = pick_probe()
    try:
        return probe.run(host)
    except IebContractError:
        return _run_stats_query_page(host)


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
