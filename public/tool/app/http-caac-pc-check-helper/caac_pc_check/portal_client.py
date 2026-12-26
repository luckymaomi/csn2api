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
    flatten_pc_row,
    format_credentials,
    iter_pc_modes,
    pc_headers,
    pc_side_label,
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
        mode: str,
        *,
        page_size: int = 100,
        on_page: OnPage | None = None,
        should_stop: ShouldStop | None = None,
    ) -> tuple[list[dict[str, str]], int]:
        self.require_credentials()
        rows: list[dict[str, str]] = []
        reported = 0
        for check_type in iter_pc_modes(mode):
            if should_stop and should_stop():
                break
            side = pc_side_label(check_type)
            raw_rows, total = self.checks.fetch_all_pc(
                check_type=check_type,
                page_size=page_size,
                on_page=on_page,
                should_stop=should_stop,
            )
            reported += total
            rows.extend(flatten_pc_row(row, side=side) for row in raw_rows)
        return rows, reported

    def headers(self) -> list[str]:
        return pc_headers()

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
