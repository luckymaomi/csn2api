#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""菊芳检查列表（熟练检查 pc/list、机长年度 others/list）只读契约。"""
from __future__ import annotations

import calendar
import re
from datetime import date, datetime
from typing import Any, Callable, Iterable

from .client import CaacContractError, CaacProtocolClient, _json, _text

PC_LIST_PATH = "/yzzzm/check/pc/list"
LINE_LIST_PATH = "/yzzzm/check/others/list"
PC_PIC_REFERER = "/yzzzm/check/page/121jzsljc"
PC_CP_REFERER = "/yzzzm/check/page/fjs"
LINE_REFERER = "/yzzzm/check/page/121jzhzjc"

STATE_LABELS = {
    "0": "正常",
    "1": "临期",
    "2": "过期",
    "3": "不合格",
    "4": "未检查",
}

RESULT_LABELS = {
    "0": "不合格",
    "1": "通过",
}

PC_COLUMNS: list[tuple[str, str]] = [
    ("被检查人", "PILOTNAME"),
    ("英文姓名", "PILOTNAMEENG"),
    ("档案编号", "ARCHIVE_NO"),
    ("执照编号", "LICENSE_NO"),
    ("检查日期", "CHECK_DATE"),
    ("检查类型", "CHECK_TYPE"),
    ("航空器型号", "AC_MODEL_ID_CN"),
    ("本次检查基准月", "BASE_MONTH"),
    ("下次检查基准月", "NEXT_MONTN"),
    ("状态码", "STATE"),
    ("状态", "_STATE_LABEL"),
    ("检查结果码", "RESULT"),
    ("检查结果", "_RESULT_LABEL"),
    ("检查员", "EXAMINER"),
    ("备注", "NOTES"),
    ("人表熟练检查应对齐日", "_ALIGN_DATE"),
    ("检查侧", "_SIDE"),
]

LINE_COLUMNS: list[tuple[str, str]] = [
    ("姓名", "PILOTNAME"),
    ("英文姓名", "PILOTNAMEENG"),
    ("档案编号", "PIOLTARCHIVENO"),
    ("执照编号", "LICENSE_NO"),
    ("检查时间", "CHECK_DATE"),
    ("下次检查时间", "NEXT_DATE"),
    ("基准月", "BASE_MONTH"),
    ("下次检查基准月", "NEXT_MONTN"),
    ("检查类型", "CHECK_TYPE_CN"),
    ("飞机航线", "CHECK_LINE"),
    ("管理局", "REGIONID"),
    ("航空公司", "ORGID"),
    ("检查员", "EXAMINER"),
    ("合格码", "RESULT"),
    ("合格", "_RESULT_LABEL"),
    ("人表机长年度应对齐日", "_ALIGN_DATE"),
]


def _first(row: dict[str, Any], *names: str) -> object:
    for name in names:
        if name in row and row.get(name) not in (None, ""):
            return row.get(name)
    return ""


def parse_fsop_date(value: object) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"-?\d+(\.\d+)?", value.strip() or "")):
        number = float(value)
        if number > 1e12:
            number /= 1000.0
        try:
            return datetime.fromtimestamp(number).date()
        except (OverflowError, OSError, ValueError):
            return None
    text = _text(value)
    for fmt, width in (("%Y-%m-%d", 10), ("%Y/%m/%d", 10), ("%Y-%m", 7), ("%Y/%m", 7)):
        try:
            parsed = datetime.strptime(text[:width], fmt)
            if fmt.endswith("%m"):
                return date(parsed.year, parsed.month, 1)
            return parsed.date()
        except ValueError:
            continue
    return None


def format_date(value: object) -> str:
    text = _text(value)
    if re.fullmatch(r"\d{4}-\d{2}", text) or re.fullmatch(r"\d{4}/\d{2}", text):
        return text.replace("/", "-")
    parsed = parse_fsop_date(value)
    return parsed.isoformat() if parsed else text


def month_end_plus_one(day: date) -> date:
    year, month = day.year, day.month + 1
    if month > 12:
        year += 1
        month = 1
    return date(year, month, calendar.monthrange(year, month)[1])


def align_date_from_next(value: object) -> str:
    parsed = parse_fsop_date(value)
    if parsed is None:
        return ""
    # 已是年月时按该月 1 日再 +1 月末
    return month_end_plus_one(date(parsed.year, parsed.month, 1)).isoformat()


def build_pc_list_form(
    page: int,
    rows: int,
    *,
    check_type: str,
    gqjgstate: str = "",
    pilotname: str = "",
) -> dict[str, str]:
    return {
        "isDetail": "N",
        "archiveNo": "",
        "licenseNo": "",
        "regionId": "",
        "orgId": "",
        "pilotname": _text(pilotname),
        "checkType": _text(check_type),
        "gqjgstate": _text(gqjgstate),
        "page": str(page),
        "rows": str(rows),
        "sort": "CHECK_DATE",
        "order": "desc",
    }


def build_line_list_form(
    page: int,
    rows: int,
    *,
    gqjg_state: str = "",
    pilotname: str = "",
) -> dict[str, str]:
    return {
        "isDetail": "N",
        "archiveNo": "",
        "licenseNo": "",
        "regionId": "",
        "orgId": "",
        "pilotname": _text(pilotname),
        "checkType": "LINE",
        "gqjg_state": _text(gqjg_state),
        "page": str(page),
        "rows": str(rows),
        "sort": "CHECK_DATE",
        "order": "desc",
    }


def parse_check_page(payload: Any) -> tuple[list[dict[str, Any]], int]:
    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        raise CaacContractError("菊芳检查列表响应缺少 rows 数组")
    try:
        total = int(payload.get("total"))
    except (TypeError, ValueError) as error:
        raise CaacContractError("菊芳检查列表响应缺少有效 total") from error
    rows = [row for row in payload["rows"] if isinstance(row, dict)]
    if len(rows) != len(payload["rows"]):
        raise CaacContractError("菊芳检查列表 rows 包含非对象记录")
    return rows, total


def collect_check_pages(
    page_size: int,
    fetch_page: Callable[[int, int], tuple[list[dict[str, Any]], int]],
    should_stop: Callable[[], bool] | None = None,
) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    total: int | None = None
    page = 1
    while True:
        if should_stop and should_stop():
            break
        rows, reported_total = fetch_page(page, page_size)
        total = reported_total if total is None else total
        if reported_total != total:
            raise CaacContractError("菊芳检查列表分页 total 在批次内发生变化")
        if not rows and len(records) < int(total):
            raise CaacContractError("菊芳检查列表分页提前返回空页")
        records.extend(rows)
        if len(records) >= int(total):
            break
        if not rows:
            break
        page += 1
    return records, int(total or 0)


def flatten_pc_row(row: dict[str, Any], *, side: str) -> dict[str, str]:
    archive = _text(_first(row, "ARCHIVE_NO", "PIOLTARCHIVENO")).strip()
    state = _text(row.get("STATE"))
    result = _text(row.get("RESULT"))
    next_month = _first(row, "NEXT_MONTN", "NEXT_DATE")
    check_type = _text(_first(row, "CHECK_TYPE", "CHECK_TYPE_CN"))
    return {
        "被检查人": _text(row.get("PILOTNAME")),
        "英文姓名": _text(row.get("PILOTNAMEENG")),
        "档案编号": archive,
        "执照编号": _text(row.get("LICENSE_NO")),
        "检查日期": format_date(row.get("CHECK_DATE")),
        "检查类型": check_type,
        "航空器型号": _text(row.get("AC_MODEL_ID_CN")),
        "本次检查基准月": format_date(row.get("BASE_MONTH")),
        "下次检查基准月": format_date(next_month),
        "状态码": state,
        "状态": STATE_LABELS.get(state, state),
        "检查结果码": result,
        "检查结果": RESULT_LABELS.get(result, result),
        "检查员": _text(row.get("EXAMINER")),
        "备注": _text(row.get("NOTES")),
        "人表熟练检查应对齐日": align_date_from_next(next_month),
        "检查侧": side,
    }


def flatten_line_row(row: dict[str, Any]) -> dict[str, str]:
    archive = _text(_first(row, "PIOLTARCHIVENO", "ARCHIVE_NO")).strip()
    result = _text(row.get("RESULT"))
    next_value = _first(row, "NEXT_DATE", "NEXT_MONTN", "NEXT_EXP_DATE")
    return {
        "姓名": _text(row.get("PILOTNAME")),
        "英文姓名": _text(row.get("PILOTNAMEENG")),
        "档案编号": archive,
        "执照编号": _text(row.get("LICENSE_NO")),
        "检查时间": format_date(row.get("CHECK_DATE")),
        "下次检查时间": format_date(next_value),
        "基准月": format_date(row.get("BASE_MONTH")),
        "下次检查基准月": format_date(row.get("NEXT_MONTN")),
        "检查类型": _text(_first(row, "CHECK_TYPE_CN", "CHECK_TYPE")),
        "飞机航线": _text(row.get("CHECK_LINE")),
        "管理局": _text(row.get("REGIONID")),
        "航空公司": _text(row.get("ORGID")),
        "检查员": _text(row.get("EXAMINER")),
        "合格码": result,
        "合格": RESULT_LABELS.get(result, result),
        "人表机长年度应对齐日": align_date_from_next(next_value),
    }


def pc_headers() -> list[str]:
    return [name for name, _key in PC_COLUMNS]


def line_headers() -> list[str]:
    return [name for name, _key in LINE_COLUMNS]


def pc_side_label(check_type: str) -> str:
    text = _text(check_type).upper()
    if text.startswith("PC-PIC"):
        return "机长"
    if text.startswith("PC-CP"):
        return "副驾驶"
    return text or "未知"


class CaacCheckListClient:
    """在已有 CaacProtocolClient 会话上拉检查列表。"""

    def __init__(self, protocol: CaacProtocolClient) -> None:
        self.protocol = protocol

    def request_pc_page(
        self,
        page: int,
        page_size: int = 100,
        *,
        check_type: str,
        gqjgstate: str = "",
        pilotname: str = "",
    ) -> tuple[Any, list[dict[str, Any]], int]:
        referer = PC_PIC_REFERER if _text(check_type).upper().startswith("PC-PIC") else PC_CP_REFERER
        response = self.protocol._post(
            PC_LIST_PATH,
            build_pc_list_form(page, page_size, check_type=check_type, gqjgstate=gqjgstate, pilotname=pilotname),
            referer=self.protocol._url(referer),
        )
        rows, total = parse_check_page(_json(response))
        return response, rows, total

    def fetch_pc_page(
        self,
        page: int,
        page_size: int = 100,
        *,
        check_type: str,
        gqjgstate: str = "",
        pilotname: str = "",
    ) -> tuple[list[dict[str, Any]], int]:
        _response, rows, total = self.request_pc_page(
            page,
            page_size,
            check_type=check_type,
            gqjgstate=gqjgstate,
            pilotname=pilotname,
        )
        return rows, total

    def fetch_all_pc(
        self,
        *,
        check_type: str,
        page_size: int = 100,
        gqjgstate: str = "",
        on_page: Callable[[int, int, int], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        def fetch(page: int, size: int) -> tuple[list[dict[str, Any]], int]:
            rows, total = self.fetch_pc_page(page, size, check_type=check_type, gqjgstate=gqjgstate)
            if on_page:
                on_page(page, len(rows), total)
            return rows, total

        return collect_check_pages(page_size, fetch, should_stop=should_stop)

    def request_line_page(
        self,
        page: int,
        page_size: int = 100,
        *,
        gqjg_state: str = "",
        pilotname: str = "",
    ) -> tuple[Any, list[dict[str, Any]], int]:
        response = self.protocol._post(
            LINE_LIST_PATH,
            build_line_list_form(page, page_size, gqjg_state=gqjg_state, pilotname=pilotname),
            referer=self.protocol._url(LINE_REFERER),
        )
        rows, total = parse_check_page(_json(response))
        return response, rows, total

    def fetch_line_page(
        self,
        page: int,
        page_size: int = 100,
        *,
        gqjg_state: str = "",
        pilotname: str = "",
    ) -> tuple[list[dict[str, Any]], int]:
        _response, rows, total = self.request_line_page(
            page,
            page_size,
            gqjg_state=gqjg_state,
            pilotname=pilotname,
        )
        return rows, total

    def fetch_all_line(
        self,
        *,
        page_size: int = 100,
        gqjg_state: str = "",
        on_page: Callable[[int, int, int], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        def fetch(page: int, size: int) -> tuple[list[dict[str, Any]], int]:
            rows, total = self.fetch_line_page(page, size, gqjg_state=gqjg_state)
            if on_page:
                on_page(page, len(rows), total)
            return rows, total

        return collect_check_pages(page_size, fetch, should_stop=should_stop)


def iter_pc_modes(mode: str) -> list[str]:
    key = _text(mode).lower() or "all"
    if key in {"pic", "pc-pic", "captain", "机长"}:
        return ["PC-PIC"]
    if key in {"cp", "pc-cp", "fo", "副驾驶"}:
        return ["PC-CP"]
    if key in {"all", "全部", ""}:
        return ["PC-PIC", "PC-CP"]
    raise ValueError("熟练检查范围只能是全部／机长／副驾驶")
