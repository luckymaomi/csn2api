from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .credential_bundle import parse_credential_bundle
from .credential_pool import CredentialSlot, SystemPool, default_label, new_slot_id
from .supervisor import RuntimeSupervisor


_MISSING = object()
_ROTATION_SECONDS = 90


class KeepAliveView:
    """Exposes central keepalive status without creating a workbench loop."""

    def __init__(self, keepalive: object) -> None:
        self._keepalive = keepalive

    def start(self, *_args: object, **_kwargs: object) -> None:
        return

    def stop(self) -> None:
        return

    def record_success(self) -> None:
        return

    def mark_expired(self) -> None:
        mark_expired = getattr(self._keepalive, "mark_expired", None)
        if callable(mark_expired):
            mark_expired()

    def status(self, ready: bool) -> dict[str, object]:
        status = getattr(self._keepalive, "status", None)
        return status(ready) if callable(status) else {"state": "stopped", "running": False}


@dataclass
class ClientBinding:
    client: object
    original: dict[str, object]


class SharedSessions:
    """Coordinates shared adapters plus per-system credential pools."""

    def __init__(self, supervisor: RuntimeSupervisor) -> None:
        self.supervisor = supervisor
        executor = supervisor.shared_executor
        if executor is None:
            raise RuntimeError("共享会话基座需要已注册系统协议适配器")
        self.executor = executor
        self.lock = threading.RLock()
        self._verified_at: dict[str, str] = {}
        self._bindings: dict[str, dict[str, ClientBinding]] = {}
        self._pools: dict[str, SystemPool] = {}
        self._rotation_stop = threading.Event()
        self._rotation_thread = threading.Thread(
            target=self._rotation_loop,
            name="csn2api-credential-pool-rotation",
            daemon=True,
        )
        self._rotation_thread.start()

    def request(self, method: str, body: bytes | None = None) -> tuple[int, dict[str, object]]:
        if method == "GET":
            with self.supervisor.lock, self.lock:
                return 200, self.executor.export_credential_bundle()
        if method != "POST":
            return 405, {"error": "不支持的凭据操作"}
        try:
            raw = json.loads((body or b"{}").decode("utf-8"))
            credentials = parse_credential_bundle(raw, allowed_system_ids=set(self.executor.adapters))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            return 400, {"error": str(error)}

        imported: list[str] = []
        failed: list[dict[str, str]] = []
        for system_id, value in credentials.items():
            try:
                self.add_or_replace_slot(system_id, value)
                imported.append(system_id)
            except Exception as error:
                failed.append({"systemId": system_id, "error": str(error)})
        return 200, {
            "imported": imported,
            "failed": failed,
            "sessions": self.statuses(),
            "pools": self.pools(),
        }

    def clear(self, system_id: str, *, force: bool = False) -> dict[str, object]:
        if force:
            with self.lock:
                if system_id not in self.executor.adapters:
                    raise ValueError("会话所属系统不存在")
                self._clear_system(system_id)
                return {"sessions": {system_id: self.executor.session_status(system_id)}, "pools": self.pools()}
        with self.supervisor.lock, self.lock:
            if system_id not in self.executor.adapters:
                raise ValueError("会话所属系统不存在")
            if self.supervisor.busy_for_system(system_id):
                raise RuntimeError("当前系统有任务运行中，暂不能清除或替换会话")
            self._clear_system(system_id)
            return {"sessions": self.statuses(), "pools": self.pools()}

    def add_or_replace_slot(
        self,
        system_id: str,
        credentials: str,
        *,
        label: str = "",
        slot_id: str | None = None,
        activate: bool = True,
    ) -> dict[str, object]:
        with self.supervisor.lock, self.lock:
            if system_id not in self.executor.adapters:
                raise ValueError("会话所属系统不存在")
            if self.supervisor.busy_for_system(system_id):
                raise RuntimeError("当前系统有任务运行中，暂不能替换会话")
            pool = self._pool(system_id)
            if pool.locked and activate and pool.active_slot_id and slot_id != pool.active_slot_id:
                raise RuntimeError("当前入口已锁定账号，请先解锁再切换或注入新凭据")

            status = self._load_into_adapter(system_id, credentials)
            identity = status.get("identity") if isinstance(status.get("identity"), dict) else None
            verified_at = str(status.get("verifiedAt") or self._verified_at.get(system_id, "") or "")
            target_id = slot_id or new_slot_id()
            slot_label = (label or "").strip() or default_label(identity, f"凭据 {len(pool.slots) + 1}")
            pool.slots[target_id] = CredentialSlot(
                slot_id=target_id,
                label=slot_label,
                credentials=credentials.strip(),
                identity=dict(identity) if identity else None,
                verified_at=verified_at,
                ready=True,
                cookie_count=int(status.get("cookieCount", 0) or 0),
            )
            if activate:
                pool.active_slot_id = target_id
            return {
                "slotId": target_id,
                "sessions": self.statuses(),
                "pools": self.pools(),
            }

    def activate_slot(self, system_id: str, slot_id: str) -> dict[str, object]:
        with self.supervisor.lock, self.lock:
            pool = self._require_pool(system_id)
            if pool.locked and pool.active_slot_id and pool.active_slot_id != slot_id:
                raise RuntimeError("当前入口已锁定账号，请先解锁再切换")
            if self.supervisor.busy_for_system(system_id):
                raise RuntimeError("当前系统有任务运行中，暂不能切换账号")
            slot = pool.slots.get(slot_id)
            if slot is None:
                raise ValueError("凭据槽不存在")
            if not slot.credentials:
                raise ValueError("凭据槽没有可注入的内容")
            self._load_into_adapter(system_id, slot.credentials)
            status = self.executor.session_status(system_id)
            slot.ready = bool(status.get("ready"))
            slot.identity = dict(status["identity"]) if isinstance(status.get("identity"), dict) else slot.identity
            slot.cookie_count = int(status.get("cookieCount", 0) or 0)
            slot.verified_at = str(self._verified_at.get(system_id, slot.verified_at) or "")
            slot.last_error = ""
            pool.active_slot_id = slot_id
            return {"sessions": self.statuses(), "pools": self.pools()}

    def set_locked(self, system_id: str, locked: bool) -> dict[str, object]:
        with self.supervisor.lock, self.lock:
            pool = self._require_pool(system_id)
            if locked and not pool.active_slot_id:
                raise RuntimeError("请先注入或选择一个生效账号再锁定")
            if not locked and self.supervisor.busy_for_system(system_id):
                raise RuntimeError("任务运行中不能解锁账号")
            pool.locked = bool(locked)
            return {"sessions": self.statuses(), "pools": self.pools()}

    def remove_slot(self, system_id: str, slot_id: str) -> dict[str, object]:
        with self.supervisor.lock, self.lock:
            pool = self._require_pool(system_id)
            if slot_id not in pool.slots:
                raise ValueError("凭据槽不存在")
            if pool.locked and pool.active_slot_id == slot_id:
                raise RuntimeError("已锁定的当前账号不能删除，请先解锁")
            if self.supervisor.busy_for_system(system_id) and pool.active_slot_id == slot_id:
                raise RuntimeError("当前系统有任务运行中，暂不能删除生效账号")
            was_active = pool.active_slot_id == slot_id
            del pool.slots[slot_id]
            if was_active:
                pool.active_slot_id = None
                pool.locked = False
                self._clear_adapter_only(system_id)
                next_ready = next((slot for slot in pool.ordered_slots() if slot.ready and slot.credentials), None)
                if next_ready is not None:
                    self._load_into_adapter(system_id, next_ready.credentials)
                    pool.active_slot_id = next_ready.slot_id
            if not pool.slots:
                self._pools.pop(system_id, None)
            return {"sessions": self.statuses(), "pools": self.pools()}

    def statuses(self) -> dict[str, dict[str, object]]:
        with self.supervisor.lock, self.lock:
            sessions = self.executor.all_session_statuses()
            for system_id, status in sessions.items():
                verified_at = self._verified_at.get(system_id, "")
                if verified_at:
                    status["verifiedAt"] = verified_at
                pool = self._pools.get(system_id)
                if pool is not None:
                    status["pool"] = {
                        "activeSlotId": pool.active_slot_id,
                        "locked": pool.locked,
                        "slotCount": len(pool.slots),
                    }
                if status.get("ready") is True:
                    if system_id not in self._bindings:
                        self._attach_system(system_id, status)
                    for target in self._targets(system_id):
                        manager = getattr(target.server, "run_manager", None)
                        self._sync_manager(manager, status)
                elif system_id in self._bindings:
                    self._detach_system(system_id)
            return sessions

    def pools(self) -> dict[str, dict[str, object]]:
        return {system_id: pool.to_public() for system_id, pool in self._pools.items()}

    def session_status(self, system_id: str) -> dict[str, object]:
        return self.statuses().get(system_id, {"ready": False})

    def require_work_ready(self, system_id: str) -> str | None:
        """Block workbench writes when login is missing or multi-slot pool is unlocked."""
        with self.supervisor.lock, self.lock:
            status = self.executor.session_status(system_id)
            if status.get("ready") is not True:
                return "请先验证登录"
            pool = self._pools.get(system_id)
            if pool is not None and len(pool.slots) >= 2 and not pool.locked:
                return "多账号时请先锁定当前生效账号再执行任务"
            return None

    def systems(self) -> list[dict[str, object]]:
        systems = getattr(self.executor.catalog, "systems", {})
        values = systems.values() if isinstance(systems, dict) else systems
        return [item for item in values if isinstance(item, dict)]

    def snapshot(self) -> dict[str, object]:
        return {
            "systems": self.systems(),
            "sessions": self.statuses(),
            "pools": self.pools(),
        }

    def _load_into_adapter(self, system_id: str, credentials: str) -> dict[str, object]:
        self._clear_adapter_only(system_id)
        try:
            self.executor.load_credentials(credentials, system_id)
            self._verified_at[system_id] = datetime.now().isoformat(timespec="seconds")
            status = self.executor.session_status(system_id)
            status["verifiedAt"] = self._verified_at[system_id]
            self._attach_system(system_id, status)
            return status
        except Exception:
            self._clear_adapter_only(system_id)
            raise

    def _clear_system(self, system_id: str) -> None:
        self._clear_adapter_only(system_id)
        self._pools.pop(system_id, None)

    def _clear_adapter_only(self, system_id: str) -> None:
        self.executor.clear_credentials(system_id)
        self._verified_at.pop(system_id, None)
        self._detach_system(system_id)

    def _pool(self, system_id: str) -> SystemPool:
        pool = self._pools.get(system_id)
        if pool is None:
            pool = SystemPool()
            self._pools[system_id] = pool
        return pool

    def _require_pool(self, system_id: str) -> SystemPool:
        if system_id not in self.executor.adapters:
            raise ValueError("会话所属系统不存在")
        return self._pool(system_id)

    def _rotation_loop(self) -> None:
        while not self._rotation_stop.wait(_ROTATION_SECONDS):
            try:
                self._rotate_unlocked_pools()
            except Exception:
                continue

    def _rotate_unlocked_pools(self) -> None:
        with self.supervisor.lock, self.lock:
            for system_id, pool in list(self._pools.items()):
                if pool.locked or len(pool.slots) < 2:
                    continue
                if self.supervisor.busy_for_system(system_id):
                    continue
                next_id = pool.next_slot_id()
                if not next_id or next_id == pool.active_slot_id:
                    continue
                slot = pool.slots.get(next_id)
                if slot is None or not slot.credentials:
                    continue
                try:
                    self._load_into_adapter(system_id, slot.credentials)
                    status = self.executor.session_status(system_id)
                    slot.ready = bool(status.get("ready"))
                    slot.identity = (
                        dict(status["identity"]) if isinstance(status.get("identity"), dict) else slot.identity
                    )
                    slot.cookie_count = int(status.get("cookieCount", 0) or 0)
                    slot.verified_at = str(self._verified_at.get(system_id, slot.verified_at) or "")
                    slot.last_error = ""
                    pool.active_slot_id = next_id
                except Exception as error:
                    slot.ready = False
                    slot.last_error = str(error)

    def _attach_system(self, system_id: str, status: dict[str, object]) -> None:
        adapter = self.executor.adapters[system_id]
        protocol_for_workbench = getattr(adapter, "protocol_for_workbench", None)
        keepalive = getattr(adapter, "keepalive", None)
        if not callable(protocol_for_workbench) or keepalive is None:
            raise ValueError("系统协议适配器未登记共享工作台协议")

        plans: list[tuple[object, object, object, object, dict[str, object]]] = []
        for target in self._targets(system_id):
            manager = getattr(target.server, "run_manager", None)
            client = getattr(manager, "client", None)
            if client is None:
                raise ValueError(f"{target.name} 没有可共享的业务客户端")
            protocol = protocol_for_workbench(target.entry)
            original = self._capture_client_state(client)
            plans.append((target, manager, client, protocol, original))

        bindings: dict[str, ClientBinding] = {}
        try:
            for target, manager, client, protocol, original in plans:
                entry = target.entry
                binding = ClientBinding(client, original)
                bindings[entry] = binding
                self._set_client_value(client, "protocol", protocol)
                shared_ieb = getattr(adapter, "ieb", None)
                if shared_ieb is not None and hasattr(client, "ieb"):
                    self._set_client_value(client, "ieb", shared_ieb)
                    if "session" in vars(client):
                        self._set_client_value(client, "session", shared_ieb.session)
                if "cookies" in vars(client):
                    self._set_client_value(client, "cookies", dict(getattr(adapter, "cookies", {})))
                if "keepalive" in vars(client):
                    self._set_client_value(client, "keepalive", KeepAliveView(keepalive))
                if "copyable_credentials" in vars(client):
                    self._set_client_value(client, "copyable_credentials", "")
                if "verified_at" in vars(client):
                    self._set_client_value(client, "verified_at", str(status.get("verifiedAt", "") or ""))
                self._set_client_value(client, "clear_credentials", self._clear_callback(system_id))
                self._sync_manager(manager, status)
        except Exception:
            for binding in reversed(list(bindings.values())):
                self._restore_binding(binding)
            raise
        self._bindings[system_id] = bindings

    def _detach_system(self, system_id: str) -> None:
        bindings = self._bindings.pop(system_id, {})
        for entry, binding in bindings.items():
            target = self.supervisor.targets.get(entry)
            manager = getattr(target.server, "run_manager", None) if target else None
            self._restore_binding(binding)
            self._sync_manager(manager, {"ready": False, "keepAlive": {"running": False, "state": "stopped"}})

    def _restore_binding(self, binding: ClientBinding) -> None:
        for name, value in binding.original.items():
            if value is _MISSING:
                vars(binding.client).pop(name, None)
            else:
                self._set_client_value(binding.client, name, value)
        clear = binding.original.get("clear_credentials")
        if callable(clear):
            clear()

    def _clear_callback(self, system_id: str) -> Callable[[], None]:
        def clear_shared_session() -> None:
            self.clear(system_id, force=True)

        return clear_shared_session

    @staticmethod
    def _capture_client_state(client: object) -> dict[str, object]:
        values = vars(client)
        names = {
            "protocol",
            "ieb",
            "session",
            "cookies",
            "keepalive",
            "copyable_credentials",
            "verified_at",
            "clear_credentials",
        }
        return {
            name: getattr(client, name) if name == "clear_credentials" or name in values else _MISSING
            for name in names
        }

    @staticmethod
    def _set_client_value(client: object, name: str, value: object) -> None:
        setattr(client, name, value)

    @staticmethod
    def _sync_manager(manager: object | None, status: dict[str, object]) -> None:
        state = getattr(manager, "_state", None)
        if not isinstance(state, dict) or not isinstance(state.get("session"), dict):
            return
        SharedSessions._update_manager_state(state, status)

    @staticmethod
    def _update_manager_state(state: dict[str, object], status: dict[str, object]) -> None:
        ready = status.get("ready") is True
        current_session = state["session"]
        assert isinstance(current_session, dict)
        state["session"] = {
            **current_session,
            "verified": ready,
            "verifiedAt": str(status.get("verifiedAt", "") or "") if ready else "",
            "cookieCount": int(status.get("cookieCount", 0) or 0) if ready else 0,
            "identity": status.get("identity") if ready else None,
            "keepAlive": status.get("keepAlive", {}),
        }
        if not ready:
            state["session"]["typeCount"] = 0
            state["session"]["typeVersion"] = ""
        phase = state.get("phase")
        if ready and phase == "waiting_credentials":
            state["phase"] = "credentials_ready"
        elif not ready and phase == "credentials_ready":
            state["phase"] = "waiting_credentials"
        state["message"] = "登录已验证" if ready else "登录未验证"

    def _targets(self, system_id: str) -> list[object]:
        return [
            target for target in self.supervisor.targets.values()
            if target.entry != "api-docs" and target.system_id == system_id
        ]


__all__ = ["KeepAliveView", "SharedSessions"]
