from __future__ import annotations

import sys
import unittest
from pathlib import Path

SHARED = Path(__file__).resolve().parents[2] / "public" / "tool" / "app" / "_shared"
sys.path.insert(0, str(SHARED))

from caac_protocol.check_list import (  # noqa: E402
    align_date_from_next,
    flatten_line_row,
    flatten_pc_row,
    iter_pc_modes,
)


class CheckListTests(unittest.TestCase):
    def test_iter_pc_modes(self) -> None:
        self.assertEqual(iter_pc_modes("all"), ["PC-PIC", "PC-CP"])
        self.assertEqual(iter_pc_modes("pic"), ["PC-PIC"])
        self.assertEqual(iter_pc_modes("cp"), ["PC-CP"])

    def test_align_date_from_next_month(self) -> None:
        self.assertEqual(align_date_from_next("2026-07"), "2026-08-31")

    def test_flatten_pc_row(self) -> None:
        row = flatten_pc_row(
            {
                "PILOTNAME": "张三",
                "ARCHIVE_NO": "A1",
                "CHECK_DATE": "2026-01-02",
                "CHECK_TYPE": "PC-PIC",
                "NEXT_MONTN": "2026-07",
                "STATE": "0",
                "RESULT": "1",
            },
            side="机长",
        )
        self.assertEqual(row["被检查人"], "张三")
        self.assertEqual(row["检查侧"], "机长")
        self.assertEqual(row["状态"], "正常")
        self.assertEqual(row["人表熟练检查应对齐日"], "2026-08-31")

    def test_flatten_line_row(self) -> None:
        row = flatten_line_row(
            {
                "PILOTNAME": "李四",
                "PIOLTARCHIVENO": "B2",
                "CHECK_DATE": "2026-03-01",
                "NEXT_DATE": "2027-03",
                "RESULT": "1",
                "CHECK_TYPE_CN": "航线检查",
            }
        )
        self.assertEqual(row["姓名"], "李四")
        self.assertEqual(row["合格"], "通过")
        self.assertEqual(row["人表机长年度应对齐日"], "2027-04-30")


if __name__ == "__main__":
    unittest.main()
