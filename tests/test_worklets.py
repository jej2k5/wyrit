import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings

from anyio.from_thread import start_blocking_portal
from mcp.shared.memory import create_connected_server_and_client_session

from bench.agent import read_outcomes
from native_support import require_native
from src.wyrit.configured_host import configured_host
from src.wyrit.host_config import ConfigError, load_config
from src.wyrit.ledger import append_record, open_ledger, read_ledger
from src.wyrit.mcp_server import create_server
from src.wyrit.recordings import DEFAULT_SOURCE_SECONDS, Recordings, draft
from src.wyrit.runtime import RunResult
from src.wyrit.worklets import source_digest
from test_budgets import PEER
from test_live_sessions import FIXTURE


SCHEMA = {
    "type": "object", "properties": {"number": {"type": "integer"}},
    "required": ["number"], "additionalProperties": False,
}


class WorkletNamingTests(unittest.TestCase):
    def test_ledger_and_bench_read_mixed_field_names(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        path = directory / "runs.jsonl"
        old = b'{"recipe":"old","outcome":"SUCCESS","actions":[]}\n'
        path.write_bytes(old)
        with open_ledger(path) as fd:
            append_record(fd, {"worklet": "new", "outcome": "SUCCESS", "actions": []})
        first, second = path.read_bytes().splitlines(keepends=True)
        self.assertEqual(first, old)
        self.assertIn(b'"worklet":"new"', second)
        self.assertNotIn(b'"recipe"', second)
        self.assertEqual([row["worklet"] for row in read_ledger(path)], ["old", "new"])
        successful = []
        read_outcomes(path, lambda name: name, [], [], successful_worklets=successful)
        self.assertEqual(successful, ["old", "new"])

    def test_legacy_config_key_warns_once_and_conflicts_with_new_key(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = directory / "wyrit.toml"
        original = 'recipes_path = "existing"\n'
        config.write_text(original)
        with warnings.catch_warnings(record=True) as notices:
            warnings.simplefilter("default")
            for _ in range(2):
                self.assertEqual(load_config(config).worklets_path, directory / "existing")
        self.assertEqual([str(notice.message) for notice in notices],
                         ["The recipes_path key is now called worklets_path."])
        self.assertEqual(config.read_text(), original)
        config.write_text(original + 'worklets_path = "current"\n')
        with self.assertRaisesRegex(ConfigError, r"worklets_path.*recipes_path"):
            load_config(config)

    def test_old_name_is_limited_to_compatibility_code(self):
        root = Path(__file__).resolve().parents[1]
        legacy = re.compile("recipe", re.IGNORECASE)
        allowed = {
            "src/wyrit/console/__main__.py": {'if page_path == "/recipes":'},
            "src/wyrit/host_config.py": {
                'if "recipes_path" in data:',
                'raise ConfigError("Use only worklets_path. Remove recipes_path from the config.")',
                'warnings.warn("The recipes_path key is now called worklets_path.", UserWarning)',
                'data["worklets_path"] = data.pop("recipes_path")',
            },
            "src/wyrit/ledger.py": {
                'if "recipe" in record:',
                'record.setdefault("worklet", record.pop("recipe"))',
                'if record.get("reason") == "RECIPE_UNDECLARED":',
                'if isinstance(action, dict) and action.get("reason") == "RECIPE_UNDECLARED":',
            },
        }
        paths = [root / name for name in
                 ("README.md", "docs/QUICKSTART.md", "docs/EMBEDDING.md")]
        for directory in ("src", "bench", "examples"):
            paths.extend(path for path in (root / directory).rglob("*")
                         if path.is_file() and "__pycache__" not in path.parts)
        matches = []
        for path in paths:
            name = path.relative_to(root).as_posix()
            if legacy.search(name):
                matches.append(name)
            for number, line in enumerate(path.read_text(errors="replace").splitlines(), 1):
                if legacy.search(line) and line.strip() not in allowed.get(name, ()):
                    matches.append(f"{name}:{number}")
        self.assertEqual(matches, [])


@unittest.skipUnless(shutil.which("node"), "Node.js required for worklet proposals")
class WorkletTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.fixture = self.directory / "peer.py"
        self.fixture.write_text(FIXTURE)
        self.config = self.directory / "wyrit.toml"
        self.path = self.directory / "worklets" / "test-worklet.json"
        self.write_config()
        self.host = self.enterContext(configured_host(self.config))
        self.portal = self.enterContext(start_blocking_portal())
        server = create_server(self.host)
        self.client = self.enterContext(self.portal.wrap_async_context_manager(
            create_connected_server_and_client_session(server._mcp_server)
        ))

    def write_config(self, *, suffix="", extra_args=()):
        args = [str(self.fixture), str(self.directory / "pid"), str(self.directory / "calls"),
                *extra_args]
        self.config.write_text(
            'worklets_path = "worklets"\nledger_path = "runs.jsonl"\n'
            '[limits]\nmax_calls = 1\n'
            '[servers.peer]\nnamespace = "peer"\ntransport = "stdio"\nexpose = "all"\n'
            f'command = {json.dumps(sys.executable)}\nargs = {json.dumps(args)}\n'
            + suffix
        )

    def call(self, tool, **arguments):
        return self.portal.call(self.client.call_tool, tool, arguments)

    def result(self, tool, **arguments):
        response = self.call(tool, **arguments)
        self.assertFalse(response.isError, response)
        return json.loads(response.content[0].text)

    def proposal(self, source):
        return dict(name="test-worklet", description="A reviewed example", input_schema=SCHEMA, source=source)

    def approve(self):
        entry, = self.host.worklets(details=True)
        self.host.change_worklet("approve", entry["name"], entry["revision"], "operator", set())
        return json.loads(self.path.read_text())

    def description(self):
        return next(tool.description for tool in self.portal.call(self.client.list_tools).tools
                    if tool.name == "execute")

    def test_proposal_links_recording_and_reports_dropped_step(self):
        now = [1000]
        store = Recordings(self.host.ledger_path, clock=lambda: now[0])
        store.heartbeat("test-session")
        recording = store.start("test-session", "Lookup", "Find a number")["id"]
        for index, (outcome, code) in enumerate((("FAILED", "TOOL_ERROR"), ("SUCCESS", "SUCCEEDED"))):
            run = str(index)
            position, active = store.admit("test-session", run)
            store.save_step({"run_id": run, "source": "return null;", "outcome": outcome,
                             "calls": [{"capability": "peer.original", "class": "read",
                                        "outcome": "FAILED" if index == 0 else "SUCCEEDED",
                                        "code": code, "arguments_available": True,
                                        "arguments": {"number": 1}}]},
                            set(), {}, {}, active, position, ())
        store.mark_missing(recording, "missing-run", position)
        stopped = store.close("test-session")
        request = self.proposal('// Recorded step 1\n' + draft(stopped)["source"].split("\n", 1)[1])
        request["proposer_note"] = "I kept the first step and dropped the second."
        with patch("src.wyrit.configured_host.Recordings", return_value=store):
            missing = self.call("propose_worklet", **request, recording="0" * 32)
            self.assertTrue(missing.isError)
            self.assertFalse(self.path.exists())
            now[0] += DEFAULT_SOURCE_SECONDS
            expired = self.call("propose_worklet", **request, recording=recording)
            self.assertTrue(expired.isError)
            self.assertIn("expired", expired.content[0].text)
            self.assertFalse(self.path.exists())
            now[0] -= DEFAULT_SOURCE_SECONDS
            proposed = self.result("propose_worklet", **request, recording=recording)
            self.assertEqual(proposed["recording"], recording)
            worklet, = self.host.worklets(details=True)
        self.assertEqual(worklet["proposal"]["recording"], recording)
        self.assertEqual(worklet["proposal"]["proposer_note"], request["proposer_note"])
        self.assertEqual(worklet["state"], "pending")
        self.assertEqual(worklet["missing_recording_runs"], ["missing-run"])
        self.assertEqual([step["dropped"] for step in worklet["recording_steps"]], [True, False, True])
        self.assertEqual(worklet["recording_steps"][0]["calls"][0]["code"], "TOOL_ERROR")

    def test_recording_captures_an_approved_worklet_run(self):
        self.result("propose_worklet", **self.proposal('return await tools.call("peer.original", args);'))
        self.approve()

        def fake_guest(source, *, _capture, arguments, **unused):
            _capture.called("peer.original", arguments, "SUCCEEDED", "SUCCEEDED")
            _capture.finish([{"capability": "peer.original"}], "SUCCESS")
            return RunResult("SUCCESS")

        self.result("start_recording", name="Lookup", goal="Run the saved lookup")
        with patch("src.wyrit.embed.run_javascript", side_effect=fake_guest):
            run = self.result("run_worklet", name="test-worklet", arguments={"number": 4})
        stopped = self.result("stop_recording")
        step, = stopped["recording"]["steps"]
        self.assertEqual(step["run_id"], run["run_id"])
        self.assertEqual(step["source"], 'return await tools.call("peer.original", args);')
        self.assertEqual(step["calls"][0]["arguments"], {"number": 4})

    def test_proposal_discovery_and_drift(self):
        tools = {tool.name for tool in self.portal.call(self.client.list_tools).tools}
        self.assertTrue({"run_worklet", "propose_worklet"} <= tools)
        self.assertFalse(any("recipe" in name for name in tools))
        request = self.proposal('return await tools.call("peer.original", args);')
        for statement in ('return tools.call(args.id, args);', 'const call = tools.call; return call(args.id, args);'):
            self.assertTrue(self.call("propose_worklet", **{**request, "source": statement}).isError)
        self.assertFalse(self.path.exists())
        self.assertEqual(self.result("propose_worklet", **request)["state"], "pending")
        self.assertNotIn("approval", json.loads(self.path.read_text()))
        self.assertNotIn("test-worklet", self.description())
        self.assertEqual(self.result("search", query="test-worklet")["matches"], [])
        self.assertTrue(self.call("run_worklet", name="test-worklet", arguments={"number": 1}).isError)
        approved = self.approve()
        self.assertEqual(approved["approval"]["source_digest"], source_digest(approved))
        self.assertIn('test-worklet [read] ({"number"*: integer})', self.description())
        self.assertEqual(self.result("search", query="test-worklet")["matches"][0]["tool"], "run_worklet")
        self.assertTrue(self.call("propose_worklet", **request).isError)
        self.assertEqual(json.loads(self.path.read_text()), approved)
        invalid = self.call("run_worklet", name="test-worklet", arguments={"number": "2"})
        self.assertTrue(invalid.isError)
        self.assertIn("INVALID_ARGUMENTS", invalid.content[0].text)

        self.path.write_text(json.dumps({**approved, "source": "return 42;"}))
        entry, = self.host.worklets(details=True)
        self.assertEqual(entry["state"], "unapproved")
        self.assertIn("return 42", entry["diff"])
        self.assertNotIn("test-worklet", self.description())
        self.assertEqual(self.result("search", query="test-worklet")["matches"], [])
        self.path.write_text(json.dumps(approved))
        self.write_config(suffix='[servers.peer.capabilities.original]\nclassification = "write"\n')
        self.host.reload(self.config)
        entry, = self.host.worklets()
        self.assertEqual(entry["state"], "stale")
        change = "Capability peer.original classification changed from read to write."
        self.assertIn(change, entry["reason"])
        denied = self.call("run_worklet", name="test-worklet", arguments={"number": 1})
        self.assertTrue(denied.isError)
        self.assertIn(change, denied.content[0].text)
        self.fixture.write_text(FIXTURE.replace('"type": "object"', '"type": "object", "maxProperties": 3'))
        self.write_config(extra_args=("restart",))
        self.host.reload(self.config)
        entry, = self.host.worklets()
        self.assertEqual(entry["state"], "stale")
        self.assertIn("Capability peer.original input schema changed.", entry["reason"])
        self.assertNotIn("test-worklet", self.description())
        self.approve()
        current, = self.host.worklets()
        self.assertEqual(current["state"], "runnable")
        self.host.change_worklet("retire", current["name"], current["revision"], "operator", set())
        self.assertEqual(self.result("search", query="test-worklet")["matches"], [])
        denied = self.call("run_worklet", name="test-worklet", arguments={"number": 1})
        self.assertTrue(denied.isError)
        self.assertIn("Worklet is retired", denied.content[0].text)
        retired, = self.host.worklets()
        self.host.change_worklet("restore", retired["name"], retired["revision"], "operator", set())
        denied = self.call("run_worklet", name="test-worklet", arguments={"number": 1})
        self.assertTrue(denied.isError)
        self.assertIn("Approval is required", denied.content[0].text)

    def test_approved_run_binds_guest_arguments(self):
        require_native(self)
        self.result("propose_worklet", **self.proposal('return {number: args.number + 1};'))
        approved = self.approve()
        result = self.result("run_worklet", name="test-worklet", arguments={"number": 4})
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["value"], {"number": 5})
        record, = read_ledger(self.directory / "runs.jsonl")
        self.assertEqual(record["worklet"], "test-worklet")
        self.assertEqual(record["source_digest"], source_digest(approved))

    def test_worklet_checks_undeclared_calls_and_enforces_policy_and_budget(self):
        self.result("propose_worklet", **self.proposal('return await tools.call("peer.change", args);'))
        approved = self.approve()
        denied = {"type": "call", "call_id": 1, "capability": "peer.change",
                  "args": {}, "expect_error": "DENIED"}
        undeclared = {"type": "call", "call_id": 1, "capability": "peer.original",
                      "args": {}, "expect_error": "WORKLET_UNDECLARED"}
        result = {"type": "result", "result": True}

        def run(frames):
            # Use the fixed protocol peer to test trusted admission without sandbox availability.
            with patch("src.wyrit.runtime.native_command") as launcher:
                launcher.return_value.__enter__.return_value = (
                    [sys.executable, "-I", "-c", PEER, json.dumps(frames)], (),
                )
                return self.result("run_worklet", name="test-worklet", arguments={"number": 1})

        self.assertEqual(run([undeclared, result])["value"], True)
        self.assertEqual(run([denied, result])["value"], True)
        self.assertEqual(run([denied, {**denied, "call_id": 2}])["limit_hit"]["name"], "max_calls")
        self.assertFalse((self.directory / "pid.requests").exists())
        rows = list(read_ledger(self.directory / "runs.jsonl"))
        self.assertEqual(rows[0]["actions"][0]["reason"], "WORKLET_UNDECLARED")
        self.assertEqual(rows[1]["actions"][0]["reason"], "WRITE_POLICY")
        self.assertTrue(all(row["worklet"] == "test-worklet" and
                            row["source_digest"] == source_digest(approved) for row in rows))
