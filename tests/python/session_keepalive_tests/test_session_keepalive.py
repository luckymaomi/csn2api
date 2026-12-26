from __future__ import annotations

import sys
import threading
import unittest
from pathlib import Path

API_DOCS_ROOT = Path(__file__).resolve().parents[3] / "public" / "tool" / "app" / "api-docs"
SHARED_ROOT = Path(__file__).resolve().parents[3] / "public" / "tool" / "app" / "_shared"
for path in (str(API_DOCS_ROOT), str(SHARED_ROOT)):
    if path not in sys.path:
        sys.path.insert(0, path)

from api_docs.systems.session_keepalive import SessionKeepAlive


class SessionKeepAliveTests(unittest.TestCase):
    def test_waits_then_runs_read_only_check_and_stops_cleanly(self) -> None:
        checked = threading.Event()
        keepalive = SessionKeepAlive(lambda: 1, 1, "test-cookie-keepalive")

        def check() -> str:
            checked.set()
            return "探活摘要"

        keepalive.start(check)
        self.assertTrue(checked.wait(2))

        state = keepalive.status(True)
        self.assertEqual(state["state"], "healthy")
        self.assertTrue(state["running"])
        self.assertEqual(state["lastProbeSummary"], "探活摘要")
        self.assertGreaterEqual(int(state["nextIntervalSeconds"] or 0), 1)

        keepalive.stop()
        self.assertEqual(keepalive.status(True)["state"], "stopped")
        self.assertFalse(keepalive.status(True)["running"])


if __name__ == "__main__":
    unittest.main()
