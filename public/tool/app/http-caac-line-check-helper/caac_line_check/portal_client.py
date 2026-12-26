from __future__ import annotations

import time
from typing import Callable

import requests

from caac_protocol import (
    BASE_URL,
    CaacCheckListClient,
    CaacContractError,
    CaacProtocolClient,
    CaacProtocolError,
    CaacSessionExpired,
    credential_summary,
    flatten_line_row,
    format_credentials,
    line_headers,
)


PortalError = CaacProtocolError
PortalSessionExpired = CaacSessionExpired
PortalContractError = CaacContractError

OnPage = Callable[[int, int, int], None]
ShouldStop = Callable[[], bool]


class PortalClient:
    def __init__(
        self,
        session: requests.Session | None = None,
        base_url: str = BASE_URL,
        timeout: int = 30,
    ) -> None:
        self.protocol = CaacProtocolClient(session, base_url, timeout)
        self.session = self.protocol.session
        self.base_url = self.protocol.base_url
        self.timeout = timeout
        self.request_lock = self.protocol.request_lock
        self.copyable_credentials = ""
        self.verified_at = ""

    @property
    def cookies(self) -> dict[str, str]:
        return self.protocol.cookies

    @property
    def checks(self) -> CaacCheckListClient:
        return CaacCheckListClient(self.protocol)

    def load_credentials(self, source: str) -> dict[str, object]:
        cookies, total = self.protocol.load_credentials(source)
        self.copyable_credentials = format_credentials(cookies)
        self.verified_at = time.strftime("%Y-%m-%d %H:%M:%S")
        return {**credential_summary(cookies), "verifiedAt": self.verified_at, "total": total}

    def check_session(self) -> None:
        self.protocol.check_session()

    def require_credentials(self) -> None:
        if not self.cookies:
            raise PortalSessionExpired("请先验证菊芳登录凭据")

    def fetch_export_rows(
        self,
        *,
        page_size: int = 100,
        on_page: OnPage | None = None,
        should_stop: ShouldStop | None = None,
    ) -> tuple[list[dict[str, str]], int]:
        self.require_credentials()
        raw_rows, total = self.checks.fetch_all_line(
            page_size=page_size,
            on_page=on_page,
            should_stop=should_stop,
        )
        return [flatten_line_row(row) for row in raw_rows], total

    def headers(self) -> list[str]:
        return line_headers()

    def invalidate_credentials(self) -> None:
        self.clear_credentials()

    def clear_credentials(self) -> None:
        self.protocol.clear_credentials()
        self.copyable_credentials = ""
        self.verified_at = ""

    def close(self) -> None:
        self.protocol.close()


__all__ = [
    "PortalClient",
    "PortalContractError",
    "PortalError",
    "PortalSessionExpired",
]
