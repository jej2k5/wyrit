"""Exercise recording through MCP and the private capture store."""

from contextlib import contextmanager
from importlib.resources import files
import json
from pathlib import Path
import shutil
import sqlite3
import stat
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from anyio.from_thread import start_blocking_portal
from mcp.shared.memory import create_connected_server_and_client_session

from src.wyrit.capabilities import Capability, CapabilityRegistry
from src.wyrit.capture import DEFAULT_SOURCE_SECONDS, RunCapture
from src.wyrit.cli_clients import Client
from src.wyrit.host_config import ConfigError
from src.wyrit.invocation import CallError, InvocationProtocol
from src.wyrit.mcp_server import create_server
from src.wyrit.recordings import LIMIT, Recordings, draft, review_recording
from src.wyrit.runtime import RunResult


class BusyRecordings(Recordings):
    busy_writes = 0

    @contextmanager
    def _database(self, create=False):
        if create and self.busy_writes:
            self.busy_writes -= 1
            raise sqlite3.OperationalError("database is locked")
        with super()._database(create=create) as db:
            yield db


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.ledger = self.directory / "runs.jsonl"

    @unittest.skipUnless(shutil.which("node"), "Node.js is required to parse a worklet draft")
    def test_draft_argument_literals_round_trip(self):
        arguments = {
            "query": 'A "quote"\nand café 雪',
            "__proto__": {"nested": [True, None, {"__proto__": "own property"}]},
        }
        generated = draft({"steps": [{"outcome": "SUCCESS", "calls": [{
            "capability": "demo.lookup", "class": "read", "outcome": "SUCCEEDED",
            "arguments": arguments, "arguments_available": True,
        }]}]})["source"]
        self.assertNotIn("JSON.parse", generated)
        result = subprocess.run(
            ["node", "--input-type=module", "-"],
            input="const tools = {call: (_, args) => console.log(JSON.stringify(args))};\n" + generated,
            text=True, capture_output=True, check=True, timeout=10,
        )
        self.assertEqual(json.loads(result.stdout), arguments)

    def test_session_records_success_failure_and_retry(self):
        capability = Capability("demo.lookup", "Look up a value", {}, {}, classification="read")
        seen = []
        secret = "ghp_" + "x" * 36
        cases = [(1, "SUCCESS"), (2, "FAILED"), (1, "SUCCESS"), (secret, "SUCCESS")]

        def fake_guest(source, *, run_id, authorization, dispatch, _capture, **unused):
            value, status = cases[len(seen)]
            seen.append(run_id)
            protocol = InvocationProtocol(run_id, authorization, dispatch=dispatch, audit=[],
                                          capture_call=_capture.called)
            protocol.respond({"run_id": run_id, "call_id": 1, "capability": "demo.lookup",
                              "args": {"value": value}})
            _capture.finish(protocol.audit, status)
            return RunResult(status)

        def dispatch(_capability, args, *, deadline):
            if args["value"] == 2:
                raise CallError("TOOL_ERROR")
            return args

        server = create_server(CapabilityRegistry([capability]), dispatch,
                               allowed_capability_ids=[capability.id], ledger_path=self.ledger)
        portal = self.enterContext(start_blocking_portal())
        client = self.enterContext(portal.wrap_async_context_manager(
            create_connected_server_and_client_session(server._mcp_server)))

        def call(tool, **arguments):
            return portal.call(client.call_tool, tool, arguments)

        def result(tool, **arguments):
            response = call(tool, **arguments)
            self.assertFalse(response.isError, response.content)
            return json.loads(response.content[0].text)

        self.assertIn("no open recording", call("stop_recording").content[0].text)
        started = result("start_recording", name="Lookup", goal="Find two items")
        again = call("start_recording", name="Other", goal="Try again")
        self.assertTrue(again.isError)
        self.assertIn("already open", again.content[0].text)
        with patch("src.wyrit.embed.run_javascript", side_effect=fake_guest):
            for number in range(4):
                source = "return " + json.dumps(secret if number == 3 else number) + ";"
                result("execute", source=source)

        stopped = result("stop_recording")
        capture, generated = stopped["recording"], stopped["draft"]
        self.assertEqual(capture["id"], started["id"])
        self.assertEqual([step["run_id"] for step in capture["steps"]], seen)
        self.assertEqual(capture["steps"][1]["calls"][0]["code"], "TOOL_ERROR")
        self.assertTrue(capture["steps"][3]["calls"][0]["redacted"])
        self.assertTrue(capture["steps"][3]["redacted"])
        self.assertEqual(generated["dropped_steps"], [2, 4])
        self.assertEqual(generated["source"].count('tools.call("demo.lookup"'), 2)
        self.assertEqual(generated["candidate_inputs"], [
            {"name": "value", "type": "integer", "values": [1], "steps": [1, 3]},
        ])
        self.assertEqual(generated["capabilities"], {"demo.lookup": "read"})
        store = Recordings(self.ledger)
        self.assertEqual(stat.S_IMODE(store.path.stat().st_mode), 0o600)
        self.assertNotIn(secret.encode(), store.path.read_bytes())
        self.assertNotIn(secret, json.dumps(stopped))
        self.assertEqual(result("get_recording", recording=started["id"]), stopped)
        selected = store.select([{"run_id": step["run_id"], "outcome": step["outcome"], "actions": []}
                                 for step in capture["steps"]])
        self.assertEqual(draft(selected), generated)
        self.assertEqual([step["number"] for step in review_recording(capture, generated["source"])
                          if step["dropped"]], [2, 4])
        for prompt in ("record_a_worklet", "make_a_worklet"):
            response = portal.call(client.get_prompt, prompt)
            name = prompt.replace("_", "-")
            body = files("src.wyrit").joinpath("skills").joinpath(name).joinpath("SKILL.md").read_text(encoding="utf-8")
            self.assertEqual(response.messages[0].content.text, body)
            header = body.split("---", 2)[1].strip().splitlines()
            self.assertEqual(header[0], f"name: {name}")
            self.assertTrue(header[1].startswith("description: "))

    def test_fake_clock_expires_idle_and_retained_recordings(self):
        now = 1000
        store = Recordings(self.ledger, clock=lambda: now)
        store.heartbeat("session")
        recording = store.start("session", "Lookup", "Find an item")
        for tick in range(5, LIMIT + 1, 5):
            now = 1000 + tick
            store.heartbeat("session")
        closed = store.close("session")
        self.assertEqual(closed["closed_at"], 1000 + LIMIT)
        self.assertEqual(closed["close_reason"], "idle limit")
        self.assertIn("60-minute", store.notice("session"))
        self.assertIsNone(store.notice("session"))
        self.assertEqual(store.get(recording["id"])["steps"], [])
        now = 1000 + DEFAULT_SOURCE_SECONDS
        with self.assertRaisesRegex(ConfigError, "does not exist or has expired"):
            store.get(recording["id"])

    def test_unknown_write_is_preserved_and_retry_is_left_out(self):
        call = {"capability": "demo.write", "class": "write", "arguments": {"value": 1},
                "arguments_available": True}
        recording = {"steps": [
            {"outcome": "FAILED", "calls": [{**call, "outcome": "UNKNOWN", "code": "CALL_TIMEOUT"}]},
            {"outcome": "SUCCESS", "calls": [{**call, "outcome": "SUCCEEDED", "code": "SUCCEEDED"}]},
        ]}
        generated = draft(recording)
        self.assertEqual(generated["dropped_steps"], [1, 2])
        self.assertEqual(generated["capabilities"], {})
        self.assertEqual(recording["steps"][0]["calls"][0]["outcome"], "UNKNOWN")

    def test_ending_session_closes_recording(self):
        store = Recordings(self.ledger)
        store.heartbeat("session")
        recording = store.start("session", "Lookup", "Find an item")
        store.close("session", ending=True)
        self.assertEqual(store.sessions(), [])
        closed = store.close("session")
        self.assertEqual(closed["id"], recording["id"])
        self.assertEqual(closed["steps"], [])
        self.assertEqual(closed["close_reason"], "session ended")
        self.assertIn("session ended", store.notice("session"))
        self.assertIsNone(store.notice("session"))

    def test_busy_writes_retry_without_losing_a_run(self):
        store = BusyRecordings(self.ledger)
        store.heartbeat("session")
        with patch("src.wyrit.recordings.sleep") as backoff:
            store.busy_writes = 2
            started = store.start("session", "Lookup", "Find an item")
            capture = RunCapture("kept-run", "return null;", recordings=store, session="session")
            store.busy_writes = 2
            capture.start(self.ledger)
            store.busy_writes = 2
            capture.finish(status="SUCCESS")
            store.busy_writes = 2
            closed = store.close("session")
        self.assertEqual(backoff.call_count, 8)
        self.assertEqual(closed["id"], started["id"])
        self.assertEqual([step["run_id"] for step in closed["steps"]], ["kept-run"])
        self.assertEqual(closed["steps"][0]["outcome"], "SUCCESS")
        self.assertFalse(closed["incomplete"])

    def test_busy_store_preserves_missing_runs_and_closes_while_locked(self):
        store = BusyRecordings(self.ledger)
        store.heartbeat("session")
        started = store.start("session", "Lookup", "Find an item")
        late_failure = RunCapture("missing-step", "return null;", recordings=store, session="session")
        late_failure.start(self.ledger)
        store.busy_writes = 100
        with patch("src.wyrit.recordings.sleep"):
            self.assertIsNone(late_failure.finish(status="SUCCESS"))
            early_failure = RunCapture("missing-link", "return null;", recordings=store, session="session")
            early_failure.start(self.ledger)
            self.assertIsNone(early_failure.finish(status="SUCCESS"))
            self.assertEqual(store.get(started["id"], allow_open=True)["missing_runs"],
                             ["missing-step", "missing-link"])
            closed = store.close("session")
        self.assertEqual(closed["id"], started["id"])
        self.assertIsNotNone(closed["closed_at"])
        self.assertTrue(closed["incomplete"])
        self.assertEqual(closed["missing_runs"], ["missing-step", "missing-link"])
        self.assertEqual(draft(closed)["missing_runs"], closed["missing_runs"])
        self.assertEqual(Recordings(self.ledger).get(started["id"]), closed)
        self.assertIsNone(store.sessions()[0]["recording"])
        store.busy_writes = 0
        store.heartbeat("session")
        store.start("session", "Next", "Find another item")
        self.assertEqual(store.get(started["id"]), closed)

    def test_mcp_reports_automatic_stop_on_one_result(self):
        now = [1000]
        store = Recordings(self.ledger, clock=lambda: now[0])
        with patch("src.wyrit.mcp_server.Recordings", return_value=store):
            server = create_server(CapabilityRegistry([]), allowed_capability_ids=[], ledger_path=self.ledger)
        portal = self.enterContext(start_blocking_portal())
        client = self.enterContext(portal.wrap_async_context_manager(
            create_connected_server_and_client_session(server._mcp_server)))

        def call(tool, **arguments):
            return portal.call(client.call_tool, tool, arguments)

        started = json.loads(call("start_recording", name="Lookup", goal="Find an item").content[0].text)
        session = store.sessions()[0]["id"]
        now[0] += 5
        store.close(session, ending=True)
        stopped = json.loads(call("stop_recording").content[0].text)
        self.assertEqual(stopped["recording"]["close_reason"], "session ended")
        with patch("src.wyrit.embed.run_javascript", return_value=RunResult("SUCCESS")):
            first = json.loads(call("execute", source="return null;").content[0].text)
            second = json.loads(call("execute", source="return null;").content[0].text)
        self.assertEqual(first["recording_notice"], stopped["recording"]["notice"])
        self.assertNotIn("recording_notice", second)
        now[0] += DEFAULT_SOURCE_SECONDS
        expired = call("get_recording", recording=started["id"])
        self.assertTrue(expired.isError)
        self.assertIn("expired", expired.content[0].text)

    def test_mcp_run_succeeds_when_recording_admission_stays_busy(self):
        store = BusyRecordings(self.ledger)
        with patch("src.wyrit.mcp_server.Recordings", return_value=store):
            server = create_server(CapabilityRegistry([]), allowed_capability_ids=[], ledger_path=self.ledger)
        portal = self.enterContext(start_blocking_portal())
        client = self.enterContext(portal.wrap_async_context_manager(
            create_connected_server_and_client_session(server._mcp_server)))

        def result(tool, **arguments):
            response = portal.call(client.call_tool, tool, arguments)
            self.assertFalse(response.isError, response.content)
            return json.loads(response.content[0].text)

        def fake_guest(source, *, _capture, **unused):
            _capture.finish(status="SUCCESS")
            return RunResult("SUCCESS", value="done")

        result("start_recording", name="Lookup", goal="Find an item")
        store.busy_writes = 100
        with patch("src.wyrit.recordings.sleep"), patch("src.wyrit.embed.run_javascript", side_effect=fake_guest):
            run = result("execute", source='return "done";')
            self.assertEqual(run["status"], "SUCCESS")
            self.assertEqual(run["value"], "done")
            stopped = result("stop_recording")
        self.assertTrue(stopped["recording"]["incomplete"])
        self.assertEqual(stopped["draft"]["missing_runs"], [run["run_id"]])

    def test_declined_skill_install_writes_nothing(self):
        client = Client("Claude Code", self.directory / "mcp.json", skills=self.directory / "skills")
        with patch("builtins.input", return_value="n") as confirm:
            client.change_skills("install")
        confirm.assert_called_once()
        self.assertFalse(client.skills.exists())
