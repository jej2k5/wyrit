from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
import unittest
from unittest.mock import Mock, patch

from mcp import ClientSession, types

from bench.__main__ import ROOT, main
from bench.agent import check_answer, create_server, read_outcomes, run_agent
from bench.clients import github_snapshot
from bench.generate_fan_out import generate
from bench.tasks import GENERATED_MANIFEST, canonical, check, digest, github_fixture, load_tasks
from native_support import require_native
from src.wyrit.invocation import CallError
from src.wyrit.ledger import append_record, open_ledger
from src.wyrit.native_sandbox import SandboxUnavailable


SETTINGS = {"model": "test-model", "max_turns": 5, "max_tokens": 100}
TASKS = {task["id"]: task for task in load_tasks(ROOT / "tasks")}


def calls(*tools):
    return {
        "content": [{"type": "tool_use", "id": f"call_{index}", "name": name, "input": arguments}
                    for index, (name, arguments) in enumerate(tools)],
        "stop_reason": "tool_use",
        "usage": {"input_tokens": 11, "output_tokens": 7},
    }


def answer(value, *, input_tokens=19):
    return {"content": [{"type": "text", "text": json.dumps(value)}],
            "stop_reason": "end_turn",
            "usage": {"input_tokens": input_tokens, "output_tokens": 3}}


class BenchTests(unittest.TestCase):
    def test_read_outcomes_reports_successful_worklet_from_ledger(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "runs.jsonl"
            with open_ledger(path) as fd:
                append_record(fd, {"outcome": "SUCCESS", "actions": [], "worklet": "count-tickets"})
            successful_worklets = []
            read_outcomes(path, {}.get, [], [], successful_worklets=successful_worklets)
            self.assertEqual(successful_worklets, ["count-tickets"])

    def test_fan_out_generation_and_checked_in_manifest(self):
        directory = ROOT / "tasks"
        generated = list(generate())
        self.assertEqual(generated, list(generate()))
        manifest = json.loads((directory / GENERATED_MANIFEST).read_text())
        self.assertEqual(manifest, {task["id"]: digest(task) for task in generated})
        for path in directory.rglob("*"):
            if path.is_file():
                self.assertLessEqual(path.stat().st_size, 64 * 1024, path.name)
        for task, minimum, maximum, comments in zip(generated, (1100, 5000), (1500, 7000), (3, 10)):
            self.assertEqual(task, TASKS[task["id"]])
            self.assertEqual(len(task["required_requests"]), 31)
            for ticket in task["tools"]["get-ticket"]["cases"]:
                self.assertEqual(len(ticket["result"]["comments"]), comments)
                self.assertIn(len(canonical(ticket["result"])), range(minimum, maximum))
        with TemporaryDirectory() as directory:
            path = Path(directory)
            (path / GENERATED_MANIFEST).write_text("{}")
            with self.assertRaisesRegex(ValueError, "do not match"):
                load_tasks(path)

    def test_answer_checker_accepts_only_json_or_a_standalone_fence(self):
        task = TASKS["failure-and-denial"]
        value = json.dumps(task["expected"])
        for response in (value, f"```json\n{value}\n```", f"\n```\r\n{value}\r\n```\n"):
            with patch("bench.agent.check", return_value=True) as check_value:
                self.assertTrue(check_answer(task, response, [], []))
                check_value.assert_called_once_with(task, task["expected"], [], [])
        for response in (f"Answer:\n```json\n{value}\n```",
                         f"```\n{value}\n```\nDone", f"{value}\nDone",
                         f"```\n{value}\n```\n```\n{value}\n```"):
            self.assertFalse(check_answer(task, response, [], []))

    def test_direct_dependent_chain_and_usage(self):
        task = TASKS["dependent-chain"]

        def model(**request):
            messages = request["messages"]
            self.assertEqual(request["model"], "test-model")
            self.assertEqual({tool["name"] for tool in request["tools"]},
                             {"list-projects", "project-detail"})
            if len(messages) == 1:
                return calls(("list-projects", {}))
            results = messages[-1]["content"]
            if len(messages) == 3:
                listed = json.loads(results[0]["content"])["projects"]
                return calls(*[("project-detail", {"detail_key": row["detail_key"]})
                               for row in listed if (row["region"], row["status"]) == ("north", "active")])
            self.assertEqual([block["tool_use_id"] for block in results], ["call_0", "call_1"])
            return answer({"project_count": len(results),
                           "billable_minutes": sum(json.loads(block["content"])["billable_minutes"]
                                                   for block in results)})

        row = run_agent(task, "direct", model, SETTINGS)
        self.assertTrue(row["correct"])
        self.assertEqual([row[key] for key in ("input_tokens", "output_tokens", "model_turns",
                                              "tool_calls", "downstream_calls")], [41, 17, 3, 3, 3])
        self.assertGreater(row["wall_seconds"], 0)
        self.assertFalse(check(task, task["expected"], [], []))

    def test_direct_error_and_denial_are_observed(self):
        task = TASKS["failure-and-denial"]

        def model(**request):
            if len(request["messages"]) == 1:
                return calls(("read-status", {}), ("write-maintenance", {}))
            read, write = request["messages"][-1]["content"]
            self.assertTrue(read["is_error"] and write["is_error"])
            self.assertEqual(read["content"], "Fixture tool failed")
            self.assertEqual(write["content"], "DENIED: Fixture write denied by policy")
            return answer({"read": "failed", "write": "denied"})

        row = run_agent(task, "direct", model, SETTINGS)
        self.assertTrue(row["correct"])
        self.assertEqual(row["downstream_calls"], 1)

    def test_wyrit_search_reaches_the_same_fixture_with_no_network(self):
        task = TASKS["failure-and-denial"]

        def model(**request):
            self.assertEqual({tool["name"] for tool in request["tools"]},
                             {"search", "execute", "start_recording", "stop_recording", "get_recording"})
            if len(request["messages"]) == 1:
                return calls(("search", {"query": "maintenance"}))
            result = json.loads(request["messages"][-1]["content"][0]["content"])
            self.assertEqual(result["matches"][0]["id"], "bench.write-maintenance")
            return answer(task["expected"])

        row = run_agent(task, "wyrit", model, SETTINGS)
        self.assertFalse(row["correct"])
        self.assertEqual(row["tool_calls"], 1)
        self.assertEqual(row["downstream_calls"], 0)

    def test_wyrit_recorded_ledger_and_plain_text_result(self):
        task = TASKS["failure-and-denial"]
        recorded = Path(__file__).with_name("fixtures") / "bench-runs.jsonl"
        dispatch = ledger = None

        def configure(registry, adapter_dispatch, **options):
            nonlocal dispatch, ledger
            dispatch, ledger = adapter_dispatch, options["ledger_path"]
            return create_server(registry, adapter_dispatch, **options)

        async def execute(session, name, arguments):
            self.assertEqual(name, "execute")
            ledger.write_text(recorded.read_text(encoding="utf-8"), encoding="utf-8")
            return types.CallToolResult(content=[types.TextContent(type="text", text="plain text")])

        def model(**request):
            if len(request["messages"]) == 1:
                with self.assertRaises(CallError):
                    dispatch("bench.read-status", {}, deadline=monotonic() + 10)
                return calls(("execute", {"source": "return null;"}))
            result = json.loads(request["messages"][-1]["content"][0]["content"])
            block, = result
            self.assertEqual((block["type"], block["text"]), ("text", "plain text"))
            return answer(task["expected"])

        with (patch("bench.agent.create_server", side_effect=configure),
              patch.object(ClientSession, "call_tool", execute)):
            row = run_agent(task, "wyrit", model, SETTINGS)
        self.assertTrue(row["correct"], row)
        self.assertEqual(row["downstream_calls"], 1)
        self.assertEqual(row["tool_outcomes"], [
            *task["required_outcomes"], {"tool": None, "outcome": "DENIED"},
            {"tool": None, "outcome": "DENIED"},
        ])

    def test_wyrit_execute_with_real_sandbox_and_fixture(self):
        require_native(self)
        task = TASKS["failure-and-denial"]
        source = """
        const outcomes = {};
        for (const [key, id] of [["read", "bench.read-status"], ["write", "bench.write-maintenance"]]) {
            try { await tools.call(id, {}); outcomes[key] = "succeeded"; }
            catch (e) {
                outcomes[key] = e.message === "Capability call denied" ? "denied" : "failed";
            }
        }
        return outcomes;
        """

        def model(**request):
            if len(request["messages"]) == 1:
                return calls(("execute", {"source": source}))
            result = json.loads(request["messages"][-1]["content"][0]["content"])
            self.assertEqual(result["status"], "SUCCESS")
            return answer(result["value"])

        row = run_agent(task, "wyrit", model, SETTINGS)
        self.assertTrue(row["correct"])
        self.assertEqual(row["execution_statuses"], ["SUCCESS"])
        self.assertEqual(row["downstream_calls"], 1)

    def test_wyrit_execute_fails_closed_without_native_sandbox(self):
        task = TASKS["failure-and-denial"]

        def model(**request):
            if len(request["messages"]) == 1:
                return calls(("execute", {"source": 'return await tools.call("bench.read-status", {});'}))
            result = json.loads(request["messages"][-1]["content"][0]["content"])
            self.assertEqual(result["status"], "FAILED")
            self.assertEqual(result["reason"], "Native sandbox unavailable")
            return answer(task["expected"])

        with (
            patch("src.wyrit.runtime.shutil.which", return_value="/trusted/node"),
            patch("src.wyrit.runtime.native_command",
                  side_effect=SandboxUnavailable("Native sandbox unavailable")),
            patch("src.wyrit.runtime.subprocess.Popen") as launch,
        ):
            row = run_agent(task, "wyrit", model, SETTINGS)
        launch.assert_not_called()
        self.assertFalse(row["correct"])
        self.assertEqual(row["execution_statuses"], ["FAILED"])
        self.assertEqual(row["downstream_calls"], 0)

    def test_calibration_gate_and_reports(self):
        model = Mock(side_effect=lambda **req: answer(
            [], input_tokens=30 if "execute" in {tool["name"] for tool in req["tools"]} else 10,
        ))
        output = Path(self.enterContext(TemporaryDirectory(dir=os.getcwd())))
        options = ["--driver", "api", "--output", str(output), "--repetitions", "2"]
        captured = self.enterContext(redirect_stdout(StringIO()))
        self.enterContext(redirect_stderr(StringIO()))
        network = self.enterContext(patch("bench.clients.HTTPSConnection"))
        snapshot = Mock()
        inject = {"model_client": model, "env": {}, "snapshot_loader": snapshot}
        with self.assertRaises(SystemExit) as blocked:
            main(["run", *options], **inject)
        self.assertEqual(blocked.exception.code, 2)
        self.assertEqual(main(["run", *options, "--calibration-id", "0" * 64], **inject), 1)
        model.assert_not_called()
        self.assertEqual(main(["calibrate", *options], **inject), 0)
        self.assertEqual(model.call_count, 13)
        snapshot.assert_not_called()
        network.assert_not_called()
        calibration, = (output / "calibrations").glob("*.json")
        record = json.loads(calibration.read_text())
        self.assertAlmostEqual(record["projected_cost_usd"], 0.00291)
        self.assertIn("Projected cost for 26 runs", captured.getvalue())
        self.assertIn("GITHUB_TOKEN is unset", captured.getvalue())
        self.assertEqual(main(["run", "--driver", "api", "--output", str(output), "--repetitions", "4",
                               "--calibration-id", calibration.stem], **inject), 1)
        self.assertEqual(main(["run", *options, "--calibration-id", calibration.stem],
                              **{**inject, "env": {"GITHUB_TOKEN": "test-token"}}), 1)
        snapshot.assert_not_called()
        self.assertEqual(model.call_count, 13)
        self.assertEqual(main(["run", *options, "--calibration-id", calibration.stem], **inject), 0)
        report_path, = output.glob("run-*/report.json")
        report = json.loads(report_path.read_text())
        self.assertEqual(len(report["runs"]), 26)
        self.assertEqual(len(report["per_task"]), 5)
        self.assertEqual({row["task"] for row in report["runs"] if row["approach"] == "wyrit-worklet"},
                         {"dependent-chain", "fan-out", "fan-out-large"})
        chain = report["per_task"]["dependent-chain"]
        self.assertAlmostEqual(chain["ratios_vs_direct"]["wyrit-worklet"]["cost_usd"], 1.8)
        direct_time = chain["approaches"]["direct"]["metrics"]["wall_seconds"]["mean"]
        for approach in ("wyrit", "wyrit-worklet"):
            approach_time = chain["approaches"][approach]["metrics"]["wall_seconds"]["mean"]
            self.assertAlmostEqual(chain["ratios_vs_direct"][approach]["wall_seconds"],
                                   approach_time / direct_time)
        self.assertIsNone(report["per_task"]["mismatches"]["ratios_vs_direct"]["wyrit-worklet"]["cost_usd"])
        overall = report["overall"]
        self.assertIn("input_tokens", overall["wyrit_losses"])
        self.assertEqual(overall["wyrit_minus_direct"]["input_tokens"], 20)
        self.assertEqual(overall["approaches"]["wyrit"]["metrics"]["input_tokens"]["variance"], 0)
        markdown = report_path.with_suffix(".md").read_text()
        self.assertIn("## failure-and-denial", markdown)
        self.assertIn("Wyrit trails on", markdown)
        self.assertIn("Wyrit-worklet mean", markdown)
        self.assertIn("| wyrit-worklet | 1.800× |", markdown)

    def test_api_errors_keep_measured_usage_and_write_reports(self):
        def model(**request):
            if "execute" in {tool["name"] for tool in request["tools"]}:
                raise RuntimeError("Anthropic returned HTTP 529")
            if len(request["messages"]) == 1:
                return calls(("read-status", {}))
            raise RuntimeError("Anthropic returned HTTP 429")

        output = Path(self.enterContext(TemporaryDirectory()))
        suite = output / "tasks"
        suite.mkdir()
        (suite / "task.json").write_text(json.dumps(TASKS["failure-and-denial"]))
        options = ["--driver", "api", "--output", str(output), "--tasks", str(suite),
                   "--repetitions", "1"]
        self.enterContext(redirect_stdout(StringIO()))
        inject = {"model_client": model, "env": {}}
        self.assertEqual(main(["calibrate", *options], **inject), 0)
        calibration, = (output / "calibrations").glob("*.json")
        self.assertEqual(main(["run", *options, "--calibration-id", calibration.stem], **inject), 0)
        report, = output.glob("run-*/report.json")
        for path in (calibration, report):
            direct, wyrit = json.loads(path.read_text())["runs"]
            self.assertIn("HTTP 429", direct["error"])
            self.assertEqual(direct["total_tokens"], 18)
            self.assertGreater(direct["cost_usd"], 0)
            self.assertEqual(direct["downstream_calls"], 1)
            self.assertIn("HTTP 529", wyrit["error"])
            self.assertFalse(wyrit["correct"])
        self.assertIn("HTTP 429", report.with_suffix(".md").read_text())

    def test_github_fixture_gets_fixed_read_only_data_and_checks_each_issue(self):
        with patch("bench.clients.request_json", side_effect=[
            [{"number": 1, "pull_request": {}}, {"number": 2}, {"number": 5}],
            [{"body": "TEST!"}, {"body": "nothing here"}],
            [{"body": "test test"}],
        ]) as request:
            snapshot = github_snapshot("test-token")
        self.assertEqual(list(snapshot), [2, 5])
        for call in request.call_args_list:
            self.assertEqual(call.args[:2], ("api.github.com", "GET"))
            self.assertTrue(call.args[2].startswith("/repos/jej2k5/mcpxy-test/issues"))
        task = github_fixture(TASKS["github-comments"], snapshot)
        required = task["required_requests"]
        self.assertTrue(check(task, {"count": 2}, required, []))
        self.assertFalse(check(task, {"count": 2}, required[:-1], []))
        self.assertFalse(check(task, {"count": 3}, required, []))
