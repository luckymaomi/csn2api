#!/usr/bin/env python3
"""按真实用户入口验收 API 文档与业务工作台。

本入口只负责凭据段落解析、参数校验和调度；具体系统用例位于
``scripts/real_verification``，不会维护第二套生产请求实现。
"""

from __future__ import annotations

import argparse
from pathlib import Path

from real_verification.common import (
    configure_import_paths,
    load_credential_sections,
    load_verification_inputs,
)
from real_verification.runner import CASE_SYSTEMS, RealVerifier


ROOT = Path(__file__).resolve().parents[1]
configure_import_paths()
CASE_NAMES = (
    "flight-detail",
    "flight-stats",
    "personnel-info",
    "lock-entry",
    "oa-read",
    "caac-pilot-export",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="按真实用户入口验收 API 文档与业务工作台")
    parser.add_argument(
        "--cookies-file",
        type=Path,
        default=ROOT / "cookie.txt",
        help="Markdown Cookie 模板或现有 cookie.txt",
    )
    parser.add_argument(
        "--scope",
        choices=("api", "app", "both"),
        default="both",
        help="验收 API、APP 或两者",
    )
    parser.add_argument(
        "--system",
        choices=("routine", "all", "ieb", "oa", "caac"),
        default="routine",
        help="默认只验收 IEB 与菊芳(caac)；all 会加入 OA",
    )
    parser.add_argument(
        "--set",
        action="append",
        default=[],
        metavar="KEY=VALUE",
        help="临时覆盖本地 Markdown 的验收参数；可重复填写",
    )
    parser.add_argument(
        "--case",
        action="append",
        choices=CASE_NAMES,
        default=[],
        help="只执行指定业务模块；可重复填写",
    )
    parser.add_argument("--allow-write", action="store_true", help="允许本轮明确授权的写操作")
    parser.add_argument(
        "--lock-confirmation",
        default="",
        help="必须与本地验收参数拼接出的员工号|类型|开始日期|结束日期|备注完全一致",
    )
    parser.add_argument("--oa-read-count", type=int, default=None, help="OA 已阅数量；本轮只能填写 1")
    parser.add_argument(
        "--start-all-shared",
        action="store_true",
        help="通过 start_all.py 统一网关验证 IEB API 与飞行经历工作台共享同一会话",
    )
    parser.add_argument("--staff-number", default="", help="start_all 共享验收用员工号")
    parser.add_argument("--staff-name", default="", help="start_all 共享验收用姓名")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if not args.cookies_file.is_file():
        print(f"凭据文件不存在：{args.cookies_file}")
        return 2
    sections = load_credential_sections(args.cookies_file)
    inputs = load_verification_inputs(args.cookies_file)
    if args.start_all_shared:
        if not sections.get("ieb"):
            print("本地验收参数缺少 IEB 会话")
            return 2
        if not args.staff_number.strip() or not args.staff_name.strip():
            print("start_all 共享验收需要 --staff-number 和 --staff-name")
            return 2
        from real_verification.start_all_shared import verify_start_all_shared

        return verify_start_all_shared(sections["ieb"], args.staff_number, args.staff_name)
    for assignment in args.set:
        key, separator, value = str(assignment).partition("=")
        if not separator or not key.strip() or not value.strip():
            print(f"验收参数覆盖格式无效：{assignment}")
            return 2
        inputs[key.strip()] = value.strip()
    routine_cases = {"flight-detail", "flight-stats", "personnel-info", "caac-pilot-export"}
    selected_cases = set(args.case) or (routine_cases if args.system == "routine" else set())
    case_systems = {CASE_SYSTEMS[name] for name in selected_cases}
    selected_systems = {
        "routine": {"ieb", "caac"},
        "all": {"ieb", "oa", "caac"},
    }.get(args.system, {args.system})
    if not case_systems.issubset(selected_systems):
        print("--case 与 --system 所属系统不一致")
        return 2
    required = case_systems or selected_systems
    missing = sorted(system for system in required if not sections.get(system))
    if missing:
        print(f"Cookie 模板缺少系统段落：{', '.join(missing)}")
        return 2
    required_inputs: set[str] = set()
    if "ieb" in required and (not selected_cases or selected_cases & {"flight-detail", "flight-stats", "personnel-info"}):
        required_inputs.add("iebStaffNumber")
    if "ieb" in required and (not selected_cases or "flight-detail" in selected_cases):
        required_inputs.update({"iebStaffName", "flightDetailMonth"})
    if "ieb" in required and (not selected_cases or "flight-stats" in selected_cases):
        required_inputs.update({"flightStartDate", "flightEndDate"})
    lock_selected = not selected_cases or "lock-entry" in selected_cases
    if "ieb" in required and lock_selected and (args.scope in {"app", "both"} or args.lock_confirmation):
        required_inputs.update(
            {"lockStaffNumber", "lockType", "lockStartDate", "lockEndDate", "lockRemark"}
        )
    if "caac" in required and (not selected_cases or "caac-pilot-export" in selected_cases):
        required_inputs.add("caacPilotName")
    missing_inputs = sorted(name for name in required_inputs if not inputs.get(name))
    if missing_inputs:
        print(f"本地验收参数缺少：{', '.join(missing_inputs)}")
        return 2
    if args.oa_read_count not in (None, 1):
        print("本轮 OA 已阅授权上限为 1 条")
        return 2
    if args.oa_read_count is not None and not args.allow_write:
        print("填写 --oa-read-count 时必须同时填写 --allow-write")
        return 2
    if args.lock_confirmation and not args.allow_write:
        print("填写 --lock-confirmation 时必须同时填写 --allow-write")
        return 2
    expected_lock = "|".join(
        inputs.get(name, "")
        for name in ("lockStaffNumber", "lockType", "lockStartDate", "lockEndDate", "lockRemark")
    )
    if args.allow_write and args.lock_confirmation and args.lock_confirmation != expected_lock:
        print("锁班确认串不匹配当前授权对象、日期、类型或备注")
        return 2
    verifier = RealVerifier(
        sections,
        inputs,
        args.scope,
        args.system,
        selected_cases,
        args.allow_write,
        args.lock_confirmation,
        args.oa_read_count,
    )
    return verifier.run()


if __name__ == "__main__":
    raise SystemExit(main())
