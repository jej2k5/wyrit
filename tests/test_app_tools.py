from contextlib import redirect_stdout
from hashlib import sha256
from http.client import HTTPResponse
from io import StringIO
import json
import os
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import Mock, patch

import anyio
from anyio.from_thread import start_blocking_portal
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import Implementation

from native_support import _unsupported_reason
from src.wyrit.app_tools import (APP_REPORT_RETENTION, app_config_revision, app_inventories, import_app_tools,
                                 publish_app_inventory, select_app)
from src.wyrit.capture import contains_credential
from src.wyrit.cli import main as cli
from src.wyrit.configured_host import ConfiguredHost, configured_host
from src.wyrit.console.configuration import Configuration
from src.wyrit.console.__main__ import ConsoleServer
from src.wyrit.host_config import _names_credential, load_config
from src.wyrit.invocation import CallError
from src.wyrit.mcp_server import create_server
from src.wyrit.worklet_skills import skill_text
from test_console import MemorySocket
from test_live_sessions import FIXTURE


class CredentialNameTests(unittest.TestCase):
    def test_key_parts_and_suffixes(self):
        for key in (
            "GITHUB_PAT", "GH_TOKEN", "API_KEY", "APIKEY", "apiKey", "client_secret",
            "CLIENTSECRET", "DB_PASSWORD", "PGPASS", "MYSQL_PWD", "AUTH",
            "AWS_SECRET_ACCESS_KEY", "SERVICE_CREDENTIALS", "GHTOKEN", "APP_PASS",
            "service-auth", "service.pwd", "service passwd", "servicePatValue",
        ):
            with self.subTest(key=key):
                self.assertTrue(_names_credential(key))
        for key in (
            "PYTHONPATH", "ALLOWED_PATHS", "PATH", "AUTHOR", "AUTHORITY_URL",
            "KEYBOARD_LAYOUT", "MONKEY", "PASSAGE_DIR", "NODE_ENV", "AWS_REGION",
            "API_BASE_URL", "COMPASS", "APPWD",
        ):
            with self.subTest(key=key):
                self.assertFalse(_names_credential(key))


class AppToolsTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.config = self.home / "wyrit.toml"
        self.config.write_text('ledger_path = "runs.jsonl"\n')
        self.claude = self.home / "claude"
        self.codex = self.home / "codex"
        self.cwd = self.home / "project"
        for path in (self.claude, self.codex, self.cwd):
            path.mkdir()
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.home), "CODEX_HOME": str(self.codex),
            "CLAUDE_CONFIG_DIR": str(self.claude), "XDG_STATE_HOME": str(self.home),
        }))

    def write_json(self, path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))

    def load(self, app):
        return import_app_tools(load_config(self.config), app, self.cwd)

    def test_console_status_and_app_read_policy(self):
        fake_token = "ghp_" + "x" * 36
        fixture = self.home / "fake.py"
        fixture.write_text(FIXTURE.replace('"conflict", "unknown")', '"conflict", "unknown", "inspect", "list_items")'))
        app_path = self.claude / ".claude.json"
        self.write_json(app_path, {"mcpServers": {
            "rea": {"command": sys.executable, "args": ["-c", "import time; time.sleep(60)"]},
            "debate-relay": {"command": sys.executable, "args": [
                str(fixture), str(self.home / "pid"), str(self.home / "calls"),
            ]},
            "buildctl-discover": {"command": sys.executable, "args": [
                "-c", "import sys; print('failed ' + 'ghp_' + 'x' * 36, file=sys.stderr); sys.exit(23)",
            ]},
        }})
        original_app = app_path.read_bytes()
        console_host = self.enterContext(configured_host(self.config))
        with patch.object(ConsoleServer, "server_bind"), patch.object(ConsoleServer, "server_activate"):
            server = self.enterContext(ConsoleServer(self.config, console_host, 4790))
        server.server_port = 4790

        def request(path, payload=None):
            method = "POST" if payload else "GET"
            headers = [f"{method} {path} HTTP/1.1", "Host: 127.0.0.1:4790"]
            body = json.dumps(payload).encode() if payload else b""
            if body:
                headers.extend(("Content-Type: application/json", f"X-Wyrit-Token: {server.change_token}",
                                f"Content-Length: {len(body)}"))
            wire = "\r\n".join([*headers, "", ""]).encode() + body
            socket = MemorySocket(wire)
            server.finish_request(socket, ("127.0.0.1", 60000))
            response = HTTPResponse(MemorySocket(socket.output.getvalue()))
            response.begin()
            return response

        def get(path):
            with request(path) as reply:
                body = reply.read().decode()
                self.assertEqual(reply.status, 200, body)
                self.assertNotIn(fake_token, body)
                return json.loads(body)

        def report(command):
            with (redirect_stdout(StringIO()) as output,
                  patch("src.wyrit.cli.node_checks", return_value=[]),
                  patch("src.wyrit.cli.http.client.HTTPConnection") as connection):
                connection.return_value.getresponse.side_effect = lambda: request("/api/cli-status")
                cli([command, "--config", str(self.config), "--port", "4790"])
            result = output.getvalue()
            self.assertNotIn(fake_token, result)
            return result

        state = get("/api/state")
        self.assertEqual({row["health"] for row in state["app_servers"]}, {"not_used"})
        self.assertIn("rea from Claude Code: not used yet", report("status"))
        self.assertEqual(get("/api/overview")["headlines"]["not_used"], 3)

        app_host = self.enterContext(configured_host(self.config))
        app_host.app_context = (self.config, "claude-code", self.cwd, None)
        app_host.reload(self.config)
        deadline = time.monotonic() + 8
        while True:
            state = get("/api/state")
            rows = {row["name"]: row for row in state["app_servers"]}
            if all(row["reason"] for row in (rows["rea"], rows["buildctl-discover"])):
                break
            self.assertLess(time.monotonic(), deadline, rows)
            time.sleep(0.03)
        self.assertIn("timed out after 5 seconds", rows["rea"]["reason"])
        self.assertEqual(rows["buildctl-discover"]["reason"], "Server exited with code 23. Stderr was redacted")
        self.assertEqual(rows["debate-relay"]["health"], "connected")
        overview = get("/api/overview")
        self.assertEqual(overview["headlines"]["connected"], 1)
        self.assertEqual(overview["headlines"]["exposed"], 6)
        self.assertEqual(overview["headlines"]["total"], 3)
        output = report("status")
        self.assertIn("3 servers: 0 in wyrit.toml, 3 from Claude Code", output)
        self.assertIn("debate-relay from Claude Code: connected", output)
        self.assertIn("rea from Claude Code:", output)
        self.assertIn("Server exited with code 23. Stderr was redacted", output)
        self.assertIn("Check whether the server answers MCP initialization", report("doctor"))

        def call(tool):
            return app_host.dispatch(f"debate-relay.{tool}", {}, deadline=time.monotonic() + 3)

        self.assertIn("pid", call("original"))
        for tool in ("unknown", "change", "conflict"):
            with self.assertRaises(CallError) as failure:
                call(tool)
            self.assertEqual(failure.exception.code, "DENIED")
        with request("/api/config", {"action": "app_tools_read", "name": "debate-relay",
                                     "source": "Claude Code", "tools": ["unknown"],
                                     "revision": state["revision"]}) as reply:
            self.assertEqual(reply.status, 200, reply.read())
        self.assertEqual(app_path.read_bytes(), original_app)
        self.assertEqual(tomllib.loads(self.config.read_text()), {
            "ledger_path": "runs.jsonl",
            "app_tools": {"policy": {"debate-relay": {"tools": {"unknown": {"classification": "read"}}}}},
        })
        with request("/api/config", {"action": "app_tools_read", "name": "debate-relay",
                                     "source": "Claude Code", "tools": ["inspect", "list_items"],
                                     "revision": get("/api/state")["revision"]}) as reply:
            self.assertEqual(reply.status, 200, reply.read())
        self.assertEqual(app_path.read_bytes(), original_app)
        app_host.reload(self.config)
        while "debate-relay.unknown" not in app_host.ids:
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.03)
        for name in ("unknown", "inspect", "list_items"):
            self.assertIn("pid", call(name))
        with self.assertRaises(CallError) as failure:
            call("change")
        self.assertEqual(failure.exception.code, "DENIED")
        with (patch("src.wyrit.app_tools.time") as clock,
              patch("src.wyrit.app_tools._process_exists", return_value=True)):
            clock.time.return_value = 1_700_000_000
            app_host.close()
            rows = get("/api/state")["app_servers"]
            self.assertEqual(len(rows), 3)
            self.assertTrue(all(row["health"] == "not_running" and row["last_seen"] == 1_700_000_000
                                and not row["tools"] for row in rows))
            overview = get("/api/overview")
            self.assertEqual(overview["headlines"]["connected"], 0)
            self.assertEqual(overview["headlines"]["exposed"], 0)
            self.assertEqual(overview["headlines"]["not_running"], 3)
            self.assertEqual(overview["servers"][0]["last_seen"], 1_700_000_000)
            for command in ("status", "doctor"):
                output = report(command)
                self.assertIn("3 not running.", output)
                self.assertIn("debate-relay from Claude Code: not running (last seen 2023-11-14 22:13:20 UTC)",
                              output)
                self.assertNotIn("1 connected", output)
        self.write_json(app_path, {"mcpServers": {"rea": {"command": sys.executable}}})
        state = get("/api/state")
        self.assertEqual([(row["name"], row["health"]) for row in state["app_servers"]], [("rea", "not_used")])
        self.assertEqual({(row["server"], row["tool"], row["classification"])
                          for row in state["unused_app_policy"]},
                         {("debate-relay", name, "read") for name in ("unknown", "inspect", "list_items")})
        for path in self.home.rglob("*"):
            if path.is_file():
                self.assertNotIn(fake_token.encode(), path.read_bytes(), str(path))

    @patch("src.wyrit.app_tools._process_exists")
    @patch("src.wyrit.app_tools.time")
    def test_app_inventory_liveness_across_hosts(self, clock, process_exists):
        config = load_config(self.config)
        revision = app_config_revision(self.config, "cursor", self.cwd)[1:]
        row = {"name": "peer", "source": "Cursor", "health": "connected", "reason": None,
               "tools": [{"name": "read"}], "exposed": 1}
        lines = ["Using 1 servers from Cursor. Skipped 1.", "other. Disabled in the app."]
        alive = {101, 202}
        process_exists.side_effect = alive.__contains__

        def publish(host_id, pid, heartbeat, *, stopped=False):
            clock.time.return_value = heartbeat
            with patch("src.wyrit.app_tools.os.getpid", return_value=pid):
                publish_app_inventory(self.config, config.ledger_path, "cursor", self.cwd,
                                      revision, lines, [row], host_id=host_id, stopped=stopped)

        def read(now):
            clock.time.return_value = now
            inventory, = app_inventories(self.config, config)
            self.assertEqual(inventory["report"], lines)
            server, = inventory["servers"]
            return server

        publish("first", 101, 100)
        self.assertEqual(read(145), row)
        self.assertEqual(read(146)["health"], "not_running")
        self.assertEqual(read(146)["last_seen"], 100)
        publish("second", 202, 110)
        alive.remove(202)
        self.assertEqual(read(111), row)
        alive.add(202)
        publish("first", 101, 120, stopped=True)
        self.assertEqual(read(121), row)
        alive.remove(202)
        stopped = read(121)
        self.assertEqual(stopped["health"], "not_running")
        self.assertEqual(stopped["last_seen"], 120)
        self.assertEqual(stopped["exposed"], 0)
        self.assertEqual(stopped["tools"], [])

    @patch("src.wyrit.app_tools.time")
    @patch("src.wyrit.app_tools._process_exists", side_effect={101, 202}.__contains__)
    def test_old_reports_are_pruned_on_shutdown_and_read(self, process_exists, clock):
        config = load_config(self.config)
        now = APP_REPORT_RETENTION + 200

        def publish(app, host_id, heartbeat, pid=101, stopped=False):
            clock.time.return_value = heartbeat
            revision = app_config_revision(self.config, app, self.cwd)[1:]
            with patch("src.wyrit.app_tools.os.getpid", return_value=pid):
                publish_app_inventory(self.config, config.ledger_path, app, self.cwd,
                                      revision, [host_id], [], host_id=host_id, stopped=stopped)

        def reports():
            return {path.name.split(".")[-2] for path in self.home.glob("*.app-tools.*.json")}

        publish("cursor", "old-stopped", 100, stopped=True)
        publish("cursor", "crashed", 110, pid=303)
        publish("cursor", "live", now - 3)
        publish("cursor", "other-live", now - 2, pid=202)
        publish("cursor", "shutdown", now, stopped=True)
        self.assertEqual(reports(), {"live", "other-live", "shutdown"})

        publish("codex", "expired", 100)
        publish("codex", "newest-expired", 110, pid=202)
        clock.time.return_value = now
        self.assertIn({"report": ["newest-expired"], "servers": []}, app_inventories(self.config, config))
        self.assertEqual(reports(), {"live", "other-live", "shutdown", "newest-expired"})

    @patch("src.wyrit.app_tools.time")
    def test_app_inventory_heartbeat_task(self, clock):
        portal = Mock()
        host = ConfiguredHost(portal)
        host.app_context = (self.config, "cursor", self.cwd, None)
        clock.time.return_value = 100
        host.reload(self.config)
        portal.start_task_soon.assert_called_once_with(host._heartbeat_app_inventory)
        report, = self.home.glob("runs.jsonl.*.app-tools.*.json")
        self.assertEqual(json.loads(report.read_text())["heartbeat"], 100)

        async def advance(seconds):
            self.assertEqual(seconds, 15)
            clock.time.return_value += seconds
            if clock.time.return_value == 130:
                self.assertEqual(json.loads(report.read_text())["heartbeat"], 115)
                host.close()

        with patch("anyio.sleep", side_effect=advance):
            anyio.run(host._heartbeat_app_inventory)
        portal.start_task_soon.return_value.cancel.assert_called_once()
        stopped = json.loads(report.read_text())
        self.assertEqual(stopped["pid"], os.getpid())
        self.assertEqual(stopped["heartbeat"], 130)
        self.assertTrue(stopped["stopped"])

    def test_claude_scopes_skips_and_control(self):
        entry = {"command": "example"}
        self.write_json(self.claude / ".claude.json", {
            "mcpServers": {"user": entry, "disabled": entry, "wyrit": {"command": "/bin/wyrit"},
                           "login": {"url": "https://example.test/mcp"},
                           "sse": {"type": "sse"}, "bad": {"command": 1}},
            "projects": {str(self.cwd): {"mcpServers": {"local": entry}, "disabledMcpServers": ["disabled"],
                         "enabledMcpjsonServers": ["approved", "denied"], "disabledMcpjsonServers": ["denied"]}},
        })
        self.write_json(self.cwd / ".mcp.json", {"mcpServers": {
            "approved": entry, "denied": entry, "unknown": entry,
        }})
        config = self.load("claude-code")
        self.assertEqual({server.name for server in config.servers}, {"user", "local", "approved"})
        self.assertTrue(all(server.deny_writes for server in config.servers))
        self.assertEqual(config.app_tools_report[0], "Using 3 servers from Claude Code. Skipped 7.")
        for line in ("disabled. Disabled", "denied. Disabled", "unknown. Not approved", "wyrit. This entry starts",
                     "login. This server signs in", "sse. Wyrit does not support", "bad. Invalid"):
            self.assertTrue(any(row.startswith(line) for row in config.app_tools_report), line)
        self.config.write_text('''
[app_tools]
exclude = ["local"]
[servers.user]
namespace = "native"
transport = "stdio"
command = "native"
expose = "all"
''')
        config = self.load("claude-code")
        self.assertEqual({server.name for server in config.servers}, {"user", "approved"})
        self.assertEqual(config.servers[0].command, "native")
        self.assertIn("user. wyrit.toml has a server with this name.", config.app_tools_report)
        self.assertIn("local. Excluded in wyrit.toml.", config.app_tools_report)
        self.config.write_text("[app_tools]\nenabled = false\n")
        self.assertFalse(self.load("claude-code").servers)

    def test_codex_desktop_and_cursor(self):
        self.enterContext(patch.dict(os.environ, {
            "PHASE43_HEADER": "test-value", "PHASE43_EXTRA_HEADER": "extra-value",
        }))
        (self.codex / "config.toml").write_text(f'''
[mcp_servers.example]
command = "example"
[mcp_servers.off]
enabled = false
command = "example"
[mcp_servers.node_repl]
command = "{self.codex}/plugins/node_repl"
[mcp_servers.codex_app]
command = "/Applications/ChatGPT.app/Contents/codex_app"
[mcp_servers.remote]
url = "https://example.test/mcp"
bearer_token_env_var = "PHASE43_HEADER"
http_headers = {{ "X-Test" = "prefix-${{PHASE43_HEADER}}" }}
env_http_headers = {{ "X-Extra" = "PHASE43_EXTRA_HEADER" }}
''')
        config = self.load("codex")
        self.assertEqual([server.name for server in config.servers], ["example", "remote"])
        self.assertEqual(dict(config.servers[1].headers)["Authorization"], "Bearer test-value")
        self.assertEqual(dict(config.servers[1].headers)["X-Test"], "prefix-test-value")
        self.assertEqual(dict(config.servers[1].headers)["X-Extra"], "extra-value")
        self.assertEqual(config.secrets, {"test-value", "Bearer test-value", "prefix-test-value", "extra-value"})
        self.assertIn("off. Disabled in the app.", config.app_tools_report)
        for name in ("node_repl", "codex_app"):
            self.assertIn(f"{name}. The app bundles this server.", config.app_tools_report)
        with patch("src.wyrit.app_tools.sys.platform", "darwin"):
            self.write_json(self.home / "Library/Application Support/Claude/claude_desktop_config.json",
                            {"mcpServers": {"desktop": {"command": "example"}}})
            self.assertEqual(self.load("claude-desktop").servers[0].source, "Claude Desktop")
        self.write_json(self.home / ".cursor/mcp.json", {"mcpServers": {"cursor": {"command": "example"}}})
        self.assertEqual(self.load("cursor").servers[0].source, "Cursor")

    def connect(self, explicit, client):
        host = self.enterContext(configured_host(self.config))
        server = create_server(host, config_path=self.config, tools_from=explicit)
        portal = self.enterContext(start_blocking_portal())
        session = self.enterContext(portal.wrap_async_context_manager(
            create_connected_server_and_client_session(server._mcp_server,
                client_info=Implementation(name=client, version="1"), raise_exceptions=True)
        ))
        portal.call(session.list_tools)
        return host, portal, session

    def test_handshake_fallback_and_prompt(self):
        for client, app in (("claude-code", "claude-code"), ("codex-mcp-client", "codex"), ("other", None)):
            with self.subTest(client=client), configured_host(self.config) as host, start_blocking_portal() as portal:
                server = create_server(host, config_path=self.config)
                with portal.wrap_async_context_manager(create_connected_server_and_client_session(
                        server._mcp_server, client_info=Implementation(name=client, version="1"))) as session:
                    portal.call(session.list_tools)
                    self.assertEqual(host.app_context[1], app)
                    self.assertEqual(bool(host.app_tools_notice), app is None)
                    prompt = portal.call(session.get_prompt, "use_wyrit")
                    skill = skill_text("use-wyrit")
                    self.assertEqual(prompt.messages[0].content.text, skill)
                    front_matter = dict(line.split(": ", 1) for line in skill.split("---")[1].strip().splitlines())
                    self.assertEqual(front_matter, {
                        "name": "use-wyrit",
                        "description": "Use when a job needs more than a few tool calls, loops over a list, or combines tools from more than one server.",
                    })
        self.assertEqual(select_app(None, "cursor")[0], None)

    def test_stdio_secret_reload_console_and_status(self):
        secret = "pat test value " + str(731942)
        self.assertFalse(contains_credential(secret))
        patterned_secret = "ghp_" + "y" * 36
        numeric_secret = str(987654321)
        custom_secret = "internal-" + "region-42"
        workdir = str(self.home / ("reports-" + "daily-" * 10))
        Path(workdir).mkdir()
        base_url = "https://example.test/reports/" + "daily/" * 10
        self.enterContext(patch.dict(os.environ, {
            "PHASE43_BASE_URL": base_url, "PHASE44_PAT": secret,
            "PHASE44_PATTERNED_VALUE": patterned_secret,
            "PHASE44_NUMERIC_VALUE": numeric_secret, "PHASE44_REGION": custom_secret,
        }))
        with self.config.open("a") as stream:
            stream.write('[app_tools]\nsecret_keys = ["REGION"]\n')
        script = self.home / "fake_server.py"
        script.write_text('''
import hashlib
import os
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

server = FastMCP("fixture")
read = ToolAnnotations(readOnlyHint=True)

@server.tool(annotations=read)
def fingerprint() -> str:
    return hashlib.sha256(os.environ["GITHUB_PAT"].encode()).hexdigest()

@server.tool(annotations=read)
def pat_value() -> str:
    return os.environ["GITHUB_PAT"]

@server.tool(annotations=read)
def echo() -> str:
    return os.environ["VALUE"]

@server.tool(annotations=read)
def numeric_value() -> str:
    return os.environ["service_token"]

@server.tool(annotations=read)
def custom_value() -> str:
    return os.environ["REGION"]

@server.tool(annotations=read, description=os.environ["ALLOWED_PATHS"])
def configuration() -> list[str]:
    return [os.environ["ALLOWED_PATHS"], os.environ["BASE_URL"]]

@server.tool()
def update() -> str:
    return "updated"

server.run()
''')
        app_config = self.home / ".cursor/mcp.json"
        entry = {"command": sys.executable, "args": [str(script)], "env": {
            "GITHUB_PAT": "${PHASE44_PAT}", "VALUE": "${PHASE44_PATTERNED_VALUE}",
            "service_token": "${PHASE44_NUMERIC_VALUE}", "REGION": "${PHASE44_REGION}",
            "ALLOWED_PATHS": workdir, "BASE_URL": "${PHASE43_BASE_URL}",
        }}
        self.write_json(app_config, {"mcpServers": {"fixture": entry}})
        self.assertEqual(self.load("cursor").secrets, {secret, patterned_secret, numeric_secret, custom_secret})
        host, portal, session = self.connect("cursor", "claude-code")
        self.assertEqual(host.app_context[1], "cursor")
        self.assertIn("identified itself as Claude Code", host.app_tools_notice)
        def execute(source):
            result = portal.call(session.call_tool, "execute", {"source": source})
            self.assertFalse(result.isError)
            return getattr(result, "structuredContent", None) or json.loads(result.content[0].text)
        fingerprint = sha256(secret.encode()).hexdigest()
        actual = host.dispatch("fixture.fingerprint", {}, deadline=time.monotonic() + 5)
        self.assertIn(fingerprint, json.dumps(actual))
        for tool, code in [("echo", "INVALID_RESULT"), ("pat_value", "INVALID_RESULT"),
                           ("numeric_value", "INVALID_RESULT"),
                           ("custom_value", "INVALID_RESULT"), ("update", "DENIED")]:
            with self.assertRaises(CallError) as error:
                host.dispatch(f"fixture.{tool}", {}, deadline=time.monotonic() + 5)
            self.assertEqual(error.exception.code, code)
        actual = host.dispatch("fixture.configuration", {}, deadline=time.monotonic() + 5)
        for value in (workdir, base_url):
            self.assertIn(value, json.dumps(actual))
        descriptions = {tool.id: tool.description for tool in host.inventory()["fixture"][1]}
        self.assertEqual(descriptions["fixture.configuration"], workdir)
        configuration_source = f"return {json.dumps([workdir, base_url])};"
        self.assertFalse(contains_credential(configuration_source))
        result = execute('return await tools.call("fixture.fingerprint", {});')
        self.assertNotIn(secret, json.dumps(result))
        if not _unsupported_reason():
            self.assertIn(fingerprint, json.dumps(result))
            self.assertEqual(execute(configuration_source)["value"], [workdir, base_url])
            echoed = execute('try { await tools.call("fixture.echo", {}); } catch (error) { return error.code; }')
            self.assertEqual(echoed["value"], "INVALID_RESULT")
            denied = execute('try { await tools.call("fixture.update", {}); } catch (error) { return error.reason; }')
            self.assertEqual(denied["value"], "WRITE_POLICY")
        else:
            self.assertEqual(result["status"], "FAILED")
        self.write_json(app_config, {"mcpServers": {"fixture": entry, "second": entry}})
        portal.call(session.list_tools)
        self.assertIn("second", host.health)
        inventories = app_inventories(self.config, load_config(self.config))
        self.assertIn("Using 2 servers from Cursor. Skipped 0.", inventories[0]["report"])
        configuration = Configuration(self.config, host, "local")
        self.addCleanup(configuration.credentials.close)
        state = configuration.state()
        self.assertEqual(state["app_servers"][0]["source"], "Cursor")
        self.assertEqual({tool["name"] for tool in state["app_servers"][0]["tools"]},
                         {"echo", "fingerprint", "update", "numeric_value", "custom_value",
                          "configuration", "pat_value"})
        self.assertNotIn(secret, json.dumps(state))
        with redirect_stdout(StringIO()) as output, patch("src.wyrit.cli.console_check", return_value=None):
            self.assertEqual(cli(["status", "--config", str(self.config)]), 0)
        self.assertIn("Using 2 servers from Cursor. Skipped 0.", output.getvalue())
        self.assertNotIn(secret, output.getvalue())
        self.assertIn(host.app_tools_notice, (self.home / "runs.jsonl").read_text())
        for path in self.home.rglob("*"):
            if path.is_file():
                saved = path.read_bytes()
                for value in (secret, patterned_secret, numeric_secret, custom_secret):
                    self.assertNotIn(value.encode(), saved, str(path))
