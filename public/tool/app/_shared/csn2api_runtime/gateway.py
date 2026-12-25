from __future__ import annotations

import json
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .backend import request_backend
from .lan_assets import RUNTIME_CSS, RUNTIME_JS
from .lease import AccessLease
from .mime_types import content_type_for
from .shared_sessions import SharedSessions
from .supervisor import RuntimeSupervisor


HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailers",
    "transfer-encoding",
    "upgrade",
}


def create_gateway_server(
    dist_root: Path,
    supervisor: RuntimeSupervisor,
    lease: AccessLease,
    host: str,
    port: int,
) -> ThreadingHTTPServer:
    static_root = dist_root.resolve()
    shared_sessions = SharedSessions(supervisor)

    class Handler(BaseHTTPRequestHandler):
        server_version = "csn2api-lan/1"

        def log_message(self, format_string: str, *args: object) -> None:
            print(f"[csn2api] {self.client_address[0]} {format_string % args}")

        def do_GET(self) -> None:  # noqa: N802
            self._dispatch()

        def do_POST(self) -> None:  # noqa: N802
            self._dispatch()

        def do_DELETE(self) -> None:  # noqa: N802
            self._dispatch()

        def _dispatch(self) -> None:
            parsed = urlsplit(self.path)
            if parsed.path in {"", "/", "/tool"}:
                self._redirect("/tool/")
                return
            if parsed.path.startswith("/__runtime__/"):
                self._runtime(parsed.path)
                return
            if parsed.path == "/session-manager":
                self._redirect("/session-manager/")
                return
            if parsed.path.startswith("/session-manager/"):
                relative = parsed.path.removeprefix("/session-manager/") or "index.html"
                self._static(f"/tool/app/session-manager/{relative}")
                return
            if parsed.path == "/api-docs":
                self._redirect("/api-docs/")
                return
            if parsed.path.startswith("/apps/") and "/" not in parsed.path.removeprefix("/apps/"):
                self._redirect(f"{parsed.path}/")
                return
            route = self._target_route(parsed.path)
            if route is not None:
                entry, backend_path = route
                if self._is_session_route(entry, backend_path, self.command):
                    self._json({"error": "请先验证登录"}, HTTPStatus.CONFLICT)
                    return
                body = self._read_body()
                if entry != "api-docs" and self.command == "POST" and self._has_credentials(body):
                    self._json({"error": "工作台不接收独立 Cookie，请先验证登录"}, HTTPStatus.CONFLICT)
                    return
                if entry != "api-docs" and backend_path.startswith("/api/") and self.command == "POST":
                    target = supervisor.targets[entry]
                    if backend_path not in {"/api/stop", "/api/reset"}:
                        blocked = shared_sessions.require_work_ready(target.system_id)
                        if blocked:
                            status = (
                                HTTPStatus.UNAUTHORIZED
                                if blocked == "请先验证登录"
                                else HTTPStatus.CONFLICT
                            )
                            self._json({"error": blocked}, status)
                            return
                self._proxy(entry, backend_path, parsed.query, body)
                return
            if self.command != "GET":
                self._json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)
                return
            self._static(parsed.path)

        def _target_route(self, request_path: str) -> tuple[str, str] | None:
            if request_path.startswith("/api-docs/"):
                return "api-docs", "/" + request_path.removeprefix("/api-docs/")
            if not request_path.startswith("/apps/"):
                return None
            remainder = request_path.removeprefix("/apps/")
            entry, separator, child_path = remainder.partition("/")
            if entry not in supervisor.targets:
                return None
            return entry, "/" + child_path

        @staticmethod
        def _is_session_route(entry: str, backend_path: str, method: str) -> bool:
            if entry == "api-docs":
                if backend_path == "/api/universal-query/v1/sessions" and method == "GET":
                    return False
                return (
                    backend_path in {"/api/session", "/api/credentials"}
                    or backend_path == "/api/universal-query/v1/sessions"
                    or backend_path.startswith("/api/universal-query/v1/sessions/")
                )
            return backend_path == "/api/session" or backend_path.startswith("/api/session/")

        def _read_body(self) -> bytes | None:
            content_length = int(self.headers.get("Content-Length", "0") or 0)
            return self.rfile.read(content_length) if content_length else None

        @staticmethod
        def _has_credentials(body: bytes | None) -> bool:
            if not body:
                return False
            try:
                payload = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return False
            if not isinstance(payload, dict):
                return False
            return any(
                str(payload.get(field, "") or "").strip()
                for field in ("credentials", "credential", "credentialText")
            )

        def _proxy(self, entry: str, backend_path: str, query: str, body: bytes | None) -> None:
            with supervisor.lock:
                lease.observe(self.client_address[0], entry, busy=supervisor.busy())
                headers = {
                    name: value
                    for name, value in self.headers.items()
                    if name.lower() not in HOP_BY_HOP_HEADERS | {"host", "content-length"}
                }
                target_path = backend_path or "/"
                if query:
                    target_path += f"?{query}"
                try:
                    status, response_headers, content = request_backend(
                        supervisor,
                        entry,
                        self.command,
                        target_path,
                        body,
                        headers,
                    )
                except OSError as error:
                    self._json({"error": f"工作台暂不可用：{error}"}, HTTPStatus.BAD_GATEWAY)
                    return
                content_type = next(
                    (value for name, value in response_headers if name.lower() == "content-type"),
                    "",
                )
                if entry != "api-docs" and backend_path == "/api/status" and status == HTTPStatus.OK:
                    try:
                        snapshot = json.loads(content.decode("utf-8"))
                        target = supervisor.targets[entry]
                        session = shared_sessions.session_status(target.system_id)
                        snapshot["session"] = {
                            "verified": session.get("ready") is True,
                            "verifiedAt": session.get("verifiedAt", ""),
                            "cookieCount": session.get("cookieCount", 0),
                            "identity": session.get("identity"),
                            "keepAlive": session.get("keepAlive", {}),
                        }
                        if session.get("ready") is not True:
                            snapshot["canRun"] = False
                            snapshot["canRunArea"] = False
                            snapshot["message"] = "请先到统一 Cookie 管理验证当前系统登录"
                        content = json.dumps(snapshot, ensure_ascii=False).encode("utf-8")
                    except (UnicodeDecodeError, json.JSONDecodeError, TypeError):
                        pass
                if "text/html" in content_type and status == HTTPStatus.OK:
                    system_id = supervisor.targets[entry].system_id if entry != "api-docs" else ""
                    content = self._inject_runtime(content, system_id)
                self.send_response(status)
                for name, value in response_headers:
                    if name.lower() not in HOP_BY_HOP_HEADERS | {"content-length"}:
                        self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)

        def _runtime(self, path: str) -> None:
            if path == "/__runtime__/client.js" and self.command == "GET":
                self._bytes(RUNTIME_JS.encode("utf-8"), "text/javascript; charset=utf-8")
                return
            if path == "/__runtime__/client.css" and self.command == "GET":
                self._bytes(RUNTIME_CSS.encode("utf-8"), "text/css; charset=utf-8")
                return
            if path == "/__runtime__/sessions" and self.command == "GET":
                self._json(shared_sessions.snapshot())
                return
            if path == "/__runtime__/credentials" and self.command in {"GET", "POST"}:
                body = None
                if self.command == "POST":
                    content_length = int(self.headers.get("Content-Length", "0") or 0)
                    body = self.rfile.read(content_length) if content_length else b"{}"
                status, result = shared_sessions.request(self.command, body)
                self._json(result, HTTPStatus(status))
                return
            if path.startswith("/__runtime__/pools/"):
                self._pool_route(path)
                return
            if path.startswith("/__runtime__/sessions/") and self.command == "DELETE":
                system_id = unquote(path.removeprefix("/__runtime__/sessions/"))
                try:
                    result = shared_sessions.clear(system_id)
                    self._json({"sessions": result.get("sessions", {}), "pools": result.get("pools", {})})
                except RuntimeError as error:
                    self._json({"error": str(error)}, HTTPStatus.CONFLICT)
                except Exception as error:
                    self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
                return
            if path == "/__runtime__/status" and self.command == "GET":
                self._json(self._runtime_status())
                return
            if path == "/__runtime__/heartbeat" and self.command == "POST":
                heartbeat = lease.heartbeat(self.client_address[0])
                self._json({"ok": heartbeat, **self._runtime_status()})
                return
            if path == "/__runtime__/takeover" and self.command == "POST":
                referer_path = urlsplit(self.headers.get("Referer", "")).path
                lease.takeover(self.client_address[0], referer_path or "shared-runtime")
                self._json({"ok": True, **self._runtime_status()})
                return
            if path == "/__runtime__/release" and self.command == "POST":
                with supervisor.lock:
                    busy = supervisor.busy()
                    if not lease.release(self.client_address[0], busy=busy):
                        self._json(
                            {"error": "当前任务运行中或使用权已变更", **self._runtime_status()},
                            HTTPStatus.CONFLICT,
                        )
                        return
                self._json({"ok": True, **self._runtime_status()})
                return
            self._json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)

        def _pool_route(self, path: str) -> None:
            remainder = path.removeprefix("/__runtime__/pools/")
            system_id, separator, action_path = remainder.partition("/")
            system_id = unquote(system_id)
            if not system_id or not separator:
                self._json({"error": "账号池路径无效"}, HTTPStatus.BAD_REQUEST)
                return
            try:
                if action_path == "activate" and self.command == "POST":
                    payload = self._read_json_object()
                    slot_id = str(payload.get("slotId", "") or "")
                    if not slot_id:
                        raise ValueError("缺少 slotId")
                    self._json(shared_sessions.activate_slot(system_id, slot_id))
                    return
                if action_path == "lock" and self.command == "POST":
                    payload = self._read_json_object()
                    locked = payload.get("locked")
                    if not isinstance(locked, bool):
                        raise ValueError("locked 必须是布尔值")
                    self._json(shared_sessions.set_locked(system_id, locked))
                    return
                if action_path.startswith("slots/") and self.command == "DELETE":
                    slot_id = unquote(action_path.removeprefix("slots/"))
                    if not slot_id:
                        raise ValueError("缺少 slotId")
                    self._json(shared_sessions.remove_slot(system_id, slot_id))
                    return
            except RuntimeError as error:
                self._json({"error": str(error)}, HTTPStatus.CONFLICT)
                return
            except Exception as error:
                self._json({"error": str(error)}, HTTPStatus.BAD_REQUEST)
                return
            self._json({"error": "接口不存在"}, HTTPStatus.NOT_FOUND)

        def _read_json_object(self) -> dict[str, object]:
            content_length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(content_length) if content_length else b"{}"
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("请求体必须是 JSON 对象")
            return payload

        def _runtime_status(self) -> dict[str, object]:
            value = lease.snapshot()
            value["youOwn"] = value.get("ownerIp") == self.client_address[0]
            value["busy"] = supervisor.busy()
            return value

        def _static(self, request_path: str) -> None:
            relative = unquote(request_path.lstrip("/"))
            candidate = (static_root / relative).resolve()
            try:
                candidate.relative_to(static_root)
            except ValueError:
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            if candidate.is_dir():
                candidate /= "index.html"
            if not candidate.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            content = candidate.read_bytes()
            if candidate == static_root / "tool" / "index.html":
                content = content.replace(
                    b"</head>",
                    b'<script>window.Csn2ApiRuntime={mode:"lan"};</script>\n</head>',
                )
            self._bytes(content, content_type_for(candidate))

        @staticmethod
        def _inject_runtime(content: bytes, system_id: str = "") -> bytes:
            config = json.dumps({"mode": "lan", "systemId": system_id}, ensure_ascii=True)
            head = (
                f"<script>window.Csn2ApiRuntime={config};</script>\n"
                '<link rel="stylesheet" href="/__runtime__/client.css">\n</head>'
            ).encode("utf-8")
            body = b'<script src="/__runtime__/client.js"></script>\n</body>'
            content = content.replace(b"</head>", head, 1)
            return content.replace(b"</body>", body, 1)

        def _json(self, value: object, status: HTTPStatus = HTTPStatus.OK) -> None:
            self._bytes(
                json.dumps(value, ensure_ascii=False).encode("utf-8"),
                "application/json; charset=utf-8",
                status,
            )

        def _bytes(
            self,
            content: bytes,
            content_type: str,
            status: HTTPStatus = HTTPStatus.OK,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(content)

        def _redirect(self, location: str) -> None:
            self.send_response(HTTPStatus.TEMPORARY_REDIRECT)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    server.shared_sessions = shared_sessions  # type: ignore[attr-defined]
    return server


__all__ = ["create_gateway_server"]
