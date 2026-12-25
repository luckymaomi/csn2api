from __future__ import annotations

import sys
import unittest
from pathlib import Path

SHARED_ROOT = Path(__file__).resolve().parents[2] / "public" / "tool" / "app" / "_shared"
if str(SHARED_ROOT) not in sys.path:
    sys.path.insert(0, str(SHARED_ROOT))

from csn2api_runtime.credential_pool import CredentialSlot, SystemPool, default_label, new_slot_id


class CredentialPoolTests(unittest.TestCase):
    def test_next_slot_rotates_ready_credentials(self) -> None:
        pool = SystemPool()
        first = new_slot_id()
        second = new_slot_id()
        pool.slots[first] = CredentialSlot(first, "A", "cookie-a", ready=True)
        pool.slots[second] = CredentialSlot(second, "B", "cookie-b", ready=True)
        pool.active_slot_id = first
        self.assertEqual(pool.next_slot_id(), second)
        pool.active_slot_id = second
        self.assertEqual(pool.next_slot_id(), first)

    def test_public_payload_marks_active_and_locked(self) -> None:
        pool = SystemPool()
        slot_id = new_slot_id()
        pool.slots[slot_id] = CredentialSlot(
            slot_id,
            "值班号",
            "cookie",
            identity={"name": "张三", "employeeId": "1001"},
            ready=True,
        )
        pool.active_slot_id = slot_id
        pool.locked = True
        payload = pool.to_public()
        self.assertEqual(payload["activeSlotId"], slot_id)
        self.assertTrue(payload["locked"])
        self.assertEqual(payload["slots"][0]["label"], "值班号")
        self.assertTrue(payload["slots"][0]["active"])
        self.assertTrue(payload["slots"][0]["locked"])

    def test_default_label_prefers_name_and_employee(self) -> None:
        self.assertEqual(default_label({"name": "李四", "employeeId": "2002"}, "凭据 1"), "李四(2002)")
        self.assertEqual(default_label({}, "凭据 1"), "凭据 1")


if __name__ == "__main__":
    unittest.main()
