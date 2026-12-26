"""OA 探活注册表：心跳只负责抽一条执行；路径与参数写在本篇。"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable

from .client import OaProtocolClient
from .contract import OaContractError


@dataclass(frozen=True)
class _Probe:
    id: str
    weight: int
    run: Callable[[OaProtocolClient], str]


def _run_identity(client: OaProtocolClient) -> str:
    _response, identity = client.fetch_identity()
    name = str(identity.get("name") or "").strip() or "登录人"
    staff = str(identity.get("staffNumber") or "").strip()
    label = f"{name}({staff})" if staff else name
    return f"{label} · 身份已确认"


def _run_waiting_page(client: OaProtocolClient) -> str:
    _response, records, total = client.request_waiting_page(0)
    count = len(records)
    if total is not None:
        return f"待办第1页 · 本页{count}条／共{total}条"
    return f"待办第1页 · 本页{count}条"


OA_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("identity", 2, _run_identity),
    _Probe("waiting_page", 1, _run_waiting_page),
)


def pick_probe(probes: tuple[_Probe, ...] = OA_KEEPALIVE_PROBES) -> _Probe:
    return random.choices(probes, weights=[item.weight for item in probes], k=1)[0]


def run_random_probe(client: OaProtocolClient) -> str:
    probe = pick_probe()
    try:
        return probe.run(client)
    except OaContractError:
        return _run_identity(client)


__all__ = ["OA_KEEPALIVE_PROBES", "pick_probe", "run_random_probe"]
