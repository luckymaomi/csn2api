from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[3] / "public" / "tool" / "app" / "http-caac-pc-check-helper"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT.parent / "_shared"))

from caac_pc_check.manager import RunManager  # noqa: E402


class FakeKeepAlive:
    def status(self, ready: bool) -> dict[str, object]:
        return {"state": "healthy" if ready else "stopped", "running": ready, "nextIntervalSeconds": 45}

    def stop(self) -> None:
        return


class FakeClient:
    def __init__(self) -> None:
        self.keepalive = FakeKeepAlive()
        self.copyable_credentials = "session=test"
        self.calls: list[str] = []

    def load_credentials(self, _text: str) -> dict[str, object]:
        return {"verifiedAt": "2026-12-26 09:00:00", "cookieCount": 1, "total": 12}

    def check_session(self) -> None:
        return

    def fetch_export_rows(self, mode: str, *, page_size: int = 100, on_page=None, should_stop=None):
        del page_size, should_stop
        self.calls.append(mode)
        if on_page:
            on_page(1, 1, 1)
        row = {
            "被检查人": "示例机长",
            "英文姓名": "SAMPLE",
            "档案编号": "A001",
            "执照编号": "L001",
            "检查日期": "2026-01-15",
            "检查类型": "PC-PIC",
            "航空器型号": "B737",
            "本次检查基准月": "2026-01",
            "下次检查基准月": "2026-07",
            "状态码": "0",
            "状态": "正常",
            "检查结果码": "1",
            "检查结果": "通过",
            "检查员": "检查员甲",
            "备注": "",
            "人表熟练检查应对齐日": "2026-08-31",
            "检查侧": "机长",
        }
        return [row], 1

    def headers(self) -> list[str]:
        from caac_protocol import pc_headers

        return pc_headers()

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
            manager.run("pic")
            manager._thread.join(timeout=5)  # type: ignore[union-attr]
            state = manager.snapshot()
            self.assertEqual(state["phase"], "completed")
            self.assertTrue(state["downloads"]["excel"])  # type: ignore[index]
            self.assertEqual(client.calls, ["pic"])
            page = manager.results_page(0, 50)
            self.assertEqual(page["total"], 1)
            self.assertEqual(page["rows"][0]["被检查人"], "示例机长")  # type: ignore[index]
            path = manager.download_path()
            assert path is not None
            workbook = load_workbook(path)
            try:
                sheet = workbook.active
                self.assertEqual(sheet["A1"].value, "序号")
                self.assertEqual(sheet["B2"].value, "示例机长")
            finally:
                workbook.close()


if __name__ == "__main__":
    unittest.main()
