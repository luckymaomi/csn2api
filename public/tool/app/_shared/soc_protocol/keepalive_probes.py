"""SOC 探活注册表：心跳只负责抽一条执行；摘要只报打开了哪一页。"""

from __future__ import annotations

import random
from collections import deque
from dataclasses import dataclass
from typing import Callable

from .client import SocProtocolClient
from .contract import PAGE_PATH, SocContractError, SocSessionExpired

_RECENT_LIMIT = 10
_recent_probe_ids: deque[str] = deque(maxlen=_RECENT_LIMIT)


@dataclass(frozen=True)
class _Probe:
    id: str
    weight: int
    run: Callable[[SocProtocolClient], str]


def _run_entry_page(client: SocProtocolClient) -> str:
    if not client.cookies:
        raise SocSessionExpired("尚未验证 SOC 凭据")
    response = client.request("GET", PAGE_PATH, action="检查 SOC 会话")
    html = str(getattr(response, "text", "") or "")
    if "applyFm" not in html or "KkTvlApply" not in html:
        client.clear_credentials()
        raise SocSessionExpired("SOC 会话未进入随机置位页面")
    return "打开了随机置位页"


def _run_apply_reasons(client: SocProtocolClient) -> str:
    client.apply_reasons()
    return "打开了申请原因接口"


SOC_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("entry_page", 2, _run_entry_page),
    _Probe("apply_reasons", 2, _run_apply_reasons),
)


def pick_probe(probes: tuple[_Probe, ...] = SOC_KEEPALIVE_PROBES) -> _Probe:
    recent = set(_recent_probe_ids)
    candidates = [item for item in probes if item.id not in recent] or list(probes)
    chosen = random.choices(candidates, weights=[item.weight for item in candidates], k=1)[0]
    _recent_probe_ids.append(chosen.id)
    return chosen


def run_random_probe(client: SocProtocolClient) -> str:
    probe = pick_probe()
    try:
        return probe.run(client)
    except SocContractError:
        return _run_entry_page(client)


def reset_probe_memory() -> None:
    _recent_probe_ids.clear()


def reset_probe_memory_for_tests() -> None:
    reset_probe_memory()


__all__ = [
    "SOC_KEEPALIVE_PROBES",
    "pick_probe",
    "reset_probe_memory",
    "reset_probe_memory_for_tests",
    "run_random_probe",
]
