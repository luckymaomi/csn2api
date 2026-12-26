"""OA 探活注册表：心跳抽真实只读请求；摘要落到具体对象，近 10 次去重。"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Callable

from .client import OaProtocolClient
from .contract import OaContractError

_RECENT_LIMIT = 10
_recent_probe_ids: deque[str] = deque(maxlen=_RECENT_LIMIT)
_recent_summary_keys: deque[str] = deque(maxlen=_RECENT_LIMIT)


@dataclass(frozen=True)
class _Probe:
    id: str
    weight: int
    run: Callable[[OaProtocolClient], str]


def _remember_summary(summary: str) -> str:
    key = str(summary or "").strip()
    if key:
        _recent_summary_keys.append(key)
    return key


def _run_identity(client: OaProtocolClient) -> str:
    _response, identity = client.fetch_identity()
    name = str(identity.get("name") or "").strip() or "登录人"
    staff = str(identity.get("staffNumber") or "").strip()
    label = f"{name}({staff})" if staff else name
    return _remember_summary(f"{label} 身份已确认")


def _run_waiting_page(client: OaProtocolClient) -> str:
    _response, records, total = client.request_waiting_page(0)
    count = len(records)
    if total is not None:
        return _remember_summary(f"待办第1页 本页{count}条／共{total}条")
    return _remember_summary(f"待办第1页 本页{count}条")


OA_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("identity", 2, _run_identity),
    _Probe("waiting_page", 2, _run_waiting_page),
)


def pick_probe(probes: tuple[_Probe, ...] = OA_KEEPALIVE_PROBES) -> _Probe:
    recent = set(_recent_probe_ids)
    candidates = [item for item in probes if item.id not in recent] or list(probes)
    chosen = random.choices(candidates, weights=[item.weight for item in candidates], k=1)[0]
    _recent_probe_ids.append(chosen.id)
    return chosen


def run_random_probe(client: OaProtocolClient) -> str:
    probe = pick_probe()
    try:
        return probe.run(client)
    except OaContractError:
        return _run_identity(client)


def reset_probe_memory() -> None:
    _recent_probe_ids.clear()
    _recent_summary_keys.clear()


def reset_probe_memory_for_tests() -> None:
    reset_probe_memory()


__all__ = [
    "OA_KEEPALIVE_PROBES",
    "pick_probe",
    "reset_probe_memory",
    "reset_probe_memory_for_tests",
    "run_random_probe",
]
