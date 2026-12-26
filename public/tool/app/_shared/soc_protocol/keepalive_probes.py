"""SOC 探活注册表：心跳只负责抽一条执行；路径与参数写在本篇。"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

from .client import SocProtocolClient
from .contract import PAGE_PATH, SocContractError, SocSessionExpired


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
    return "随机置位页已打开"


def _run_apply_reasons(client: SocProtocolClient) -> str:
    client.apply_reasons()
    return "申请原因已取到"


SOC_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("entry_page", 2, _run_entry_page),
    _Probe("apply_reasons", 1, _run_apply_reasons),
)


def pick_probe(probes: tuple[_Probe, ...] = SOC_KEEPALIVE_PROBES) -> _Probe:
    return random.choices(probes, weights=[item.weight for item in probes], k=1)[0]


def run_random_probe(client: SocProtocolClient) -> str:
    probe = pick_probe()
    try:
        return probe.run(client)
    except SocContractError:
        return _run_entry_page(client)


__all__ = ["SOC_KEEPALIVE_PROBES", "pick_probe", "run_random_probe"]
