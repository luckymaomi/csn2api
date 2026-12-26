from __future__ import annotations

import random
from typing import Callable

import requests

from oa_protocol import (
    OaProtocolClient,
    OaProtocolError,
    OaSessionExpired,
    credential_summary,
    format_credentials,
)

from ...catalog import ApiCatalog, EndpointRecord
from ..errors import ExecutionError, SessionExpiredError
from ..session_keepalive import SessionKeepAlive
from .workflows import execute_count, execute_read


def random_oa_keepalive_interval() -> int:
    return random.randint(120, 180)


class OaAdapter:
    """OA 会话入口；分页与已阅生产调用由共享 core 执行。"""

    def __init__(
        self,
        catalog: ApiCatalog,
        session_factory: Callable[[], requests.Session] = requests.Session,
        timeout_seconds: float | tuple[float, float] | None = None,
        keepalive_interval_factory: Callable[[], int] = random_oa_keepalive_interval,
    ) -> None:
        self.catalog = catalog
        self.session_factory = session_factory
        self.timeout_seconds = timeout_seconds
        self.protocol: OaProtocolClient | None = None
        self.cookies: dict[str, str] = {}
        keepalive_join_seconds = 60 if timeout_seconds is None else int(
            timeout_seconds[1] if isinstance(timeout_seconds, tuple) else timeout_seconds
        )
        self.keepalive = SessionKeepAlive(
            keepalive_interval_factory,
            max(1, keepalive_join_seconds),
            "oa-cookie-keepalive",
        )

    def load_credentials(self, source: str) -> dict[str, object]:
        self.clear_credentials()
        protocol = OaProtocolClient(self.session_factory, timeout_seconds=self.timeout_seconds)
        try:
            cookies, _identity = protocol.load_credentials(source)
        except OaSessionExpired as error:
            protocol.close()
            raise SessionExpiredError(str(error)) from error
        except OaProtocolError as error:
            protocol.close()
            raise ExecutionError(str(error)) from error
        self.protocol, self.cookies = protocol, cookies
        self.keepalive.record_success()
        self.keepalive.start(self._check_session)
        return {**self.session_status(), "credentials": format_credentials(cookies)}

    def clear_credentials(self) -> None:
        self.keepalive.stop()
        self.cookies = {}
        if self.protocol is not None:
            self.protocol.close()
        self.protocol = None

    def session_status(self) -> dict[str, object]:
        return {
            **credential_summary(self.cookies),
            "ready": bool(self.cookies),
            "identity": dict(self.protocol.identity) if self.protocol and self.protocol.identity else None,
            "keepAlive": self.keepalive.status(bool(self.cookies)),
        }

    def protocol_for_workbench(self, entry: str) -> OaProtocolClient:
        if entry != "http-oa-read-helper":
            raise ExecutionError("OA 工作台没有登记共享协议")
        return self._core()

    def _core(self) -> OaProtocolClient:
        if self.protocol is None or not self.cookies:
            raise SessionExpiredError("请先载入有效 OA Cookie")
        return self.protocol

    def execute(
        self,
        record: EndpointRecord,
        supplied: dict[str, object],
        progress_callback: Callable[[dict[str, object]], None] | None = None,
    ) -> dict[str, object]:
        try:
            if record.full_id == "oa-read.count":
                return execute_count(record, self._core())
            if record.full_id == "oa-read.read":
                return execute_read(record, supplied, self._core(), progress_callback)
            raise ExecutionError("当前 OA 系统不支持该业务接口")
        except OaSessionExpired as error:
            self.clear_credentials()
            self.keepalive.mark_expired()
            raise SessionExpiredError(str(error)) from error
        except OaProtocolError as error:
            raise ExecutionError(str(error)) from error

    def _check_session(self) -> str:
        try:
            return str(self._core().check_session() or "")
        except OaSessionExpired as error:
            self.clear_credentials()
            raise SessionExpiredError(str(error)) from error

    def close(self) -> None:
        self.clear_credentials()
