"""Check the offline console through the same HTTP handlers used by the demo."""

from http.client import HTTPResponse
import json
import os
from pathlib import Path
import re
import select
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from urllib.request import urlopen

from src.wyrit.console.__main__ import ConsoleServer
from src.wyrit.demo import seed_demo

from test_console import MemorySocket


ROOT = Path(__file__).resolve().parents[1]
PORT = 4790


class DemoProcessTests(unittest.TestCase):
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
            with subprocess.Popen(
                [sys.executable, "-S", "scripts/demo.py", "--port", str(port), "--no-open"],
                cwd=ROOT, env={**os.environ, "TMPDIR": temp}, stdout=subprocess.PIPE,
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


class DemoConsoleTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        path, host = seed_demo(root)
        with patch.object(ConsoleServer, "server_bind"), patch.object(ConsoleServer, "server_activate"):
            self.server = self.enterContext(ConsoleServer(path, host, PORT, demo=True))
        self.server.server_port = PORT

    def request(self, path, payload=None, *, status=200):
        method = "GET" if payload is None else "POST"
        headers = [f"{method} {path} HTTP/1.1", f"Host: 127.0.0.1:{PORT}"]
        body = b""
        if payload is not None:
            body = json.dumps(payload).encode()
            headers.extend(("Content-Type: application/json", f"Content-Length: {len(body)}",
                            f"Origin: http://127.0.0.1:{PORT}", f"X-Wyrit-Token: {self.server.change_token}"))
        wire = "\r\n".join([*headers, "", ""]).encode() + body
        connection = MemorySocket(wire)
        self.server.finish_request(connection, ("127.0.0.1", 60000))
        with HTTPResponse(MemorySocket(connection.output.getvalue())) as response:
            response.begin()
            data = response.read().decode()
            self.assertEqual(response.status, status, data)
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
        monitor = self.runs()
        rows = [row["record"] for row in monitor["feed"]]
        actions = [action for row in rows for action in row["actions"]]
        self.assertTrue(any(a["capability"] == "crm.add-note" and a["outcome"] == "SUCCEEDED" for a in actions))
        note = next(row for row in monitor["feed"] if row["record"]["actions"][0]["capability"] == "crm.add-note")
        query = urlencode({"ref": note["ref"], "epoch": monitor["epoch"]})
        captured = self.request("/api/captures?" + query)
        self.assertEqual(captured["payloads"][0]["result"], {"note": "Follow up with Juniper Studio"})
        self.assertTrue(any(a.get("reason") == "WRITE_POLICY" and a["outcome"] == "DENIED" for a in actions))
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
        self.assertEqual(result["draft"]["dropped_steps"], [2])
        credentials = self.request("/api/credentials")
        self.assertEqual(credentials["stores"][0]["type"], "file")
        self.assertEqual(credentials["credentials"][0]["name"], "harbor-reference")
        self.assertIsNotNone(credentials["credentials"][0]["fingerprint"])

    def test_demo_refuses_live_settings_changes(self):
        self.request("/api/config", {"action": "reload"}, status=400)
        self.request("/api/credentials", {"action": "test"}, status=403)
        self.request("/api/mcpxy", {"action": "live_check"}, status=403)

    def test_recorder_scenarios(self):
        paths = sorted((ROOT / "docs" / "demo").glob("*.json"))
        self.assertEqual({path.name for path in paths}, {"scenario.json", "worklet-review.json", "recording.json"})
        for path in paths:
            with self.subTest(scenario=path.name):
                self.check_scenario(json.loads(path.read_text()))

    def check_scenario(self, scenario):
        page = html = ""
        data = {}
        operator = None
        for step in scenario["steps"]:
            with self.subTest(step=step["name"]):
                self.assertEqual(len(step.keys() & {"open", "click", "type"}), 1)
                if "open" in step:
                    url = urlsplit(step["open"])
                    page = url.path
                    html = self.request(page + ("?" + url.query if url.query else ""))
                    if page == "/runs":
                        data = self.runs(url.query)
                        if url.query:
                            self.assertEqual(len(data["feed"]), 1)
                    elif page == "/worklets":
                        self.assertEqual(url.fragment, "worklet-harbor-ticket-triage")
                        data = self.worklet()
                        self.assertTrue(any(row["dropped"] for row in data["recording_steps"]))
                    elif page == "/credentials":
                        data = self.request("/api/credentials")
                    else:
                        self.assertEqual(page, "/")
                        data = self.request("/api/overview")
                elif "type" in step:
                    self.assertEqual(step["type"]["target"], "css:#worklet-harbor-ticket-triage input")
                    operator = step["type"]["text"]
                else:
                    label = step["click"]
                    if label == "Approve":
                        self.assertIn('button("Approve"', html)
                        self.request("/api/config", {"action": "approve_worklet", "name": data["name"],
                                                     "revision": data["revision"], "operator": operator})
                        data = self.worklet()
                        self.assertEqual(data["state"], "runnable")
                    elif label == "Open recording":
                        recording, = data["finished_recordings"]
                        data = self.request("/api/config", {"action": "read_recording", "recording": recording["id"]})
                    elif label == "fetch-archive":
                        self.assertIn(label, data["feed"][0]["record"]["actions"][0]["capability"])
                    else:
                        self.assertEqual(label, "Recording and draft details")
                        self.assertIn(label, html)
                visible = html + json.dumps(data)
                if page == "/worklets" and data.get("state") == "runnable":
                    self.assertIn('"Last review action " + action + " by " + operator', html)
                    review = data["reviews"][-1]
                    visible += f'Last review action {review["action"]} by {review["operator"]}'
                self.assertIn(step["expect"], visible)
