"""Exercise recording through MCP and the private capture store."""

from importlib.resources import files
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from anyio.from_thread import start_blocking_portal
from mcp.shared.memory import create_connected_server_and_client_session

from src.wyrit.capabilities import Capability, CapabilityRegistry
from src.wyrit.capture import DEFAULT_SOURCE_SECONDS
from src.wyrit.cli_clients import Client
from src.wyrit.host_config import ConfigError
from src.wyrit.invocation import CallError, InvocationProtocol
from src.wyrit.mcp_server import create_server
from src.wyrit.recordings import LIMIT, Recordings, draft, review_recording
from src.wyrit.runtime import RunResult


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.ledger = self.directory / "runs.jsonl"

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
        selected = store.select([{"run_id": step["run_id"], "outcome": step["outcome"], "actions": []}
                                 for step in capture["steps"]])
        self.assertEqual(draft(selected), generated)
        self.assertEqual([step["number"] for step in review_recording(capture, generated["source"])
                          if step["dropped"]], [2, 4])
        for prompt in ("record_a_worklet", "make_a_worklet"):
            response = portal.call(client.get_prompt, prompt)
            name = prompt.replace("_", "-")
            body = files("src.wyrit").joinpath("skills", name, "SKILL.md").read_text()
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
        with self.assertRaisesRegex(ConfigError, "no open recording"):
            store.close("session")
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
        self.assertEqual(store.get(recording["id"])["steps"], [])

    def test_declined_skill_install_writes_nothing(self):
        client = Client("Claude Code", self.directory / "mcp.json", skills=self.directory / "skills")
        with patch("builtins.input", return_value="n") as confirm:
            client.change_skills("install")
        confirm.assert_called_once()
        self.assertFalse(client.skills.exists())
