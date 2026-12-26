"""对 start_all 统一网关发请求。"""

from __future__ import annotations

import time
from typing import Any

import requests


FINAL_PHASES = {
    "completed",
    "partial_failure",
    "failed",
    "session_expired",
    "stopped",
    "terminated",
}


def json_response(response: requests.Response, label: str) -> dict[str, Any]:
    try:
        payload = response.json()
    except ValueError as error:
        raise RuntimeError(f"{label} 未返回 JSON（HTTP {response.status_code}）") from error
    if not isinstance(payload, dict):
        raise RuntimeError(f"{label} JSON 根节点不是对象")
    if response.status_code >= 400:
        detail = payload.get("error") or payload.get("message") or payload
        raise RuntimeError(f"{label} HTTP {response.status_code}：{detail}")
    return payload


def get_json(base_url: str, path: str, *, timeout: float = 60) -> dict[str, Any]:
    response = requests.get(f"{base_url}{path}", timeout=timeout)
    return json_response(response, path)


def post_json(base_url: str, path: str, payload: dict[str, object], *, timeout: float = 120) -> dict[str, Any]:
    response = requests.post(f"{base_url}{path}", json=payload, timeout=timeout)
    return json_response(response, path)


def wait_phase(
    base_url: str,
    status_path: str,
    *,
    timeout_seconds: float = 600,
    poll_seconds: float = 0.4,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    last: dict[str, Any] = {}
    while time.monotonic() < deadline:
        last = get_json(base_url, status_path)
        phase = str(last.get("phase", "") or "")
        if phase in FINAL_PHASES:
            return last
        time.sleep(poll_seconds)
    raise TimeoutError(f"{status_path} 等待结束超时，最后 phase={last.get('phase')}")


def app_path(entry: str, suffix: str) -> str:
    return f"/apps/{entry}{suffix}"
