"""局方探活注册表：心跳只负责抽一条执行；路径与参数写在本篇。"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any, Callable

from .client import (
    FLY_HIS_PATH,
    FLY_TOTAL_PATH,
    OPER_LIST_PATH,
    CaacContractError,
    CaacProtocolClient,
    _json,
    _text,
)


@dataclass(frozen=True)
class _Probe:
    id: str
    weight: int
    run: Callable[[CaacProtocolClient], str]


def _pilot_label(client: CaacProtocolClient, row: dict[str, Any] | None = None) -> str:
    if row is not None:
        name = _text(row.get("pilotname") or row.get("pilotName") or row.get("name"))
        if name:
            return name
    if client._probe_pilot_name:
        return client._probe_pilot_name
    return "一名飞行员"


def remember_probe_from_rows(client: CaacProtocolClient, rows: list[dict[str, Any]]) -> None:
    candidates = [row for row in rows if _text(row.get("pilotId"))]
    if not candidates:
        return
    chosen = random.choice(candidates)
    client._probe_pilot_id = _text(chosen.get("pilotId"))
    client._probe_pilot_name = _text(
        chosen.get("pilotname") or chosen.get("pilotName") or chosen.get("name")
    )


def _ensure_probe_pilot(client: CaacProtocolClient) -> str | None:
    if client._probe_pilot_id and random.random() > 0.28:
        return client._probe_pilot_id
    page = random.randint(1, 3)
    rows_size = random.choice([5, 10])
    try:
        _response, rows, total = client.request_page(page, rows_size)
    except CaacContractError:
        _response, rows, total = client.request_page(1, 10)
    if not rows and total > 0:
        _response, rows, _total = client.request_page(1, 10)
    remember_probe_from_rows(client, rows)
    return client._probe_pilot_id


def _fly_referer(client: CaacProtocolClient, pilot_id: str) -> str:
    return client._url(
        "/yzzzm/view/component/rygl/ryxx/fly_his.jsp"
        f"?pilotId={pilot_id}&idCode=&regionId=&nationality=&pilotname="
        "&orgId=&licenseType=&medicalStatus=0&copType="
    )


def _sum_fly_text(payload: Any) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("sumFly", "SUMFLY", "sumfly", "totalFly"):
        value = _text(payload.get(key))
        if value:
            return value
    data = payload.get("data")
    if isinstance(data, dict):
        for key in ("sumFly", "SUMFLY", "sumfly", "totalFly"):
            value = _text(data.get(key))
            if value:
                return value
    return ""


def _run_list_browse(client: CaacProtocolClient) -> str:
    first_page = random.randint(1, 2)
    rows_size = random.choice([1, 5, 10])
    _response, rows, total = client.request_page(first_page, rows_size)
    remember_probe_from_rows(client, rows)
    max_page = max(1, min(5, (max(total, 1) + rows_size - 1) // rows_size))
    second_page = random.randint(1, max_page)
    shown_page = first_page
    if second_page != first_page:
        _response, rows, _total = client.request_page(second_page, random.choice([1, 5, 10]))
        remember_probe_from_rows(client, rows)
        shown_page = second_page
    elif random.random() < 0.45:
        _response, rows, _total = client.request_page(1, 1)
        remember_probe_from_rows(client, rows)
        shown_page = 1
    label = _pilot_label(client, rows[0] if rows else None)
    return f"名单第{shown_page}页 · 抽到{label}"


def _run_detail(client: CaacProtocolClient) -> str:
    pilot_id = _ensure_probe_pilot(client)
    if not pilot_id:
        return _run_list_browse(client)
    _response, payload = client.request_detail(pilot_id)
    name = _text(payload.get("pilotname") or payload.get("pilotName") or payload.get("name")) or _pilot_label(
        client
    )
    client._probe_pilot_name = name
    return f"{name} · 详情已打开"


def _run_fly_his(client: CaacProtocolClient) -> str:
    pilot_id = _ensure_probe_pilot(client)
    if not pilot_id:
        return _run_list_browse(client)
    client._post(FLY_HIS_PATH, {"pilotId": pilot_id}, referer=_fly_referer(client, pilot_id))
    return f"{_pilot_label(client)} · 飞行经历已取到"


def _run_fly_total(client: CaacProtocolClient) -> str:
    pilot_id = _ensure_probe_pilot(client)
    if not pilot_id:
        return _run_list_browse(client)
    days = random.randint(60, 120)
    end = date.today()
    start = end - timedelta(days=days)
    response = client._post(
        FLY_TOTAL_PATH,
        {
            "pilotId": pilot_id,
            "type": "OPER",
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
        },
        referer=_fly_referer(client, pilot_id),
    )
    hours = _sum_fly_text(_json(response))
    label = _pilot_label(client)
    if hours:
        return f"{label} · 近{days}天 OPER {hours}"
    return f"{label} · 近{days}天飞行合计已取到"


def _run_oper_list(client: CaacProtocolClient) -> str:
    pilot_id = _ensure_probe_pilot(client)
    if not pilot_id:
        return _run_list_browse(client)
    days = random.randint(60, 120)
    end = date.today()
    start = end - timedelta(days=days)
    client._post(
        OPER_LIST_PATH,
        {
            "pilotId": pilot_id,
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "page": "1",
            "rows": str(random.choice([5, 10])),
            "sort": "AIRDATE",
            "order": "desc",
        },
        referer=_fly_referer(client, pilot_id),
    )
    return f"{_pilot_label(client)} · 运行列表已取到"


CAAC_KEEPALIVE_PROBES: tuple[_Probe, ...] = (
    _Probe("list_browse", 2, _run_list_browse),
    _Probe("detail", 1, _run_detail),
    _Probe("fly_his", 1, _run_fly_his),
    _Probe("fly_total", 1, _run_fly_total),
    _Probe("oper_list", 1, _run_oper_list),
)


def pick_probe(probes: tuple[_Probe, ...] = CAAC_KEEPALIVE_PROBES) -> _Probe:
    return random.choices(probes, weights=[item.weight for item in probes], k=1)[0]


def run_random_probe(client: CaacProtocolClient) -> str:
    probe = pick_probe()
    try:
        return probe.run(client)
    except CaacContractError:
        return _run_list_browse(client)


__all__ = [
    "CAAC_KEEPALIVE_PROBES",
    "pick_probe",
    "remember_probe_from_rows",
    "run_random_probe",
]
