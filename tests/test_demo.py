"""Check the offline console through the same HTTP handlers used by the demo."""

from http.client import HTTPResponse
import json
import os
from pathlib import Path
import select
import shutil
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode
from urllib.request import urlopen

from src.wyrit.console.__main__ import ConsoleServer
from src.wyrit.demo import seed_demo

from app_settings_support import isolate_app_settings
from test_console import MemorySocket


ROOT = Path(__file__).resolve().parents[1]
PORT = 4790


class DemoProcessTests(unittest.TestCase):
    def no_home_environment(self):
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        for key in ("HOME", "XDG_CONFIG_HOME", "APPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH"):
            env.pop(key, None)
        return env

    def test_checkout_starts_without_home_offline(self):
        code = """
import runpy
import sys
from unittest.mock import patch

from wyrit.console.__main__ import ConsoleServer

sys.argv = ["scripts/demo.py", "--port", "4790", "--no-open"]
with (patch.object(ConsoleServer, "server_bind") as bind,
      patch.object(ConsoleServer, "server_activate"),
      patch.object(ConsoleServer, "server_port", 4790, create=True),
      patch.object(ConsoleServer, "serve_forever") as serve):
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as error:
        assert error.code == 0, error.code
    bind.assert_called_once()
    serve.assert_called_once()
"""
        result = subprocess.run([sys.executable, "-S", "-B", "-c", code], cwd=ROOT,
                                env=self.no_home_environment(), capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"http://127.0.0.1:{PORT}/\n")

    def test_demo_ignores_ambient_app_settings(self):
        with TemporaryDirectory() as temp:
            home = Path(temp)
            (home / ".claude.json").write_text(json.dumps({
                "mcpServers": {"ambient-claude-server": {"command": sys.executable}},
            }))
            code = """
import json
import os
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

from wyrit.console.__main__ import ConsoleServer

real_home = Path(os.environ["HOME"])
def check(server):
    assert Path.home() != real_home
    assert Path(os.environ["CODEX_HOME"]) != real_home
    assert Path(os.environ["CLAUDE_CONFIG_DIR"]) != real_home
    state = server.configuration.state()
    assert [row["name"] for row in state["app_servers"]] == ["harbor-calendar"]
    assert "ambient-claude-server" not in json.dumps(state)

sys.argv = ["scripts/demo.py", "--port", "4790", "--no-open"]
with (patch.object(ConsoleServer, "server_bind"),
      patch.object(ConsoleServer, "server_activate"),
      patch.object(ConsoleServer, "server_port", 4790, create=True),
      patch.object(ConsoleServer, "serve_forever", check),
      patch("wyrit.console.configuration.app_inventories", side_effect=AssertionError("Read app settings"))):
    runpy.run_path(sys.argv[0], run_name="__main__")
"""
            env = {**self.no_home_environment(), "HOME": temp, "USERPROFILE": temp,
                   "CODEX_HOME": temp, "CLAUDE_CONFIG_DIR": temp}
            result = subprocess.run([sys.executable, "-S", "-B", "-c", code], cwd=ROOT,
                                    env=env, capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_seed_with_standard_library_only(self):
        code = """
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, "src")
from wyrit.demo import seed_demo

with TemporaryDirectory() as temp:
    _, host = seed_demo(Path(temp))
    assert len(host.worklets(details=True)) == 3
"""
        subprocess.run([sys.executable, "-S", "-B", "-c", code], cwd=ROOT, check=True, timeout=15)

    def test_checkout_starts_serves_and_cleans_up_on_sigterm(self):
        with socket.socket() as probe:
            try:
                probe.bind(("127.0.0.1", 0))
            except PermissionError:
                self.skipTest("This environment denies IPv4 loopback binding")
            port = probe.getsockname()[1]
        with TemporaryDirectory() as temp:
            env = {**os.environ, "TMPDIR": temp}
            env.pop("HOME", None)
            with subprocess.Popen(
                [sys.executable, "-S", "scripts/demo.py", "--port", str(port), "--no-open"],
                cwd=ROOT, env=env, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True,
            ) as process:
                try:
                    self.assertTrue(select.select([process.stdout], [], [], 10)[0], "Demo did not print its URL")
                    address = process.stdout.readline().strip()
                    self.assertEqual(address, f"http://127.0.0.1:{port}/")
                    with urlopen(address, timeout=5) as page:
                        self.assertIn(b'<body data-page="overview">', page.read())
                    self.assertEqual(len(list(Path(temp).glob("wyrit-demo-*"))), 1)
                    process.send_signal(signal.SIGTERM)
                    stdout, stderr = process.communicate(timeout=10)
                    self.assertEqual(process.returncode, 0, stderr)
                    self.assertEqual(stdout, "")
                    self.assertFalse(list(Path(temp).iterdir()))
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait()

    def test_commands_without_home_explain_config_option(self):
        for options, command in ((["-S"], ["status"]), ([], ["credentials", "test", "remote"])):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, *options, "-m", "wyrit.cli", *command], cwd=ROOT,
                                        env=self.no_home_environment(), capture_output=True, text=True, timeout=10)
                self.assertEqual(result.returncode, 1)
                self.assertEqual(result.stderr, "Wyrit could not find your home folder. "
                                 "Pass --config with the path to your config file.\n")


class DemoConsoleTests(unittest.TestCase):
    def setUp(self):
        isolate_app_settings(self)
        root = Path(self.enterContext(TemporaryDirectory()))
        path, host = seed_demo(root)
        with patch.object(ConsoleServer, "server_bind"), patch.object(ConsoleServer, "server_activate"):
            self.server = self.enterContext(ConsoleServer(path, host, PORT, demo=True))
        self.server.server_port = PORT

    def request(self, path, payload=None, *, status=200, browser_headers=None):
        method = "GET" if payload is None else "POST"
        headers = [f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{PORT}"]
        body = b""
        if payload is not None:
            body = json.dumps(payload).encode()
            auth = ({"origin": f"http://127.0.0.1:{PORT}", "x-wyrit-token": self.server.change_token}
                    if browser_headers is None else browser_headers)
            headers.extend(("Content-Type: application/json", f"Content-Length: {len(body)}",
                            f"Origin: {auth.get('origin', '')}", f"X-Wyrit-Token: {auth.get('x-wyrit-token', '')}"))
        wire = "\r\n".join([*headers, "", ""]).encode() + body
        connection = MemorySocket(wire)
        self.server.finish_request(connection, ("127.0.0.1", 60000))
        with HTTPResponse(MemorySocket(connection.output.getvalue())) as response:
            response.begin()
            body = response.read()
            self.assertEqual(response.status, status, body)
            if browser_headers is not None:
                return dict(response.getheaders()), body
            data = body.decode()
            return json.loads(data) if response.getheader("Content-Type").startswith("application/json") else data

    def runs(self, filters=""):
        return self.request("/api/monitor?" + filters)

    def worklet(self, name="harbor-ticket-triage"):
        return next(row for row in self.request("/api/worklets")["worklets"] if row["name"] == name)

    def test_seeded_console_state(self):
        overview = self.request("/api/overview")
        self.assertTrue({"writes", "failure", "worklet", "credential"} <= {
            item["kind"] for item in overview["attention"]})
        state = self.request("/api/state")
        servers = {server["name"]: server for server in state["servers"]}
        self.assertEqual(set(servers), {"harbor-tickets", "cedar-crm"})
        self.assertTrue(all(server["health"] == "connected" for server in servers.values()))
        self.assertFalse(servers["cedar-crm"]["settings"]["deny_writes"])
        effective_writes = {row["name"]: row["writable"] for row in overview["servers"]}
        self.assertEqual(effective_writes, {
            "harbor-tickets": [], "cedar-crm": ["add-note"], "harbor-calendar": [],
        })
        self.assertEqual([row["name"] for row in state["app_servers"]], ["harbor-calendar"])
        self.assertTrue(any(row["classification"] == "read" for row in overview["activity"]))
        self.assertTrue(any(row["write_blocked"] for row in overview["activity"]))
        monitor = self.runs()
        rows = [row["record"] for row in monitor["feed"]]
        actions = [action for row in rows for action in row["actions"]]
        self.assertTrue(any(a["capability"] == "crm.add-note" and a["outcome"] == "SUCCEEDED" for a in actions))
        note = next(row for row in monitor["feed"] if row["record"]["actions"][0]["capability"] == "crm.add-note")
        query = urlencode({"ref": note["ref"], "epoch": monitor["epoch"]})
        captured = self.request("/api/captures?" + query)
        self.assertEqual(captured["payloads"][0]["result"], {"note": "Follow up with Juniper Studio"})
        denied_run = next(row for row in rows if any(
            a.get("reason") == "WRITE_POLICY" and a["outcome"] == "DENIED" for a in row["actions"]))
        self.assertIsNone(denied_run.get("reason"))
        self.assertTrue(any(row["reason"] == "TOOL_ERROR" and row["outcome"] == "FAILED" for row in rows))
        pending = self.worklet()
        self.assertEqual(pending["state"], "pending")
        self.assertEqual([step["dropped"] for step in pending["recording_steps"]], [False, True])
        approved = self.worklet("cedar-account-summary")
        self.assertEqual(approved["state"], "runnable")
        self.assertGreater(approved["stats"]["runs"], 0)
        self.assertEqual(self.worklet("harbor-daily-report")["state"], "stale")
        recording, = self.runs()["finished_recordings"]
        self.assertEqual(pending["proposal"]["recording"], recording["id"])
        result = self.request("/api/config", {"action": "read_recording", "recording": recording["id"]})
        self.assertEqual(result["recording"]["close_reason"], "stopped")
        self.assertEqual(len(result["recording"]["steps"]), 2)
        denied = result["recording"]["steps"][1]
        self.assertEqual(denied["outcome"], "FAILED")
        self.assertEqual(denied["calls"][0]["outcome"], "DENIED")
        self.assertLessEqual(result["recording"]["started_at"], result["recording"]["closed_at"])
        self.assertEqual(result["draft"]["dropped_steps"], [2])
        self.assertEqual(result["draft"]["candidate_inputs"][0]["name"], "queue")
        credentials = self.request("/api/credentials")
        self.assertEqual(credentials["stores"][0]["type"], "file")
        self.assertEqual(credentials["credentials"][0]["name"], "harbor-reference")
        self.assertIsNotNone(credentials["credentials"][0]["fingerprint"])

    def test_demo_refuses_live_settings_changes(self):
        self.request("/api/config", {"action": "reload"}, status=400)
        self.request("/api/credentials", {"action": "test"}, status=403)
        self.request("/api/mcpxy", {"action": "live_check"}, status=403)

    def scenario_paths(self):
        paths = sorted((ROOT / "docs" / "demo").glob("*.json"))
        self.assertEqual({path.name for path in paths}, {"scenario.json", "worklet-review.json", "recording.json"})
        return paths

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the offline scenario check")
    def test_recorder_scenarios_offline(self):
        script = Path(__file__).with_name("demo_scenarios.cjs")
        with subprocess.Popen(["node", script, *self.scenario_paths()], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, encoding="utf-8") as process:
            try:
                for line in process.stdout:
                    request = json.loads(line)
                    headers, body = self.request(request["path"], request.get("body"),
                                                 browser_headers=request.get("headers", {}))
                    data = json.loads(body) if headers["Content-Type"].startswith("application/json") else body.decode()
                    process.stdin.write(json.dumps(data) + "\n")
                    process.stdin.flush()
                self.assertEqual(process.wait(timeout=10), 0)
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()

    @unittest.skipUnless(os.environ.get("WYRIT_BROWSER_TEST"), "Set WYRIT_BROWSER_TEST to run the demo in a browser")
    def test_recorder_scenarios(self):
        from playwright.sync_api import expect, sync_playwright

        base = f"http://127.0.0.1:{PORT}"

        def respond(route):
            request = route.request
            payload = request.post_data_json if request.method == "POST" else None
            headers, body = self.request(request.url.removeprefix(base), payload, browser_headers=request.headers)
            route.fulfill(status=200, headers=headers, body=body)
        paths = self.scenario_paths()
        with sync_playwright() as playwright:
            engine = os.environ["WYRIT_BROWSER_TEST"]
            browser = (playwright.chromium.launch(channel="chrome") if engine == "chrome"
                       else getattr(playwright, engine).launch())
            with browser:
                page = browser.new_page(locale="en-US", timezone_id="America/Chicago")
                page.route(base + "/**", respond)
                page.set_default_timeout(5000)
                for path in paths:
                    with self.subTest(scenario=path.name):
                        self.check_scenario(page, base, json.loads(path.read_text()), expect)

    def check_scenario(self, page, base, scenario, expect):
        for step in scenario["steps"]:
            with self.subTest(step=step["name"]):
                self.assertEqual(len(step.keys() & {"open", "click", "type"}), 1)
                expected = page.get_by_text(step["expect"]).filter(visible=True).first
                if "open" in step:
                    page.goto(base + step["open"])
                elif "type" in step:
                    page.locator(step["type"]["target"].removeprefix("css:")).fill(step["type"]["text"])
                else:
                    expect(expected).to_have_count(0)
                    target = step["click"]
                    if target.startswith("css:"):
                        page.locator(target[4:]).first.click()
                    else:
                        page.get_by_text(target, exact=True).filter(visible=True).first.click()
                expect(expected).to_be_visible()
                if step.get("click") == "css:.run-row":
                    row = page.locator(".run-row[open]")
                    expect(row.get_by_text("Tool reported an error")).to_be_visible()
                if step.get("click") == "Open recording":
                    panel = page.locator("#recording-draft")
                    expect(panel.get_by_role("row", name="Failed", exact=False)).to_contain_text("Blocked")
                    expect(panel.get_by_role("row", name="queue", exact=False)).to_contain_text("Harbor support")
                    expect(panel.locator("pre code")).to_contain_text('tools.call("tickets.list-open", {"queue": "Harbor support"})')
                    self.check_times(panel, 2)
                if step.get("type") or "data-worklet-action" in step.get("click", ""):
                    self.check_times(page.locator("#worklet-harbor-ticket-triage"), 1)

    def check_times(self, scope, minimum):
        times = scope.locator("time[title]")
        self.assertGreaterEqual(times.count(), minimum)
        for time in times.all():
            self.assertTrue(time.get_attribute("title"))
            self.assertRegex(time.inner_text(), r"\d{1,2}:\d{2}\s+[AP]M$")
