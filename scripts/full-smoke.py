#!/usr/bin/env python3
"""全量实战冒烟入口：经 start_all 点一遍各工作台。

有凭据的系统才测，没有的跳过。锁班默认要跑（写生产）；只有主人明确说不跑／--skip-lock 才跳过。

用法示例：
  python scripts/full-smoke.py
  python scripts/full-smoke.py --credentials-file _tmp/smoke_credentials.json
  python scripts/full-smoke.py --credentials-file _tmp/smoke_credentials.json --skip-lock
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = Path(__file__).resolve().parent
for path in (ROOT, SCRIPTS):
    value = str(path)
    if value not in sys.path:
        sys.path.insert(0, value)


from full_smoke.credentials import (  # noqa: E402
    collect_credentials_interactive,
    load_credentials_file,
    prompt_line,
    prompt_yes_no,
)
from full_smoke.dates import build_lock_window  # noqa: E402
from full_smoke.runner import SmokeConfig, run_full_smoke  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="全量实战冒烟：start_all 网关点工作台；无凭据跳过；锁班可选",
    )
    parser.add_argument(
        "--credentials-file",
        type=Path,
        help="凭据 JSON／Markdown／账号池 bundle；不填则交互粘贴",
    )
    lock = parser.add_mutually_exclusive_group()
    lock.add_argument(
        "--include-lock",
        action="store_true",
        help="明确包含锁班写操作（默认已是要跑，一般不用加）",
    )
    lock.add_argument(
        "--skip-lock",
        action="store_true",
        help="明确跳过锁班写操作（只有主人说不跑时才用）",
    )
    parser.add_argument("--staff-number", default="298838", help="查询／锁班默认员工号")
    parser.add_argument("--staff-name", default="桂宇博", help="查询／锁班默认姓名")
    parser.add_argument(
        "--build",
        action="store_true",
        help="开跑前强制 npm run build；默认有 dist 就直接用",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=ROOT / "_tmp" / "full_smoke_result.json",
        help="结果 JSON 路径",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    if args.credentials_file is not None:
        if not args.credentials_file.is_file():
            print(f"凭据文件不存在：{args.credentials_file}")
            return 2
        credentials = load_credentials_file(args.credentials_file)
    else:
        credentials = collect_credentials_interactive()

    staff_number = args.staff_number.strip() or "298838"
    staff_name = args.staff_name.strip() or "桂宇博"
    if args.credentials_file is None:
        override = prompt_line(f"查询／锁班对象员工号［默认 {staff_number}］：")
        if override:
            staff_number = override
        override = prompt_line(f"姓名［默认 {staff_name}］：")
        if override:
            staff_name = override

    window = build_lock_window()
    # 默认跑锁班；只有 --skip-lock 或主人明确答「不」才跳过
    if args.skip_lock:
        include_lock = False
    elif args.include_lock:
        include_lock = True
    elif args.credentials_file is not None:
        # 非交互带文件开跑：默认连锁班
        include_lock = True
        print(f"锁班默认开启：{window.label}；对象 {staff_name}({staff_number})")
    else:
        print(f"锁班窗口预览：{window.label}；对象 {staff_name}({staff_number})")
        include_lock = prompt_yes_no("本轮跑锁班写生产吗？（默认要跑）", default=True)

    config = SmokeConfig(
        credentials=credentials,
        staff_number=staff_number,
        staff_name=staff_name,
        include_lock=include_lock,
        lock_window=window,
        build=bool(args.build),
        report_path=args.report,
    )
    return run_full_smoke(config)


if __name__ == "__main__":
    raise SystemExit(main())
