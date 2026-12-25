"""In-memory credential slots per system: active pointer + optional lock."""

from __future__ import annotations

from dataclasses import dataclass, field
from uuid import uuid4


@dataclass
class CredentialSlot:
    slot_id: str
    label: str
    credentials: str
    identity: dict[str, object] | None = None
    verified_at: str = ""
    ready: bool = False
    cookie_count: int = 0
    last_error: str = ""

    def to_public(self, *, active: bool, locked: bool) -> dict[str, object]:
        identity = dict(self.identity) if isinstance(self.identity, dict) else None
        return {
            "slotId": self.slot_id,
            "label": self.label,
            "ready": self.ready,
            "verifiedAt": self.verified_at,
            "cookieCount": self.cookie_count,
            "identity": identity,
            "lastError": self.last_error,
            "active": active,
            "locked": locked and active,
        }


@dataclass
class SystemPool:
    slots: dict[str, CredentialSlot] = field(default_factory=dict)
    active_slot_id: str | None = None
    locked: bool = False

    def ordered_slots(self) -> list[CredentialSlot]:
        return sorted(self.slots.values(), key=lambda item: (item.verified_at, item.slot_id))

    def active_slot(self) -> CredentialSlot | None:
        if not self.active_slot_id:
            return None
        return self.slots.get(self.active_slot_id)

    def next_slot_id(self) -> str | None:
        ordered = [slot.slot_id for slot in self.ordered_slots() if slot.ready and slot.credentials]
        if len(ordered) < 2:
            return None
        if not self.active_slot_id or self.active_slot_id not in ordered:
            return ordered[0]
        index = ordered.index(self.active_slot_id)
        return ordered[(index + 1) % len(ordered)]

    def to_public(self) -> dict[str, object]:
        active = self.active_slot_id
        return {
            "activeSlotId": active,
            "locked": self.locked,
            "slotCount": len(self.slots),
            "slots": [
                slot.to_public(active=slot.slot_id == active, locked=self.locked)
                for slot in self.ordered_slots()
            ],
        }


def new_slot_id() -> str:
    return uuid4().hex[:12]


def default_label(identity: dict[str, object] | None, fallback: str) -> str:
    if isinstance(identity, dict):
        for key in ("name", "displayName", "userName", "employeeName"):
            value = str(identity.get(key, "") or "").strip()
            if value:
                employee = str(identity.get("employeeId") or identity.get("empId") or "").strip()
                return f"{value}({employee})" if employee else value
        employee = str(identity.get("employeeId") or identity.get("empId") or "").strip()
        if employee:
            return employee
    return fallback


__all__ = [
    "CredentialSlot",
    "SystemPool",
    "default_label",
    "new_slot_id",
]
