from __future__ import annotations

import sys
import unittest
from pathlib import Path

SHARED_ROOT = Path(__file__).resolve().parents[2] / "public" / "tool" / "app" / "_shared"
if str(SHARED_ROOT) not in sys.path:
    sys.path.insert(0, str(SHARED_ROOT))

from csn2api_runtime.batch_reset import apply_batch_reset, reset_message  # noqa: E402


class BatchResetHelperTest(unittest.TestCase):
    def test_apply_batch_reset_keeps_session_and_optional_preserve(self) -> None:
        initial = {
            "phase": "waiting_credentials",
            "message": "等待验证",
            "session": {"verified": False},
            "progress": {"total": 0, "completed": 0},
            "results": [],
            "logs": [],
            "metadata": {"loaded": False},
        }
        session = {
            "verified": True,
            "verifiedAt": "2026-12-25 20:00:00",
            "identity": {"name": "测试"},
        }
        preserve = {"metadata": {"loaded": True, "options": ["A"]}}

        state = apply_batch_reset(initial, session, preserve=preserve)
        self.assertEqual(state["phase"], "credentials_ready")
        self.assertEqual(state["message"], reset_message(verified=True))
        self.assertTrue(state["session"]["verified"])
        self.assertEqual(state["session"]["identity"]["name"], "测试")
        self.assertEqual(state["metadata"]["options"], ["A"])
        self.assertEqual(state["results"], [])
        self.assertEqual(len(state["logs"]), 1)

    def test_apply_batch_reset_unverified_message(self) -> None:
        state = apply_batch_reset(
            {"phase": "waiting_credentials", "message": "等待验证", "session": {}, "logs": [], "results": []},
            {"verified": False},
        )
        self.assertEqual(state["phase"], "waiting_credentials")
        self.assertEqual(state["message"], reset_message(verified=False))
        self.assertEqual(state["results"], [])
        self.assertFalse(state["session"]["verified"])


if __name__ == "__main__":
    unittest.main()
