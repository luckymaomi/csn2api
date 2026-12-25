from __future__ import annotations

import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.request
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SHARED_ROOT = ROOT / "public" / "tool" / "app" / "_shared"
if str(SHARED_ROOT) not in sys.path:
    sys.path.insert(0, str(SHARED_ROOT))

from csn2api_runtime.lease import AccessLease  # noqa: E402
from csn2api_runtime.application import close_application_server, create_shared_api_executor  # noqa: E402
from csn2api_runtime.gateway import create_gateway_server  # noqa: E402
from csn2api_runtime.lan_assets import RUNTIME_CSS, RUNTIME_JS  # noqa: E402
from csn2api_runtime.shared_sessions import KeepAliveView, SharedSessions  # noqa: E402
from csn2api_runtime.supervisor import RuntimeSupervisor, RuntimeTarget  # noqa: E402
from start_all import close_runtime, create_runtime, load_targets  # noqa: E402


MODULE_SPECIFIER_PATTERN = re.compile(
    r'''(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)["'](\.[^"']+)["']'''
)


class PageAssetParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.assets: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "script" and values.get("src"):
            self.assets.append((str(values["src"]), values.get("type") == "module"))
        elif tag == "link" and values.get("href"):
            self.assets.append((str(values["href"]), False))
        elif tag in {"img", "source"} and values.get("src"):
            self.assets.append((str(values["src"]), False))


class MutableClock:
    def __init__(self) -> None:
        self.value = 100.0

    def __call__(self) -> float:
        return self.value


class AccessLeaseTests(unittest.TestCase):
    def test_other_client_can_observe_shared_runtime_and_take_over(self) -> None:
        clock = MutableClock()
        lease = AccessLease(idle_timeout_seconds=30, clock=clock)

        lease.observe("10.0.0.11", "flight-stats", busy=False)
        lease.observe("10.0.0.12", "lock-entry", busy=False)
        self.assertEqual(lease.snapshot()["ownerIp"], "10.0.0.11")
        self.assertFalse(lease.heartbeat("10.0.0.12"))

        lease.takeover("10.0.0.12", "lock-entry")
        self.assertEqual(lease.snapshot()["ownerIp"], "10.0.0.12")
        self.assertTrue(lease.release("10.0.0.12", busy=False))
        self.assertFalse(lease.snapshot()["occupied"])

    def test_idle_expiry_changes_only_the_advisory_owner(self) -> None:
        clock = MutableClock()
        lease = AccessLease(idle_timeout_seconds=30, clock=clock)
        lease.observe("10.0.0.11", "flight-stats", busy=False)
        clock.value += 31

        lease.observe("10.0.0.12", "lock-entry", busy=True)
        self.assertEqual(lease.snapshot()["ownerIp"], "10.0.0.11")

        lease.observe("10.0.0.12", "lock-entry", busy=False)
        self.assertEqual(lease.snapshot()["ownerIp"], "10.0.0.12")


class RuntimeManifestTests(unittest.TestCase):
    def test_build_manifest_discovers_every_workbench(self) -> None:
        manifest_path = ROOT / "dist" / "runtime-tools.json"
        self.assertTrue(manifest_path.is_file())
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entries = {str(item["entry"]) for item in manifest["tools"]}
        expected = {
            path.name
            for path in (ROOT / "public" / "tool" / "app").glob("http-*-helper")
            if (path / "web" / "index.html").is_file()
        }
        self.assertEqual(entries, expected)
        for item in manifest["tools"]:
            tool_root = ROOT / "public" / "tool" / "app" / str(item["entry"])
            self.assertTrue((tool_root / "start.py").is_file())
            self.assertTrue((tool_root / str(item["package"]) / "server.py").is_file())
            self.assertTrue(str(item["systemId"]))


class FakeApplicationServer:
    server_address = ("127.0.0.1", 12345)

    def serve_forever(self) -> None:
        return


class RuntimeSupervisorTests(unittest.TestCase):
    def test_close_waits_for_a_workbench_worker_to_finish(self) -> None:
        stop_requested = threading.Event()
        finished = threading.Event()
        release = threading.Event()

        class DelayedManager:
            def __init__(self) -> None:
                self._thread = threading.Thread(
                    target=self._work,
                    name="delayed-workbench-worker",
                    daemon=True,
                )
                self._thread.start()

            def _work(self) -> None:
                stop_requested.wait()
                release.wait()
                finished.set()

            def shutdown(self) -> None:
                stop_requested.set()

        class Server:
            run_manager = DelayedManager()

            def shutdown(self) -> None:
                return

            def server_close(self) -> None:
                return

        timer = threading.Timer(0.05, release.set)
        timer.start()
        try:
            close_application_server(Server(), shutdown=True)
        finally:
            timer.cancel()
            release.set()
        self.assertTrue(finished.is_set())

    def test_start_failure_rolls_back_every_started_target(self) -> None:
        first_server = FakeApplicationServer()
        supervisor = RuntimeSupervisor([
            RuntimeTarget("first", "First", ROOT),
            RuntimeTarget("second", "Second", ROOT),
        ])
        with (
            patch(
                "csn2api_runtime.supervisor.create_application_server",
                side_effect=[first_server, RuntimeError("failed")],
            ),
            patch("csn2api_runtime.supervisor.close_application_server") as close_server,
        ):
            with self.assertRaisesRegex(RuntimeError, "failed"):
                supervisor.start_all()

        close_server.assert_called_once_with(first_server, shutdown=True)
        self.assertTrue(all(target.server is None for target in supervisor.targets.values()))

    def test_restart_replaces_servers_and_stop_clears_targets(self) -> None:
        first_server = FakeApplicationServer()
        second_server = FakeApplicationServer()
        supervisor = RuntimeSupervisor([RuntimeTarget("one", "One", ROOT)])
        with (
            patch(
                "csn2api_runtime.supervisor.create_application_server",
                side_effect=[first_server, second_server],
            ),
            patch("csn2api_runtime.supervisor.close_application_server") as close_server,
        ):
            supervisor.start_all()
            supervisor.restart_all()
            self.assertIs(supervisor.targets["one"].server, second_server)
            supervisor.stop_all()

        self.assertEqual(
            [call.args for call in close_server.call_args_list],
            [(first_server,), (second_server,)],
        )
        self.assertTrue(all(call.kwargs == {"shutdown": True} for call in close_server.call_args_list))
        self.assertIsNone(supervisor.targets["one"].server)


class SharedSessionsTests(unittest.TestCase):
    def test_shared_runtime_binds_one_adapter_to_workbench_without_keepalive_thread(self) -> None:
        class Protocol:
            pass

        class KeepAlive:
            def __init__(self) -> None:
                self.starts = 0
                self.stops = 0

            def start(self, *_args: object) -> None:
                self.starts += 1

            def stop(self) -> None:
                self.stops += 1

            def status(self, ready: bool) -> dict[str, object]:
                return {"running": ready, "state": "healthy" if ready else "stopped"}

        class Client:
            def __init__(self) -> None:
                self.protocol = None
                self.keepalive = KeepAlive()
                self.copyable_credentials = ""

            def clear_credentials(self) -> None:
                self.protocol = None

        class Adapter:
            def __init__(self) -> None:
                self.protocol = None
                self.cookies = {"SESSION": "synthetic"}
                self.keepalive = KeepAlive()
                self.ready = False

            def protocol_for_workbench(self, entry: str) -> Protocol:
                if entry not in {"http-synthetic-helper", "http-synthetic-secondary"}:
                    raise ValueError(entry)
                return self.protocol

            def session_status(self) -> dict[str, object]:
                return {
                    "ready": self.ready,
                    "cookieCount": 1 if self.ready else 0,
                    "identity": {"name": "Synthetic"} if self.ready else None,
                    "keepAlive": self.keepalive.status(self.ready),
                }

        class Executor:
            def __init__(self, adapter: Adapter) -> None:
                self.adapters = {"synthetic": adapter}
                self.catalog = type("Catalog", (), {"systems": [{"id": "synthetic"}]})()
                self.adapter = adapter
                self.calls = 0

            def load_credentials(self, _credentials: str, _system_id: str) -> None:
                self.calls += 1
                self.adapter.protocol = Protocol()
                self.adapter.ready = True
                self.adapter.keepalive.start()

            def clear_credentials(self, _system_id: str) -> None:
                self.adapter.keepalive.stop()
                self.adapter.protocol = None
                self.adapter.ready = False

            def session_status(self, _system_id: str) -> dict[str, object]:
                return self.adapter.session_status()

            def all_session_statuses(self) -> dict[str, dict[str, object]]:
                return {"synthetic": self.adapter.session_status()}

            def export_credential_bundle(self) -> dict[str, object]:
                return {"format": "csn2api-cookie-bundle", "schemaVersion": 1, "systems": []}

        client = Client()
        adapter = Adapter()
        executor = Executor(adapter)
        manager = type("Manager", (), {
            "_lock": threading.RLock(),
            "_state": {"session": {"verified": False}, "message": "waiting"},
        })()
        manager.client = client
        target = RuntimeTarget(
            "http-synthetic-helper", "Synthetic", ROOT, "synthetic",
            server=type("Server", (), {"run_manager": manager})(),
        )
        second_client = Client()
        second_manager = type("Manager", (), {
            "_lock": threading.RLock(),
            "_state": {"session": {"verified": False}, "message": "waiting"},
        })()
        second_manager.client = second_client
        second_target = RuntimeTarget(
            "http-synthetic-secondary", "Synthetic secondary", ROOT, "synthetic",
            server=type("Server", (), {"run_manager": second_manager})(),
        )
        shared = SharedSessions(RuntimeSupervisor([target, second_target], executor))
        bundle = {
            "format": "csn2api-cookie-bundle",
            "schemaVersion": 1,
            "systems": [{"systemId": "synthetic", "credentials": "synthetic-session"}],
        }
        status, result = shared.request("POST", json.dumps(bundle).encode("utf-8"))

        self.assertEqual(status, 200)
        self.assertEqual(executor.calls, 1)
        self.assertIs(executor.adapter, adapter)
        self.assertIs(client.protocol, adapter.protocol)
        self.assertIs(second_client.protocol, adapter.protocol)
        self.assertTrue(manager._state["session"]["verified"])
        self.assertTrue(second_manager._state["session"]["verified"])
        self.assertEqual(client.copyable_credentials, "")
        self.assertEqual(adapter.keepalive.starts, 1)
        self.assertEqual(result["sessions"]["synthetic"]["ready"], True)
        self.assertIsInstance(client.keepalive, KeepAliveView)
        self.assertEqual(client.keepalive.status(True)["running"], True)
        client.keepalive.start(lambda: None)
        second_client.keepalive.start(lambda: None)
        self.assertEqual(adapter.keepalive.starts, 1)
        adapter.keepalive.stops = 0
        shared.clear("synthetic", force=True)
        self.assertIsNone(client.protocol)
        self.assertIsNone(second_client.protocol)
        self.assertFalse(manager._state["session"]["verified"])
        self.assertFalse(second_manager._state["session"]["verified"])
        self.assertEqual(adapter.keepalive.stops, 1)

    def test_session_changes_are_rejected_while_a_workbench_is_busy(self) -> None:
        class KeepAlive:
            def start(self, *_args: object) -> None:
                return

            def stop(self) -> None:
                return

            def status(self, _ready: bool) -> dict[str, object]:
                return {"running": False, "state": "stopped"}

        class Adapter:
            keepalive = KeepAlive()
            cookies = {"SESSION": "synthetic"}
            protocol = object()

            def protocol_for_workbench(self, _entry: str) -> object:
                return self.protocol

        class Executor:
            adapters = {"synthetic": Adapter()}
            catalog = type("Catalog", (), {"systems": []})()

            def clear_credentials(self, _system_id: str) -> None:
                return

            def all_session_statuses(self) -> dict[str, dict[str, object]]:
                return {"synthetic": {"ready": False}}

        manager = type("Manager", (), {
            "_lock": threading.RLock(),
            "_state": {"session": {"verified": False}},
            "snapshot": lambda self: {"phase": "running"},
        })()
        manager.client = type("Client", (), {"protocol": None})()
        target = RuntimeTarget(
            "http-synthetic-helper", "Synthetic", ROOT, "synthetic",
            server=type("Server", (), {"run_manager": manager})(),
        )
        shared = SharedSessions(RuntimeSupervisor([target], Executor()))

        with self.assertRaisesRegex(RuntimeError, "任务运行中"):
            shared.clear("synthetic")

        self.assertIsNone(manager.client.protocol)


class StandaloneArchiveTests(unittest.TestCase):
    def test_every_discovered_archive_starts_and_stops_through_shared_launcher(self) -> None:
        manifest = json.loads((ROOT / "dist" / "runtime-tools.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest["tools"])
        for item in manifest["tools"]:
            entry = str(item["entry"])
            with self.subTest(entry=entry), tempfile.TemporaryDirectory() as directory:
                archive_path = ROOT / "dist" / "exports" / f"{entry}.zip"
                with zipfile.ZipFile(archive_path) as archive:
                    archive.extractall(directory)
                creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
                environment = {**os.environ, "PYTHONUNBUFFERED": "1"}
                process = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "start.py", "--no-open"],
                    cwd=directory,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    env=environment,
                    creationflags=creation_flags,
                )
                try:
                    line = process.stdout.readline() if process.stdout is not None else ""
                    match = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
                    if match is None:
                        try:
                            remainder = process.communicate(timeout=5)[0] or ""
                        except subprocess.TimeoutExpired:
                            process.kill()
                            remainder = process.communicate(timeout=5)[0] or ""
                        self.fail(
                            f"{entry} 未输出独立服务地址，退出码 {process.returncode}：\n"
                            f"{line}{remainder}".rstrip()
                        )
                    port = int(match.group(1))
                    with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as response:
                        self.assertEqual(response.status, 200)
                        self.assertEqual(response.headers.get_content_type(), "text/html")
                        page = response.read().decode("utf-8")
                        self.assertIn('id="credentials"', page)
                        self.assertNotIn("/__runtime__/client.js", page)
                    if os.name == "nt":
                        process.send_signal(signal.CTRL_BREAK_EVENT)
                    else:
                        process.send_signal(signal.SIGINT)
                    self.assertEqual(process.wait(timeout=10), 0)
                    with socket.socket() as probe:
                        probe.settimeout(1)
                        self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                    if process.stdout is not None:
                        process.stdout.close()


class StartAllProcessTests(unittest.TestCase):
    def test_unified_runtime_stops_cleanly_and_releases_its_port(self) -> None:
        creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        environment = {**os.environ, "PYTHONUNBUFFERED": "1"}
        process = subprocess.Popen(
            [
                sys.executable,
                "-X",
                "utf8",
                "start_all.py",
                "--no-build",
                "--no-open",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
            ],
            cwd=ROOT,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            env=environment,
            creationflags=creation_flags,
        )
        try:
            output_lines: list[str] = []
            port = 0
            for _index in range(20):
                line = process.stdout.readline() if process.stdout is not None else ""
                output_lines.append(line)
                match = re.search(r"http://127\.0\.0\.1:(\d+)/", line)
                if match:
                    port = int(match.group(1))
                    break
                if process.poll() is not None:
                    break
            self.assertGreater(port, 0, "".join(output_lines))
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as response:
                self.assertEqual(response.geturl(), f"http://127.0.0.1:{port}/tool/")
                self.assertTrue(response.read())
            if os.name == "nt":
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                process.send_signal(signal.SIGINT)
            self.assertEqual(process.wait(timeout=20), 0)
            with socket.socket() as probe:
                probe.settimeout(1)
                self.assertNotEqual(probe.connect_ex(("127.0.0.1", port)), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            if process.stdout is not None:
                process.stdout.close()


class LanGatewayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dist_root = ROOT / "dist"
        cls.lease = AccessLease(idle_timeout_seconds=180)
        cls.supervisor, cls.gateway = create_runtime(cls.dist_root, lease=cls.lease)
        cls.thread = threading.Thread(target=cls.gateway.serve_forever, daemon=True)
        cls.thread.start()
        cls.base_url = f"http://127.0.0.1:{cls.gateway.server_address[1]}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.gateway.shutdown()
        cls.thread.join(timeout=5)
        close_runtime(cls.supervisor, cls.gateway)

    def test_every_discovered_page_loads_its_complete_local_asset_graph(self) -> None:
        manifest = json.loads((self.dist_root / "runtime-tools.json").read_text(encoding="utf-8"))
        pages = [("首页", "/"), ("API 文档", "/api-docs/"), ("统一会话管理", "/session-manager/")]
        pages.extend(
            (str(item["entry"]), f'/apps/{item["entry"]}/')
            for item in manifest["tools"]
        )
        loaded_modules: set[str] = set()

        for label, page_path in pages:
            with self.subTest(page=label):
                request = urllib.request.Request(
                    f"{self.base_url}{page_path}",
                    headers={"Accept": "text/html"},
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    page = response.read().decode("utf-8")
                    page_url = response.geturl()
                    self.assertEqual(response.headers.get_content_type(), "text/html")
                if page_path == "/":
                    self.assertEqual(page_url, f"{self.base_url}/tool/")

                parser = PageAssetParser()
                parser.feed(page)
                self.assertTrue(parser.assets, f"{label} 没有声明任何页面资源")
                module_urls: list[str] = []
                for asset_path, is_module in parser.assets:
                    asset_url = urljoin(page_url, asset_path)
                    self.assertEqual(urlsplit(asset_url).netloc, urlsplit(self.base_url).netloc)
                    with urllib.request.urlopen(asset_url, timeout=10) as response:
                        content = response.read()
                        self.assertEqual(response.status, 200)
                    self.assertTrue(content, f"{label} 的资源为空：{asset_url}")
                    if is_module:
                        module_urls.append(asset_url)

                while module_urls:
                    module_url = module_urls.pop()
                    if module_url in loaded_modules:
                        continue
                    loaded_modules.add(module_url)
                    with urllib.request.urlopen(module_url, timeout=10) as response:
                        source = response.read().decode("utf-8")
                        self.assertEqual(response.status, 200)
                    self.assertTrue(source, f"{label} 的模块为空：{module_url}")
                    for specifier in MODULE_SPECIFIER_PATTERN.findall(source):
                        dependency_url = urljoin(module_url, specifier)
                        self.assertEqual(
                            urlsplit(dependency_url).netloc,
                            urlsplit(self.base_url).netloc,
                        )
                        module_urls.append(dependency_url)

    def test_serves_every_workbench_and_api_docs_below_one_origin(self) -> None:
        manifest = json.loads((self.dist_root / "runtime-tools.json").read_text(encoding="utf-8"))
        for item in manifest["tools"]:
            entry = str(item["entry"])
            with self.subTest(entry=entry):
                request = urllib.request.Request(
                    f"{self.base_url}/apps/{entry}/",
                    headers={"Accept": "text/html"},
                )
                with urllib.request.urlopen(request, timeout=10) as response:
                    page = response.read().decode("utf-8")
                self.assertIn("/__runtime__/client.js", page)
                with urllib.request.urlopen(f"{self.base_url}/apps/{entry}/api/status", timeout=10) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn("phase", json.loads(response.read().decode("utf-8")))
        with urllib.request.urlopen(f"{self.base_url}/api-docs/api/health", timeout=10) as response:
            self.assertTrue(json.loads(response.read().decode("utf-8"))["available"])

    def test_api_docs_and_shared_session_runtime_use_the_same_executor(self) -> None:
        api_executor = self.supervisor.targets["api-docs"].server.executor
        self.assertIs(api_executor, self.supervisor.shared_executor)
        self.assertIs(self.gateway.shared_sessions.executor, api_executor)

    def test_central_verification_shares_protocols_with_api_and_workbenches(self) -> None:
        executor = self.supervisor.shared_executor
        adapter = executor.adapters["flight-portal"]
        protocols = {
            "flight_stats": object(),
            "flight_detail": object(),
            "lock": object(),
            "personnel": object(),
            "monitor": object(),
            "roster": object(),
            "training": object(),
        }

        class CentralKeepAlive:
            def __init__(self) -> None:
                self.starts = 0
                self.stops = 0
                self.running = False

            def start(self, *_args: object) -> None:
                self.starts += 1
                self.running = True

            def stop(self) -> None:
                self.stops += 1
                self.running = False

            def status(self, ready: bool) -> dict[str, object]:
                return {
                    "running": ready and self.running,
                    "state": "healthy" if ready and self.running else "stopped",
                }

        keepalive = CentralKeepAlive()
        adapter.keepalive = keepalive

        def load_synthetic_session(_credentials: str, _system_id: str) -> None:
            adapter.cookies = {"SESSION": "synthetic"}
            adapter.identity = {"name": "Synthetic user"}
            for name, protocol in protocols.items():
                setattr(adapter, name, protocol)
            keepalive.start()

        bundle = {
            "format": "csn2api-cookie-bundle",
            "schemaVersion": 1,
            "systems": [{"systemId": "flight-portal", "credentials": "synthetic-session"}],
        }
        request = urllib.request.Request(
            f"{self.base_url}/__runtime__/credentials",
            data=json.dumps(bundle).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with patch.object(executor, "load_credentials", side_effect=load_synthetic_session):
                with urllib.request.urlopen(request, timeout=10) as response:
                    result = json.loads(response.read().decode("utf-8"))

            detail_client = self.supervisor.targets[
                "http-flight-detail-helper"
            ].server.run_manager.client
            stats_client = self.supervisor.targets[
                "http-flight-stats-helper"
            ].server.run_manager.client
            api_adapter = self.supervisor.targets["api-docs"].server.executor.adapters[
                "flight-portal"
            ]

            self.assertEqual(result["imported"], ["flight-portal"])
            self.assertIs(api_adapter, adapter)
            self.assertIs(detail_client.protocol, api_adapter.flight_detail)
            self.assertIs(stats_client.protocol, api_adapter.flight_stats)
            self.assertTrue(detail_client.keepalive.status(True)["running"])
            self.assertTrue(stats_client.keepalive.status(True)["running"])
            self.assertEqual(keepalive.starts, 1)
            with urllib.request.urlopen(
                f"{self.base_url}/apps/http-flight-stats-helper/api/status", timeout=10
            ) as response:
                workbench_status = json.loads(response.read().decode("utf-8"))
            self.assertTrue(workbench_status["session"]["verified"])
            self.assertEqual(workbench_status["phase"], "credentials_ready")
            self.assertEqual(workbench_status["message"], "登录状态由统一会话管理维护")
            detail_client.keepalive.start(lambda: None)
            stats_client.keepalive.start(lambda: None)
            self.assertEqual(keepalive.starts, 1)
        finally:
            self.gateway.shared_sessions.clear("flight-portal", force=True)

    def test_api_machine_session_status_reads_the_same_central_session(self) -> None:
        with urllib.request.urlopen(
            f"{self.base_url}/api-docs/api/universal-query/v1/sessions",
            timeout=10,
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertIn("flight-portal", payload["sessions"])
        self.assertIn("keepAlive", payload["sessions"]["flight-portal"])

    def test_other_client_shares_pages_and_can_take_over_without_runtime_restart(self) -> None:
        self.lease.takeover("10.0.0.99", "another-tool")
        html_request = urllib.request.Request(
            f"{self.base_url}/apps/http-flight-stats-helper/",
            headers={"Accept": "text/html"},
        )
        with urllib.request.urlopen(html_request, timeout=10) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("/__runtime__/client.js", response.read().decode("utf-8"))
        with urllib.request.urlopen(
            f"{self.base_url}/apps/http-flight-stats-helper/api/status",
            timeout=10,
        ) as response:
            self.assertEqual(response.status, 200)

        with urllib.request.urlopen(f"{self.base_url}/__runtime__/status", timeout=10) as response:
            status = json.loads(response.read().decode("utf-8"))
        self.assertEqual(status["ownerIp"], "10.0.0.99")
        self.assertFalse(status["youOwn"])

        with patch.object(self.supervisor, "restart_all") as restart_all:
            takeover = urllib.request.Request(
                f"{self.base_url}/__runtime__/takeover",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(takeover, timeout=10) as response:
                result = json.loads(response.read().decode("utf-8"))
            self.assertEqual(result["ownerIp"], "127.0.0.1")

            release = urllib.request.Request(
                f"{self.base_url}/__runtime__/release",
                data=b"",
                method="POST",
            )
            with urllib.request.urlopen(release, timeout=10) as response:
                self.assertTrue(json.loads(response.read().decode("utf-8"))["ok"])
            restart_all.assert_not_called()


if __name__ == "__main__":
    unittest.main()
