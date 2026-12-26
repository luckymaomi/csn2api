from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3] / "public" / "tool" / "app" / "http-caac-line-check-helper"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "_shared"))

from caac_line_check.manager import RunManager  # noqa: E402


class FakeKeepAlive:
    def status(self, ready: bool) -> dict[str, object]:
        return {"state": "healthy" if ready else "stopped", "running": ready, "nextIntervalSeconds": 45}

    def stop(self) -> None:
        return


class FakeClient:
    def __init__(self) -> None:
        self.keepalive = FakeKeepAlive()
        self.copyable_credentials = "session=test"
        self.calls = 0

    def load_credentials(self, _text: str) -> dict[str, object]:
        return {"verifiedAt": "2026-12-26 09:00:00", "cookieCount": 1, "total": 8}

    def check_session(self) -> None:
        return

    def fetch_export_rows(self, *, page_size: int = 100, on_page=None, should_stop=None):
        del page_size, should_stop
        self.calls += 1
        if on_page:
            on_page(1, 1, 1)
        row = {
            "姓名": "示例机长",
            "英文姓名": "SAMPLE",
            "档案编号": "A001",
            "执照编号": "L001",
            "检查时间": "2026-03-01",
            "下次检查时间": "2027-03",
            "基准月": "2026-03",
            "下次检查基准月": "2027-03",
            "检查类型": "航线检查",
            "飞机航线": "示例航线",
            "管理局": "中南",
            "航空公司": "CSG",
            "检查员": "检查员乙",
            "合格码": "1",
            "合格": "通过",
            "人表机长年度应对齐日": "2027-04-30",
        }
        return [row], 1

    def headers(self) -> list[str]:
        from caac_protocol import line_headers

        return line_headers()

    def invalidate_credentials(self) -> None:
        return

    def close(self) -> None:
        return


class ManagerTests(unittest.TestCase):
    def test_run_writes_excel_and_preview_rows(self) -> None:
        client = FakeClient()
        with tempfile.TemporaryDirectory() as directory:
            manager = RunManager(Path(directory), client)  # type: ignore[arg-type]
            manager.verify_credentials("session=test")
            manager.run()
            manager._thread.join(timeout=5)  # type: ignore[union-attr]
            state = manager.snapshot()
            self.assertEqual(state["phase"], "completed")
            self.assertTrue(state["downloads"]["excel"])  # type: ignore[index]
            self.assertEqual(client.calls, 1)
            page = manager.results_page(0, 50)
            self.assertEqual(page["total"], 1)
            self.assertEqual(page["rows"][0]["姓名"], "示例机长")  # type: ignore[index]
            path = manager.download_path()
            assert path is not None
            workbook = load_workbook(path)
            try:
                sheet = workbook.active
                self.assertEqual(sheet.title, "机长年度")
                self.assertEqual(sheet["B2"].value, "示例机长")
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
