"""Exercise the optional pairing through the SDK's Streamable HTTP transport."""

from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from anyio import run
import httpx
from mcp.shared.memory import create_connected_server_and_client_session

from app_settings_support import isolate_app_settings
from native_support import require_native
import test_console
from src.wyrit.capabilities import RunAuthorization
from src.wyrit.configured_host import configured_host
from src.wyrit.console.__main__ import ConsoleServer
from src.wyrit.credentials import Reference
from src.wyrit.host_config import load_config
from src.wyrit.invocation import InvocationProtocol
from src.wyrit.mcp_server import create_server
from src.wyrit.runtime import RunResult


class MCPxyPairingTests(unittest.TestCase):
    def setUp(self):
        isolate_app_settings(self)
        directory = Path(self.enterContext(TemporaryDirectory()))
        self.ledger = directory / "runs.jsonl"
        self.path = directory / "wyrit.toml"
        self.path.write_text("""
ledger_path = "runs.jsonl"

[servers.proxy]
namespace = "github"
transport = "http"
url = "https://proxy.example.invalid/mcp/github"
expose = ["list_issues", "create_issue"]
deny_writes = false

[servers.proxy.headers]
Authorization = { env = "WYRIT_PAIRING_CANARY", prefix = "Bearer " }
""", encoding="utf-8")
        self.secret = "gh" + "p_" + "x" * 36
        self.traffic = []
        self.missing_tools = set()
        self.enterContext(patch.dict(os.environ, {"WYRIT_PAIRING_CANARY": self.secret}))
        self.config = load_config(self.path)
        client = httpx.AsyncClient
        self.enterContext(patch.object(
            httpx, "AsyncClient", side_effect=lambda **kwargs: client(
                transport=httpx.MockTransport(self.downstream), **kwargs,
            ),
        ))

    def downstream(self, request):
        if request.url.path != "/mcp/github":
            return httpx.Response(404)
        principals = {"Bearer " + self.secret: "wyrit-test-client"}
        principal = principals.get(request.headers.get("Authorization"))
        if principal is None:
            return httpx.Response(401)
        message = json.loads(request.content)
        if "id" not in message:
            return httpx.Response(202)
        reply = {"jsonrpc": "2.0", "id": message["id"]}
        params = message.get("params", {})
        match message["method"]:
            case "initialize":
                reply["result"] = {
                    "protocolVersion": params["protocolVersion"],
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "fixture", "version": "1"},
                }
            case "tools/list":
                reply["result"] = {"tools": [
                    {"name": name, "inputSchema": {"type": "object"},
                     "annotations": {"readOnlyHint": name == "list_issues"}}
                    for name in ("list_issues", "create_issue") if name not in self.missing_tools
                ]}
            case "tools/call":
                name = params["name"]
                self.traffic.append((principal, "github", name))
                if name in self.missing_tools:
                    reply["error"] = {"code": -32602, "message": "Tool unavailable"}
                elif name == "create_issue":
                    code, text = params["arguments"].get("refusal") or (
                        (-32003, "internal error") if params["arguments"].get("rpc_failure")
                        else (-32003, "policy_blocked:write_denied"))
                    reply["error"] = {"code": code, "message": text, "data": {"canary": self.secret}}
                else:
                    value = self.secret if params["arguments"].get("echo_credential") else {"issues": [42]}
                    reply["result"] = {"content": [], "structuredContent": value}
            case _:
                self.fail("Unexpected MCP method")
        return httpx.Response(200, json=reply)


    request = test_console.ConsoleTests.request

    def pair_from_console(self):
        self.path.write_text("""
ledger_path = "runs.jsonl"

[credentials.stores.proxy-env]
type = "env"
prefix = "WYRIT_PAIRING_"
""", encoding="utf-8")
        self.host = self.enterContext(configured_host(self.path))
        with patch.object(ConsoleServer, "server_bind"), patch.object(ConsoleServer, "server_activate"):
            self.server = self.enterContext(ConsoleServer(self.path, self.host, 4790))
        self.server.server_port = 4790
        self.assertEqual(self.mcpxy_post("pair", base_url="https://proxy.example.invalid/",
                                         upstream="github", store="proxy-env", secret="CANARY")[0], 200)

    def mcpxy_post(self, action, **kwargs):
        state = json.loads(self.request("/api/mcpxy")[1])
        return self.request("/api/mcpxy", {"action": action, "revision": state["revision"], **kwargs},
                            token=self.server.change_token, origin="http://127.0.0.1:4790")

    def needs_live_check(self):
        return {"kind": "mcpxy"} in json.loads(self.request("/api/overview")[1])["attention"]

    def test_console_pairing_writes_a_store_reference_and_discovers_tools(self):
        self.pair_from_console()
        pairing, = load_config(self.path).servers
        self.assertEqual(pairing.url, "https://proxy.example.invalid/mcp/github")
        self.assertEqual(pairing.headers, (("Authorization", Reference("CANARY", "proxy-env", "Bearer ")),))
        self.assertTrue(pairing.deny_writes)
        status, payload, _ = self.request("/api/mcpxy")
        self.assertEqual(status, 200)
        self.assertNotIn(self.secret.encode(), payload)
        self.assertNotIn(self.secret, self.path.read_text())
        self.assertEqual({tool["name"]: tool["classification"] for tool in json.loads(payload)["tools"]},
                         {"list_issues": "read", "create_issue": "write"})
        self.assertTrue(self.needs_live_check())
        self.assertEqual(self.request("/api/mcpxy", {"action": "check"},
                                      token=self.server.change_token)[0], 403)

    def test_console_live_check_reports_denial_missing_tool_and_no_policy_leak(self):
        def exchange(child, start, protocol, *args, **kwargs):
            self.assertNotIn(self.secret.encode(), start)
            source = json.loads(start)["source"]
            if source == "return typeof process;":
                self.assertEqual(tuple(protocol.authorization.capability_ids), ())
                return RunResult("SUCCESS", value="undefined")
            call = re.search(r'tools\.call\(("[^"]+"), JSON\.parse\(("(?:[^"\\]|\\.)*")\)\)', source)
            self.assertIsNotNone(call, source)
            capability = json.loads(call[1])
            arguments = json.loads(json.loads(call[2]))
            self.assertEqual(tuple(protocol.authorization.capability_ids), (capability,))
            reply = protocol.respond(protocol.envelope(
                "call", call_id=1, capability=capability, args=arguments,
            ))
            self.assertNotIn(self.secret, json.dumps(reply))
            if capability.endswith(".create_issue"):
                self.assertIn("error.reason === 'WRITE_POLICY'", source)
                return RunResult("SUCCESS", value=(reply.get("code"), reply.get("reason"))
                                 == ("DENIED", "WRITE_POLICY"))
            if reply["type"] == "call_error":
                return RunResult("FAILED")
            return RunResult("SUCCESS", value=reply["result"])

        with (
            patch("src.wyrit.runtime.shutil.which", return_value="/trusted/node"),
            patch("src.wyrit.runtime.native_command", return_value=nullcontext((["/trusted/node"], ()))),
            patch("src.wyrit.runtime.subprocess.Popen") as launch,
            patch("src.wyrit.runtime._exchange", side_effect=exchange),
        ):
            self.assert_live_check_reports()
        self.assertTrue(all(call.kwargs["env"] == {} for call in launch.call_args_list))

    def test_console_native_live_check(self):
        require_native(self)
        self.assert_live_check_reports()

    def assert_live_check_reports(self):
        self.pair_from_console()
        original = self.path.read_bytes()
        pairing = self.server.configuration.mcpxy

        def check(write_args=None, read_args=None):
            status, body, _ = self.mcpxy_post(
                "check", read={"tool": "list_issues", "args": read_args or {}},
                write={"tool": "create_issue", "args": write_args or {}}, confirm=True,
            )
            self.assertEqual(status, 200, body)
            self.assertNotIn(self.secret.encode(), body)
            self.assertNotIn(self.secret, pairing.reports.read_text())
            self.assertNotIn(self.secret, self.ledger.read_text())
            self.assertEqual(self.path.read_bytes(), original)
            self.assertTrue(dict((cap.id, denied) for cap, denied in self.host.catalog(None))
                            ["mcpxy-pairing.create_issue"])
            return json.loads(body)["report"]

        report = check()
        self.assertEqual([item["status"] for item in report["steps"]], ["pass"] * 4, report)
        self.assertEqual(set(report["run_ids"]), {"read", "write", "guest"})
        self.assertEqual([name for _, _, name in self.traffic], ["list_issues", "create_issue"])
        self.assertFalse(self.needs_live_check())
        failed = check({"rpc_failure": True})
        self.assertEqual([item["status"] for item in failed["steps"]], ["pass", "pass", "fail", "pass"])
        self.assertIn("did not confirm", failed["steps"][2]["evidence"])
        unknown, = [row for row in map(json.loads, self.ledger.read_text().splitlines())
                    if row["run_id"] == failed["run_ids"]["write"]]
        self.assertEqual([action["outcome"] for action in unknown["actions"]], ["UNKNOWN"])
        self.assertEqual([name for _, _, name in self.traffic],
                         ["list_issues", "create_issue", "list_issues", "create_issue"])
        self.assertFalse(self.needs_live_check())

        echoed = check(read_args={"echo_credential": True})
        self.assertEqual(echoed["steps"][1]["status"], "fail")
        self.assertEqual(echoed["steps"][3]["status"], "pass")

        self.missing_tools.update(("list_issues", "create_issue"))
        calls = list(self.traffic)
        missing = check()
        self.assertEqual([item["status"] for item in missing["steps"]], ["pass", "fail", "fail", "pass"])
        for item in missing["steps"][1:3]:
            self.assertIn("missing", item["evidence"])
        self.assertEqual(calls, self.traffic)
        self.assertEqual(json.loads(self.request("/api/mcpxy")[1])["latest"], missing)

        self.missing_tools.clear()
        for base in ("https://other-proxy.example.invalid", "https://proxy.example.invalid"):
            self.assertEqual(self.mcpxy_post("pair", base_url=base, upstream="github",
                                             store="proxy-env", secret="CANARY")[0], 200)
            self.assertTrue(self.needs_live_check())

    def test_authenticated_dispatch_and_guest_protocol(self):
        with patch.dict(os.environ, {"WYRIT_PAIRING_CANARY": "incorrect"}):
            with configured_host(load_config(self.path)) as rejected:
                self.assertEqual(rejected.health["proxy"].status, "down")
                self.assertEqual(rejected.ids, ())
        with configured_host(self.config) as host:
            ids, dispatch = host.bind_run()
            audit = []
            protocol = InvocationProtocol(
                "test", RunAuthorization("test", ids), dispatch=dispatch,
                deadline=time.monotonic() + 5, audit=audit,
            )
            replies = [
                protocol.respond({"run_id": "test", "call_id": index,
                                  "capability": "github." + tool, "args": args})
                for index, (tool, args) in enumerate([
                    ("list_issues", {}), ("create_issue", {}),
                    ("list_issues", {"echo_credential": True}),
                    ("create_issue", {"rpc_failure": True}),
                ], 1)
            ]
        self.assertEqual(replies[0]["result"], {"issues": [42]})
        self.assertEqual((replies[1]["code"], replies[1]["reason"]), ("DENIED", "WRITE_POLICY"))
        self.assertEqual(replies[2]["code"], "INVALID_RESULT")
        self.assertEqual(replies[3]["code"], "OUTCOME_UNKNOWN")
        self.assertEqual([row["outcome"] for row in audit],
                         ["SUCCEEDED", "DENIED", "UNKNOWN", "UNKNOWN"])
        self.assertNotIn(self.secret, json.dumps([replies, audit, self.traffic]))
        self.assertEqual(self.traffic, [
            ("wyrit-test-client", "github", name)
            for name in ("list_issues", "create_issue", "list_issues", "create_issue")
        ])

    def test_proxy_refusals_are_denials_with_reasons(self):
        cases = [
            ((-32003, "policy_blocked:write_denied"), "WRITE_POLICY", "WRITE_POLICY"),
            ((-32003, "policy_blocked:tool_denied"), "TOOL_POLICY", "NOT_AUTHORIZED"),
            ((-32003, "policy_blocked:method_denied"), "METHOD_POLICY", "NOT_AUTHORIZED"),
            ((-32003, "policy_blocked:size_exceeded"), "SIZE_LIMIT", "NOT_AUTHORIZED"),
            ((-32003, "policy_blocked:plan_cap_exceeded"), "PLAN_CAP", "NOT_AUTHORIZED"),
            ((-32003, "policy_blocked:redaction_not_configured"), "REDACTION_REQUIRED", "NOT_AUTHORIZED"),
            ((-32003, "policy_blocked:policy_resolver_error"), "POLICY_UNAVAILABLE", "NOT_AUTHORIZED"),
            ((-32003, "token_mapping_not_found"), "CREDENTIAL_MAPPING", "NOT_AUTHORIZED"),
            ((-32004, "upstream_not_authorized:github"), "UPSTREAM_NOT_AUTHORIZED", "NOT_AUTHORIZED"),
            # Near misses and other proxy errors keep the cautious outcome.
            ((-32000, "policy_blocked:write_denied"), None, None),
            ((-32003, "policy_blocked:write_denied extra"), None, None),
            ((-32003, "policy_blocked:something_new"), None, None),
            ((-32004, "upstream_not_authorized:"), None, None),
            ((-32001, "upstream_unavailable"), None, None),
            ((-32002, "proxy_overloaded"), None, None),
        ]
        with configured_host(self.config) as host:
            ids, dispatch = host.bind_run()
            audit = []
            protocol = InvocationProtocol(
                "test", RunAuthorization("test", ids), dispatch=dispatch,
                deadline=time.monotonic() + 5, audit=audit,
            )
            replies = [
                protocol.respond({"run_id": "test", "call_id": index, "capability": "github.create_issue",
                                  "args": {"refusal": list(refusal)}})
                for index, (refusal, _, _) in enumerate(cases, 1)
            ]
        for (refusal, audit_reason, guest_reason), reply, row in zip(cases, replies, audit):
            with self.subTest(refusal=refusal):
                if audit_reason is None:
                    self.assertEqual(reply["code"], "OUTCOME_UNKNOWN")
                    self.assertEqual(row["outcome"], "UNKNOWN")
                    self.assertNotIn("reason", row)
                else:
                    self.assertEqual((reply["code"], reply["reason"]), ("DENIED", guest_reason))
                    self.assertEqual((row["outcome"], row["reason"]), ("DENIED", audit_reason))
        self.assertNotIn(self.secret, json.dumps([replies, audit]))

    def test_native_guest_and_ledger(self):
        require_native(self)

        async def execute(server):
            async with create_connected_server_and_client_session(server._mcp_server) as client:
                return await client.call_tool("execute", {"source": """
                    const read = await tools.call("github.list_issues", {});
                    const errors = [];
                    try { await tools.call("github.create_issue", {}); }
                    catch (error) { errors.push(error.message); }
                    try { await tools.call("github.list_issues", {echo_credential: true}); }
                    catch (error) { errors.push(error.message); }
                    return {read, errors, processType: typeof process};
                """})

        with configured_host(self.config) as host:
            reply = run(execute, create_server(host))
        self.assertFalse(reply.isError)
        result = getattr(reply, "structuredContent", None) or json.loads(reply.content[0].text)
        self.assertEqual(result["status"], "SUCCESS")
        self.assertEqual(result["value"], {
            "read": {"issues": [42]}, "processType": "undefined",
            "errors": ["Capability call denied", "Invalid capability response"],
        })
        self.assertEqual([action["status"] for action in result["actions"]],
                         ["SUCCEEDED", "DENIED", "UNKNOWN"])
        self.assertEqual(result["unknown_calls"], [3])
        ledger = self.ledger.read_text(encoding="utf-8")
        self.assertEqual(json.loads(ledger)["actions"][1]["reason"], "WRITE_POLICY")
        self.assertNotIn(self.secret, json.dumps(result))
        self.assertNotIn(self.secret, ledger)
