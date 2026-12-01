"""Exercise console HTTP handling in memory and discovery with a local stdio peer."""

from contextlib import redirect_stderr
from datetime import datetime
from hashlib import sha256
from http.client import HTTPResponse
from io import BytesIO, StringIO
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from src.wyrit.recordings import Recordings, draft
from src.wyrit.capture import DEFAULT_SOURCE_SECONDS, CaptureStore, sidecar
from src.wyrit.configured_host import configured_host
from src.wyrit.console.__main__ import ConsoleServer, config_identity
from src.wyrit.credentials import Reference, fingerprint
from src.wyrit.demo import seed_demo
from src.wyrit.host_config import load_config
from src.wyrit.ledger import append_record, open_ledger, read_ledger
from src.wyrit.worklets import Worklets

from app_settings_support import isolate_app_settings

from test_credentials import MemoryStore
from test_live_sessions import FIXTURE


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        isolate_app_settings(self)
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.directory / "wyrit.toml"
        self.path.write_text("# Operator comment\n[servers]\n", encoding="utf-8")
        self.host = self.enterContext(configured_host(self.path))
        with patch.object(ConsoleServer, "server_bind"), patch.object(ConsoleServer, "server_activate"):
            self.server = self.enterContext(ConsoleServer(self.path, self.host, 4790))
        self.assertEqual(self.server.server_address, ("127.0.0.1", 4790))
        self.server.server_port = 4790

    def request(self, path, payload=None, *, host=None, token=None, method=None, origin=None, location=None):
        method = method or ("POST" if payload is not None else "GET")
        headers = [f"{method} {path} HTTP/1.1", f"Host: {host or '127.0.0.1:4790'}"]
        if token is not None:
            headers.append(f"X-Wyrit-Token: {token}")
        if origin is not None:
            headers.append(f"Origin: {origin}")
        body = json.dumps(payload).encode() if payload is not None else b""
        if body:
            headers.extend(("Content-Type: application/json", f"Content-Length: {len(body)}"))
        wire = "\r\n".join([*headers, "", ""]).encode() + body
        socket = MemorySocket(wire)
        self.server.finish_request(socket, ("127.0.0.1", 60000))
        with HTTPResponse(MemorySocket(socket.output.getvalue())) as response:
            response.begin()
            content = response.read()
            cache = response.getheader("Cache-Control")
            if path == "/assets/jetbrains-mono-latin.woff2":
                self.assertRegex(cache, r"\bmax-age=[1-9]\d*\b")
            else:
                self.assertEqual(cache, "no-store")
            csp = response.getheader("Content-Security-Policy")
            self.assertIn("default-src 'none'", csp)
            self.assertIn("font-src 'self'", csp)
            self.assertIn("connect-src 'self'", csp)
            self.assertIn("script-src 'nonce-", csp)
            self.assertIn("style-src 'nonce-", csp)
            if response.getheader("Content-Type").startswith("application/json"):
                self.assertNotIn(self.server.change_token.encode(), content)
            if location is not None:
                self.assertEqual(response.getheader("Location"), location)
            return response.status, content, csp

    def change(self, action, **payload):
        return self.request("/api/config", {"action": action, **payload}, token=self.server.change_token)

    def test_host_headers_and_change_token(self):
        for host in ("example.org", "localhost", "127.0.0.1:1"):
            self.assertEqual(self.request("/", host=host)[0], 403)
        self.assertEqual(self.request("/api/config", {"action": "reload"}, host="example.org",
                                      token=self.server.change_token)[0], 403)
        self.assertEqual(self.request("/", host="example.org", method="PUT")[0], 403)
        for token in (None, "incorrect"):
            self.assertEqual(self.request("/api/config", {"action": "reload"}, token=token)[0], 403)
        self.assertEqual(self.change("reload")[0], 200)

    def test_pages_and_font(self):
        pages = (("/", "overview"), ("/servers", "servers"), ("/credentials", "credentials"),
                 ("/mcpxy", "mcpxy"), ("/capabilities", "capabilities"), ("/policy", "policy"),
                 ("/worklets", "worklets"), ("/runs", "monitor"), ("/monitor", "monitor"))
        status, favicon, csp = self.request("/assets/favicon.svg")
        self.assertEqual(status, 200)
        self.assertIn(b"{w}", favicon)
        self.assertIn("img-src 'self'", csp)
        for path, page in pages:
            status, content, csp = self.request(path)
            self.assertEqual(status, 200)
            self.assertIn(f'<body data-page="{page}">'.encode(), content)
            self.assertIn(self.server.change_token.encode(), content)
            nonce = re.search(r"script-src 'nonce-([^']+)'", csp)[1]
            self.assertEqual(content.count(f'nonce="{nonce}"'.encode()), 2)
        rail = re.search(rb'<nav aria-label="Console">(.*?)</nav>', self.request("/")[1], re.S)[1]
        self.assertEqual(re.findall(rb'href="([^"]+)"', rail),
                         [b"/", b"/servers", b"/credentials", b"/capabilities",
                          b"/worklets", b"/runs", b"/mcpxy"])
        self.assertTrue(self.request("/assets/jetbrains-mono-latin.woff2")[1].startswith(b"wOF2"))
        self.assertEqual(self.request("/missing")[0], 404)

    def test_credentials_inventory_actions_and_redaction(self):
        self.path.write_text("""
ledger_path = "runs.jsonl"
[credentials]
default = "desktop"
[credentials.stores.desktop]
type = "keychain"
[credentials.stores.service]
type = "env"
prefix = "WY_PAGE_"
[credentials.stores.files]
type = "file"
path = "missing-directory"
[servers.gateway]
namespace = "gateway"
transport = "http"
url = "https://gateway.invalid/mcp"
expose = "all"
[servers.gateway.headers]
Authorization = { env = "WY_PAGE_LEGACY", prefix = "Bearer " }
X-Service = { secret = "service", store = "service" }
X-Desktop = { secret = "current" }
""")
        legacy, current, rotated, service = ("ghp_" + letter * 36 for letter in "abcd")
        values = [legacy, current, rotated, service]
        desktop = MemoryStore({"current": current})
        self.enterContext(patch.dict(os.environ, WY_PAGE_LEGACY=legacy, WY_PAGE_SERVICE=service))
        self.enterContext(patch("src.wyrit.credentials._desktop", return_value=desktop))
        logger = logging.getLogger("wyrit.tests.credential_page")

        def fail_connection(resolved):
            logger.warning("Rejected headers %s", resolved.headers)
            raise RuntimeError(str(resolved.headers))

        self.enterContext(patch("src.wyrit.configured_host._session", side_effect=fail_connection))
        origin = "http://127.0.0.1:4790"
        path = "/api/credentials"

        def decode(response, status=200):
            code, body, _ = response
            for value in values:
                self.assertNotIn(value.encode(), body)
            self.assertEqual(code, status, body)
            return json.loads(body)

        inventory = decode(self.request(path))
        revision = inventory["revision"]

        def change(action, status=200, **payload):
            return decode(self.request(path, {"action": action, "revision": revision, **payload},
                                       token=self.server.change_token, origin=origin), status)

        stores = {store["alias"]: store for store in inventory["stores"]}
        self.assertTrue(stores["desktop"]["writable"])
        self.assertFalse(stores["service"]["writable"])
        self.assertEqual(stores["service"]["managed"], "the host environment")
        self.assertEqual(stores["files"]["reason"], "credential directory is unavailable")
        rows = {row["name"]: row for row in inventory["credentials"]}
        self.assertTrue(rows["WY_PAGE_LEGACY"]["present"])
        self.assertIsNone(rows["WY_PAGE_LEGACY"]["fingerprint"])
        self.assertEqual(rows["current"]["fingerprint"], fingerprint(current))
        self.assertEqual(rows["service"]["state"], "Never tested")
        self.assertEqual(decode(self.request("/api/state"))["servers"][0]["credentials"][1]["store"], "service")

        for forbidden in ("add", "rotate", "remove", "move"):
            result = change(forbidden, 400, store="service", name="service", value=rotated)
            self.assertIn("read-only", result["error"])
        for headers in ({"origin": "http://example.invalid", "token": self.server.change_token},
                        {"token": self.server.change_token}, {"origin": origin}):
            decode(self.request(path, {"action": "rotate", "value": rotated}, **headers), 403)
        result = change("remove", 400, store="desktop", name="current")
        self.assertIn("gateway", result["error"])
        self.assertEqual(desktop.values["current"], current)
        with patch.object(desktop, "set", side_effect=RuntimeError(rotated)):
            change("rotate", 400, store="desktop", name="current", value=rotated)
        with self.assertLogs(logger, level="WARNING") as logs:
            change("test", store=None, name="WY_PAGE_LEGACY")
            change("test", store="service", name="service")
            self.assertEqual(change("rotate", store="desktop", name="current",
                                    value=rotated)["fingerprint"], fingerprint(rotated))
            change("reload", store="service")
            result = change("move", store="desktop", name="imported", server="gateway", header="Authorization")
        self.assertIn("test failed", result["message"])
        self.assertEqual(desktop.values["imported"], legacy)
        self.assertEqual(desktop.values["current"], rotated)
        self.assertIn('Authorization = { secret = "imported", store = "desktop", prefix = "Bearer " }',
                      self.path.read_text())
        ref = dict(load_config(self.path).servers[0].headers)["Authorization"]
        self.assertEqual(ref, Reference("imported", "desktop", "Bearer "))
        for value in values:
            self.assertNotIn(value, "\n".join(logs.output))
            for file in self.directory.rglob("*"):
                if file.is_file():
                    self.assertNotIn(value.encode(), file.read_bytes())

        attention = decode(self.request("/api/overview"))["attention"]
        self.assertIn({"kind": "credential", "name": "imported", "store": "desktop",
                       "state": "Failed", "servers": ["gateway"]}, attention)
        refreshed = decode(self.request(path))
        revision = refreshed["revision"]
        imported = next(row for row in refreshed["credentials"] if row["name"] == "imported")
        self.assertEqual(imported["test"]["result"], "Failed")
        self.assertGreater(imported["test"]["time"], 0)
        self.assertEqual(change("add", store="desktop", name="spare", value=current)["fingerprint"],
                         fingerprint(current))
        change("remove", store="desktop", name="spare")
        self.assertNotIn("spare", desktop.values)

    def test_overview_projects_shared_ledgers_and_worklet_store(self):
        self.path.write_text(
            'worklets_path = "worklets"\nledger_path = "runs.jsonl"\n'
            '[servers.up]\nnamespace = "up"\nexpose = "all"\ntransport = "http"\nurl = "https://up.invalid/mcp"\n'
            '[servers.offline]\nnamespace = "offline"\nexpose = "all"\ntransport = "stdio"\ncommand = "offline-peer"\n'
            '[servers.disabled]\nnamespace = "disabled"\nexpose = "all"\ntransport = "stdio"\ncommand = "unused-peer"\nenabled = false\n',
            encoding="utf-8",
        )
        # The projection reads config from disk. Populate host records without launching peers.
        ledger_path = self.directory / "runs.jsonl"
        review_dir = self.directory / "worklets"
        review_dir.mkdir(exist_ok=True)
        worklet_store = Worklets(review_dir)
        worklet_store.propose("review-me", "Review this script", {"type": "object"},
                             "return args;", {}, set())
        now = datetime(2025, 1, 15, 12).timestamp()
        with open_ledger(sidecar(ledger_path, ".health.jsonl")) as ledger:
            for name, status, tools, host in (
                ("up", "connected", 4, self.host.monitor_id),
                ("offline", "connected", 2, self.host.monitor_id),
                ("offline", "down", 0, self.host.monitor_id),
                ("offline", "connected", 2, "another-host"),
                ("removed", "removed", 0, self.host.monitor_id),
            ):
                append_record(ledger, {"server": name, "host": host, "status": status,
                                       "capabilities": tools, "at": now - 60})
        denied = {"outcome": "DENIED", "reason": "WRITE_POLICY", "capability": "up.write"}
        with open_ledger(ledger_path) as ledger:
            for index, (offset, result, actions) in enumerate((
                (60, "SUCCESS", [denied, denied, {"outcome": "UNKNOWN", "capability": "up.read"}]),
                (90, "FAILED", []),
                (3600, "FAILED", []),
                (43200, "SUCCESS", []),
                (43201, "SUCCESS", [denied]),
                (50000, "SUCCESS", []),
                (-10, "FAILED", []),
            ), 1):
                ended = now - offset
                worklet = {"worklet": "review-me"} if index in (1, 2) else {}
                append_record(ledger, {"run_id": f"overview-run-{index}", **worklet,
                                       "outcome": result, "started_at": ended - 2,
                                       "ended_at": ended, "actions": actions})
        with (patch.object(self.host, "_ledger_path", ledger_path),
              patch.object(self.host, "_worklets", worklet_store),
              patch("src.wyrit.console.__main__.time.time", return_value=now)):
            status, response, _ = self.request("/api/overview")
            for query, expected in (
                ("scope=connected", ["r1", "r5"]),
                ("scope=review", ["r1", "r2"]),
                ("period=today", ["r1", "r2", "r3", "r4"]),
                ("period=today&outcome=SUCCESS", ["r1", "r4"]),
                ("period=today&outcome=run%3ASUCCESS", ["r1", "r4"]),
                ("period=today&outcome=call%3AUNKNOWN", ["r1"]),
                ("period=today&outcome=WRITE_DENIED", ["r1"]),
                ("period=hour&outcome=FAILED", ["r2"]),
                ("period=hour&outcome=UNKNOWN", ["r1"]),
                ("worklet=review-me", ["r1", "r2"]),
                ("q=overview-run-1", ["r1"]),
            ):
                with self.subTest(query=query):
                    status_code, body, _ = self.request("/api/monitor?" + query)
                    self.assertEqual(status_code, 200, body)
                    self.assertEqual([row["ref"] for row in json.loads(body)["feed"]], expected)
        self.assertEqual(status, 200, response)
        data = json.loads(response)
        self.assertEqual(data["headlines"], {
            "connected": 1, "exposed": 4, "not_used": 0, "not_running": 0,
            "total": 3, "runs": 4, "success_rate": .5,
            "writes_denied": 2, "worklets_waiting": 1,
        })
        self.assertEqual(data["attention"], [
            {"kind": "server", "name": "offline", "refs": ["h3"]},
            {"kind": "worklet", "name": "review-me", "state": "pending"},
            {"kind": "writes", "refs": ["r1"]},
            {"kind": "failure", "refs": ["r2"]},
            {"kind": "unknown", "refs": ["r1"]},
        ])
        self.assertEqual({row["name"]: (row["health"], row["tools"], row["target"]) for row in data["servers"]}, {
            "up": ("connected", 4, "https://up.invalid/mcp"),
            "offline": ("down", 0, "offline-peer"),
            "disabled": ("disabled", 0, "unused-peer"),
        })
        self.assertEqual([run["ended_at"] for run in data["last_runs"]],
                         [now - offset for offset in (60, 90, 3600, 43200, 43201)])
        self.assertEqual(data["last_runs"][0]["capabilities"], ["up.write", "up.write", "up.read"])
        self.assertEqual(data["last_runs"][0]["duration"], 2)

    def test_overview_empty_data(self):
        with patch.object(self.host, "_ledger_path", self.directory / "empty-runs.jsonl"):
            status, response, _ = self.request("/api/overview")
        self.assertEqual(status, 200)
        data = json.loads(response)
        self.assertEqual(data["headlines"], {
            "connected": 0, "exposed": 0, "not_used": 0, "not_running": 0,
            "total": 0, "runs": 0, "success_rate": None,
            "writes_denied": 0, "worklets_waiting": 0,
        })
        for key in ("attention", "servers", "last_runs"):
            self.assertEqual(data[key], [])

    def test_cli_status_reports_health_for_this_config(self):
        status, response, _ = self.request("/api/cli-status")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(response), {"config": config_identity(self.path), "healthy": 0})
        self.assertEqual(self.request("/api/cli-status", host="example.org")[0], 403)

    def test_runs_filters_use_full_ledger_and_advance_cursor(self):
        ledger_path = self.directory / "runs.jsonl"
        now = datetime(2025, 1, 15, 12).timestamp()
        self.path.write_text('[servers.alpha]\nnamespace = "up"\ntransport = "stdio"\n'
                             'command = "offline-peer"\nexpose = "all"\n')
        success = {"outcome": "SUCCEEDED", "capability": "up.read"}
        denied = {"outcome": "DENIED", "reason": "WRITE_POLICY", "server": "alpha", "capability": "up.write"}
        unknown = {"outcome": "UNKNOWN", "server": "beta", "capability": "other.read"}

        def add(ledger, run_id, outcome, age, actions=(), **metadata):
            append_record(ledger, {"run_id": run_id, "outcome": outcome, "started_at": now - age - 1,
                                   "ended_at": now - age, "actions": list(actions), **metadata})

        with open_ledger(ledger_path) as ledger:
            add(ledger, "Older-Match", "SUCCESS", 86400, (success,), worklet="daily")
            add(ledger, "Today-Match", "FAILED", 60, (denied, unknown), worklet="daily")
            add(ledger, "Guest-Denial", "FAILED", 120, ({"outcome": "DENIED"},))
            for index in range(51):
                add(ledger, f"other-{index}", "CANCELLED", index + 1)

        def snapshot(**filters):
            query = urlencode(filters)
            self.assertEqual(self.request("/runs?" + query)[0], 200)
            status, body, _ = self.request("/api/monitor?" + query)
            self.assertEqual(status, 200, body)
            return json.loads(body)

        with (patch.object(self.host, "_ledger_path", ledger_path),
              patch("src.wyrit.console.__main__.time.time", return_value=now)):
            self.assertEqual(len(snapshot()["feed"]), 50)
            for filters, ids in (
                ({"outcome": "FAILED"}, ["Today-Match", "Guest-Denial"]),
                ({"outcome": "UNKNOWN"}, ["Today-Match"]),
                ({"outcome": "run:FAILED"}, ["Today-Match", "Guest-Denial"]),
                ({"outcome": "call:FAILED"}, []),
                ({"outcome": "call:DENIED"}, ["Today-Match", "Guest-Denial"]),
                ({"outcome": "WRITE_DENIED"}, ["Today-Match"]),
                ({"outcome": "SUCCESS"}, ["Older-Match"]),
                ({"server": "alpha"}, ["Today-Match", "Older-Match"]),
                ({"capability": "up.read"}, ["Older-Match"]),
                ({"worklet": "daily"}, ["Today-Match", "Older-Match"]),
                ({"q": "-MATCH"}, ["Today-Match", "Older-Match"]),
                ({"q": "absent"}, []),
                ({"scope": "connected"}, []),
                ({"scope": "review"}, []),
                ({"worklet": "daily", "period": "today", "server": "alpha", "outcome": "FAILED",
                  "capability": "up.write", "q": "today"}, ["Today-Match"]),
            ):
                with self.subTest(filters=filters):
                    self.assertEqual([row["record"]["run_id"] for row in snapshot(**filters)["feed"]], ids)
            first = snapshot(server="alpha")
            with open_ledger(ledger_path) as ledger:
                add(ledger, "new-match", "SUCCESS", 1, (success,))
                add(ledger, "new-miss", "SUCCESS", 1, (unknown,))
            next_feed = snapshot(server="alpha", epoch=first["epoch"], after=first["cursor"])
            self.assertEqual([row["record"]["run_id"] for row in next_feed["feed"]], ["new-match"])
            self.assertEqual(next_feed["cursor"], first["cursor"] + 2)

    @unittest.skipUnless(os.environ.get("WYRIT_BROWSER_TEST"), "Set WYRIT_BROWSER_TEST to a Playwright browser name")
    def test_console_empty_pages_in_dark_theme_with_named_keyboard_controls(self):
        from playwright.sync_api import expect, sync_playwright

        pages = {
            "/": "Nothing needs your attention. Check Live activity for recent calls.",
            "/servers": "No servers configured. Open Servers to add a server.",
            "/credentials": "No credentials found. Use a store above to add a credential.",
            "/mcpxy": "No live checks recorded. Save a pairing to run a live check.",
            "/capabilities": "No tools match. Clear the search to see all tools.",
            "/policy": "No tools match. Clear the search to see all tools.",
            "/worklets": "No worklets waiting for review. Open Runs to save a worklet from a run.",
            "/runs": "No recorded runs. Run a tool from your agent to see it here.",
            "/monitor": "No recorded runs. Run a tool from your agent to see it here.",
        }
        base = "http://127.0.0.1:4790"
        self.enterContext(patch.object(self.host, "_ledger_path", self.directory / "empty-runs.jsonl"))

        def respond(route):
            browser_request = route.request
            path = browser_request.url.removeprefix(base)
            payload = browser_request.post_data_json if browser_request.method == "POST" else None
            status, body, csp = self.request(path, payload, token=browser_request.headers.get("x-wyrit-token"),
                                             origin=browser_request.headers.get("origin"))
            content_type = ("application/json" if path.startswith("/api/") else
                            "font/woff2" if path.endswith(".woff2") else
                            "image/svg+xml" if path.endswith(".svg") else "text/html")
            route.fulfill(status=status, body=body, content_type=content_type,
                          headers={"Content-Security-Policy": csp})

        with (
            sync_playwright() as playwright,
            (playwright.chromium.launch(channel="chrome", timeout=10000) if os.environ["WYRIT_BROWSER_TEST"] == "chrome"
             else getattr(playwright, os.environ["WYRIT_BROWSER_TEST"]).launch(timeout=10000)) as browser,
        ):
            page = browser.new_page(viewport={"width": 1024, "height": 768})
            page.set_default_timeout(5000)
            page.route(base + "/**", respond)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(base + "/")
            page.get_by_role("radio", name="Use dark theme").click()
            for path, empty in pages.items():
                with self.subTest(page=path):
                    page.goto(base + path)
                    expect(page.get_by_text(empty, exact=True).first).to_be_visible()
                    self.assertEqual(page.locator("html").evaluate("(el) => getComputedStyle(el).colorScheme"), "dark")
                    self.assertEqual(page.locator("html").evaluate("(el) => el.scrollWidth"), 1024)
                    page.keyboard.press("Tab")
                    self.assertTrue(page.evaluate('document.activeElement.matches(":focus-visible")'))
                    self.assertEqual(page.locator(":focus").evaluate("(el) => getComputedStyle(el).outlineStyle"), "solid")
                    if path == "/servers":
                        page.get_by_role("button", name="Add server").click()
                        page.get_by_role("button", name="Add header").click()
                    if path == "/runs":
                        page.get_by_text("Capture settings", exact=True).click()
                        expect(page.get_by_text("Add a server to configure capture.")).to_be_visible()
                    controls = page.locator("a[href], button, input, textarea, select, summary")
                    for control in controls.all():
                        if not control.is_visible():
                            continue
                        expect(control).to_have_accessible_name(re.compile(r"\S"))
                        if control.is_enabled() and control.evaluate("(el) => el.tagName !== 'SUMMARY' && el.getAttribute('role') !== 'radio'"):
                            self.assertGreaterEqual(control.evaluate("(el) => el.tabIndex"), 0)
            page.goto(base + "/")
            page.get_by_role("link", name="Runs today: 0").click()
            expect(page.get_by_label("Run period")).to_have_value("today")
            expect(page.get_by_text("No runs match these filters.")).to_be_visible()
            page.get_by_label("Search run IDs").fill("missing-id")
            page.get_by_role("button", name="Apply filters").click()
            expect(page.get_by_label("Search run IDs")).to_have_value("missing-id")
            self.assertIn("q=missing-id", page.url)

            run_id, source = "sample-run", "const value = 1;\nreturn value;"
            now = time.time()
            with open_ledger(self.host.ledger_path) as ledger:
                append_record(ledger, {"run_id": run_id, "started_at": now - 2, "ended_at": now - 1,
                                       "outcome": "FAILED", "reason": "The tool returned an error.",
                                       "actions": [{"capability": "peer." + "x" * 190, "outcome": "UNKNOWN"}]})
            CaptureStore(self.host.ledger_path).save_source(run_id, source, set(), {})
            page.set_viewport_size({"width": 1440, "height": 900})
            page.goto(base + "/")
            expect(page.locator(".activity-row .call-chip").first).to_be_visible()
            self.assertEqual(page.locator(".activity-row :is(time, .call-chip)").evaluate_all(
                r"""elements => elements.map(element => {
                  const range = document.createRange();
                  range.selectNodeContents(element);
                  return !element.textContent.includes("\\n") && range.getClientRects().length === 1;
                })"""), [True, True])
            page.set_viewport_size({"width": 1024, "height": 768})
            page.goto(base + "/runs?q=" + run_id)
            summary = page.locator(".run-row > summary")
            expect(summary).to_have_accessible_name(re.compile("Failed"))
            summary.focus()
            page.keyboard.press("Enter")
            expect(page.locator(".run-source:visible")).to_have_text(source)
            expect(page.locator(".run-row table")).to_contain_text("Outcome unknown")
            expect(page.get_by_text("The tool returned an error.")).to_be_visible()
            expect(page.get_by_role("link", name="Run record r1")).to_be_visible()
            self.assertEqual(page.locator("html").evaluate("(el) => el.scrollWidth"), 1024)

            page.route(base + "/api/overview", lambda route: route.abort())
            page.goto(base + "/")
            expect(page.locator("#announcement")).to_have_text("Could not reach the console. Try again.")
            expect(page.locator("#message")).to_be_visible()
            self.assertEqual(errors, [])

    @unittest.skipUnless(shutil.which("node"), "Node.js required for console rendering tests")
    def test_control_room_rendering_and_refresh(self):
        asset = Path(__file__).resolve().parents[1] / "src/wyrit/console/assets/console.js"
        script = Path(__file__).with_name("control_room.cjs")
        result = subprocess.run(["node", str(script), str(asset)], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_control_room_contrast_and_csp(self):
        from math import cos, radians, sin

        def luminance(value):
            if value.startswith("#"):
                rgb = [int(value[index:index+2], 16) / 255 for index in (1, 3, 5)]
                return sum(weight * (channel / 12.92 if channel <= .04045 else
                                     ((channel + .055) / 1.055) ** 2.4)
                           for weight, channel in zip((.2126, .7152, .0722), rgb))
            lightness, chroma, hue = map(float, value.split())
            a, b = chroma * cos(radians(hue)), chroma * sin(radians(hue))
            l = (lightness + .3963377774 * a + .2158037573 * b) ** 3
            m = (lightness - .1055613458 * a - .0638541728 * b) ** 3
            s = (lightness - .0894841775 * a - 1.2914855480 * b) ** 3
            rgb = (4.0767416621 * l - 3.3077115913 * m + .2309699292 * s,
                   -1.2684380046 * l + 2.6097574011 * m - .3413193965 * s,
                   -.0041960863 * l - .7034186147 * m + 1.7076147010 * s)
            return sum(weight * max(0, min(1, channel))
                       for weight, channel in zip((.2126, .7152, .0722), rgb))

        def contrast(first, second):
            low, high = sorted(map(luminance, (first, second)))
            return (high + .05) / (low + .05)

        assets = Path(__file__).resolve().parents[1] / "src/wyrit/console/assets"
        css = (assets / "console.css").read_text()
        themes = re.findall(r"color-scheme:\s*(light|dark);([^}]+)", css)
        self.assertEqual([theme for theme, _ in themes], ["light", "dark", "dark"])
        shared = {}
        for theme, block in themes:
            values = shared | dict(re.findall(r"--([\w-]+): oklch\(([^)]+)\)", block))
            if theme == "light":
                shared = values
            else:
                expected = dict(base="#11100e", panel="#191815", raised="#211f1c", line="#3a3732",
                                ink="#f1eee8", muted="#b9b3a8", accent="#4cb8c9",
                                ok="#5fc27a", warn="#e3b341", error="#ef7a68", denied="#c58af0")
                expected["accent-strong"] = "#2f8f9e"
                colors = dict(re.findall(r"--([\w-]+): (#[\da-f]{6})", block))
                self.assertEqual({key: colors.get(key) for key in expected}, expected)
                values.update(colors)
            for foreground, reference in re.findall(r"--([\w-]+): var\(--([\w-]+)\)", block):
                if reference in values:
                    values[foreground] = values[reference]
            for token in ("ink", "muted", "accent", "ok", "warn", "error", "denied", "control-border"):
                for surface in ("base", "panel") if token == "control-border" else ("base", "panel", "raised"):
                    with self.subTest(theme=theme, token=token, surface=surface):
                        minimum = 3 if token == "control-border" else 4.5
                        self.assertGreaterEqual(contrast(values[token], values[surface]), minimum)
        for name in ("index.html", "console.js"):
            self.assertNotRegex((assets / name).read_text(), r"\bstyle\s*=")

    def test_legacy_store_and_ledger_appear_as_worklets(self):
        self.assertEqual(self.request("/recipes", location="/worklets")[0], 301)
        self.path.write_text('worklets_path = "recipes"\nledger_path = "runs.jsonl"\n')
        store = self.directory / "recipes"
        store.mkdir()
        path = store / "existing.json"
        source, schema, capabilities = "return args;", {"type": "object"}, {}
        digest = sha256(json.dumps([source, schema, capabilities], sort_keys=True,
                                   separators=(",", ":")).encode()).hexdigest()
        approval = {"approved_by": "Reviewer", "approved_at": "2026-11-28T12:00:00+00:00",
                    "source_digest": digest, "revision": "previous"}
        original = json.dumps({
            "name": "existing", "description": "An approved script", "source": source,
            "input_schema": schema, "capabilities": capabilities, "approval": approval,
            "reviews": [{"action": "approve", "operator": "Reviewer",
                         "at": approval["approved_at"], "revision": approval["revision"]}],
        }).encode()
        path.write_bytes(original)
        ledger = self.directory / "runs.jsonl"
        now = time.time()
        previous_run = (json.dumps({
            "run_id": "previous", "recipe": "existing", "source_digest": digest,
            "outcome": "SUCCESS", "started_at": now - 1, "ended_at": now,
            "actions": [{"outcome": "FAILED", "reason": "RECIPE_UNDECLARED"}],
        }) + "\n").encode()
        ledger.write_bytes(previous_run)
        self.assertEqual(self.change("reload")[0], 200)
        self.assertIn(b'data-page="worklets"', self.request("/worklets")[1])
        worklet, = json.loads(self.request("/api/worklets")[1])["worklets"]
        self.assertEqual(worklet["state"], "runnable")
        self.assertEqual(worklet["approval"], approval)
        self.assertEqual(worklet["stats"]["runs"], 1)
        status, body, _ = self.request("/api/monitor?worklet=existing")
        self.assertEqual(status, 200)
        self.assertIn(b'"worklet": "existing"', body)
        record, = read_ledger(ledger)
        self.assertEqual(record["actions"][0]["reason"], "WORKLET_UNDECLARED")
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(ledger.read_bytes(), previous_run)

    @unittest.skipUnless(shutil.which("node"), "Node.js required for worklet approval")
    def test_worklet_review_mutations_and_ledger_stats(self):
        self.path.write_text('worklets_path = "worklets"\nledger_path = "runs.jsonl"\n')
        self.assertEqual(self.change("reload")[0], 200)
        source = "\n\treturn args;  \n\n"
        self.host.propose_worklet("review-me", "Review this script", {"type": "object"},
                                 source, None, proposed_by="Agent")
        path = self.directory / "worklets" / "review-me.json"
        original = path.read_bytes()

        def entry():
            status, response, _ = self.request("/api/worklets")
            self.assertEqual(status, 200)
            return json.loads(response)["worklets"][0]

        page = self.request("/worklets")
        self.assertIn(b'data-page="worklets"', page[1])
        pending = entry()
        self.assertEqual(pending["state"], "pending")
        self.assertEqual(pending["source"], source)
        self.assertEqual(pending["proposal"]["proposed_by"], "Agent")
        payload = dict(name="review-me", revision=pending["revision"], operator="Reviewer")
        self.assertEqual(self.request("/api/config", {"action": "approve_worklet", **payload})[0], 403)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(self.change("approve_worklet", **payload)[0], 200)
        approved = entry()
        self.assertEqual(approved["state"], "runnable")
        self.assertEqual(approved["approval"]["approved_by"], "Reviewer")
        self.assertEqual(path.with_suffix(".json.bak").read_bytes(), original)
        with open_ledger(self.host.ledger_path) as ledger:
            for started, ended, outcome in [(2, 5, "FAILED"), (0, 1, "SUCCESS")]:
                append_record(ledger, {"worklet": "review-me", "outcome": outcome,
                                       "started_at": started, "ended_at": ended,
                                       "run_id": str(started), "actions": []})
            append_record(ledger, {"worklet": "other", "started_at": 0, "ended_at": 20,
                                   "outcome": "SUCCESS", "run_id": "other", "actions": []})
            append_record(ledger, {"type": "action", "worklet": "review-me", "outcome": "UNKNOWN",
                                   "started_at": 0, "ended_at": 30, "run_id": "another", "actions": []})
        self.assertEqual(entry()["stats"], {
            "runs": 2, "success_rate": .5, "p50_duration": 1, "p95_duration": 3,
            "last_run": 5, "average_duration": 2,
        })
        for action, before, after in [
            ("retire", "runnable", "retired"),
            ("restore", "retired", "pending"),
            ("reject", "pending", "rejected"),
            ("restore", "rejected", "pending"),
            ("approve", "pending", "runnable"),
        ]:
            with self.subTest(action=action, before=before):
                current = entry()
                self.assertEqual(current["state"], before)
                payload["revision"] = current["revision"]
                self.assertEqual(self.change(action + "_worklet", **payload)[0], 200)
                updated = entry()
                self.assertEqual(updated["state"], after)
                self.assertEqual(updated["source"], source)
                event = updated["reviews"][-1]
                self.assertEqual(event, {"action": action, "operator": "Reviewer",
                                         "revision": current["revision"], "at": event["at"]})
                self.assertTrue(datetime.fromisoformat(event["at"]).utcoffset() is not None)
                self.assertEqual(self.change(action + "_worklet", **payload)[0], 400)
                overview = json.loads(self.request("/api/overview")[1])
                self.assertEqual([item["name"] for item in overview["attention"] if item["kind"] == "worklet"],
                                 ["review-me"] if after == "pending" else [])
        self.assertEqual([event["action"] for event in entry()["reviews"]],
                         ["approve", "retire", "restore", "reject", "restore", "approve"])
        payload["revision"] = entry()["revision"]
        self.assertEqual(self.request("/api/config", {"action": "revoke_worklet", **payload})[0], 403)
        self.assertEqual(self.change("revoke_worklet", **payload)[0], 200)
        self.assertNotIn("approval", json.loads(path.read_text()))
        payload["revision"] = entry()["revision"]
        self.assertEqual(self.request("/api/config", {"action": "delete_worklet", **payload,
                                                     "confirm": True})[0], 403)
        self.assertEqual(self.change("delete_worklet", **payload)[0], 400)
        self.assertEqual(self.change("delete_worklet", **payload, confirm=True)[0], 200)
        self.assertFalse(path.exists())
        self.assertEqual(json.loads(self.request("/api/worklets")[1])["worklets"], [])

    def test_probe_save_exposure_policy_limits_disable_remove(self):
        fixture = self.directory / "peer.py"
        fixture.write_text(FIXTURE, encoding="utf-8")
        settings = {
            "namespace": "peer", "transport": "stdio", "expose": "all",
            "command": sys.executable,
            "args": [str(fixture), str(self.directory / "peer.pid"), str(self.directory / "calls")],
        }
        original = self.path.read_bytes()
        self.assertEqual(self.change("test", name="peer", settings=settings)[0], 200)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(self.host.health, {})

        self.assertEqual(self.change("save", name="peer", settings=settings)[0], 200)
        handwritten = self.directory / "manual.toml"
        handwritten.write_text(
            '[servers.peer]\nnamespace = "peer"\ntransport = "stdio"\nexpose = "all"\n'
            f'command = {json.dumps(settings["command"])}\nargs = {json.dumps(settings["args"])}\n',
            encoding="utf-8",
        )
        self.assertEqual(tomllib.loads(self.path.read_text()), tomllib.loads(handwritten.read_text()))
        self.assertEqual(load_config(self.path), load_config(handwritten))
        self.assertEqual(self.path.with_suffix(".toml.bak").read_bytes(), original)
        self.assertIn("peer.original", self.host.ids)

        self.assertEqual(self.change("policy", name="peer", tool="original", deny_writes=False)[0], 200)
        self.assertEqual(self.change("exposure", name="peer", tool="original", exposed=False)[0], 200)
        self.assertNotIn("peer.original", self.host.ids)
        server = json.loads(self.request("/api/state")[1])["servers"][0]
        tool = next(item for item in server["tools"] if item["name"] == "original")
        self.assertFalse(tool["exposed"])
        self.assertEqual(tool["classification"], "read")
        self.assertEqual(tool["input_schema"], {"type": "object"})
        self.assertFalse(server["settings"]["capabilities"]["original"]["deny_writes"])
        self.assertEqual(self.change("exposure", name="peer", tool="original", exposed=True)[0], 200)
        self.assertIn("peer.original", self.host.ids)

        self.assertEqual(self.change("limits", name="peer", limits={"max_calls": 7})[0], 200)
        limits = json.loads(self.request("/api/state")[1])["limits"]
        self.assertEqual(limits["servers"]["peer"]["max_calls"], {"value": 7, "source": "server"})
        before = self.path.read_bytes()
        backup = self.path.with_suffix(".toml.bak").read_bytes()
        health = self.host.health
        status, body, _ = self.change("limits", name="peer", limits={"max_calls": 0})
        self.assertEqual(status, 400)
        self.assertIn(b"positive int limit", body)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.path.with_suffix(".toml.bak").read_bytes(), backup)
        self.assertEqual(self.host.health, health)
        self.assertIn("peer.original", self.host.ids)

        self.assertEqual(self.change("enabled", name="peer", enabled=False)[0], 200)
        self.assertEqual(self.host.ids, ())
        self.assertEqual(json.loads(self.request("/api/state")[1])["servers"][0]["health"], "disabled")
        self.assertEqual(self.change("remove", name="peer")[0], 200)

    def test_write_policy_batch_and_undo_preserve_settings(self):
        settings = {
            "namespace": "peer", "transport": "http", "enabled": False,
            "url": "https://peer.invalid/mcp", "expose": ["update", "delete"],
            "capabilities": {"update": {"classification": "write", "deny_writes": True}},
        }
        self.assertEqual(self.change("save", name="peer", settings=settings)[0], 200)
        original = self.path.read_bytes()
        revision = json.loads(self.request("/api/state")[1])["revision"]

        def apply(changes, revision=revision):
            return self.change("write_policies", name="peer", revision=revision, changes=changes)

        for invalid in ({"tool": "delete", "deny_writes": 1}, {"tool": "other", "deny_writes": False}):
            self.assertEqual(apply([{"tool": "update", "deny_writes": False}, invalid])[0], 400)
            self.assertEqual(self.path.read_bytes(), original)

        status, result, _ = apply([
            {"tool": "update", "deny_writes": False},
            {"tool": "delete", "deny_writes": False},
        ])
        self.assertEqual(status, 200)
        enabled = tomllib.loads(self.path.read_text())["servers"]["peer"]
        self.assertEqual(enabled, {**settings, "capabilities": {
            "update": {"classification": "write", "deny_writes": False},
            "delete": {"deny_writes": False},
        }})
        undo = [{"tool": "update", "deny_writes": True}, {"tool": "delete", "deny_writes": None}]
        self.assertEqual(apply(undo)[0], 400)
        self.assertEqual(tomllib.loads(self.path.read_text())["servers"]["peer"], enabled)
        self.assertEqual(apply(undo, json.loads(result)["revision"])[0], 200)
        self.assertEqual(self.path.read_bytes(), original)

        status, result, _ = apply([{"deny_writes": False}])
        self.assertEqual(status, 200)
        self.assertIs(tomllib.loads(self.path.read_text())["servers"]["peer"]["deny_writes"], False)
        self.assertEqual(apply([{"deny_writes": None}], json.loads(result)["revision"])[0], 200)
        self.assertEqual(self.path.read_bytes(), original)

    def test_header_secret_remains_in_environment(self):
        secret = "ghp_" + "x" * 36
        settings = {
            "namespace": "remote", "transport": "http", "expose": "all", "enabled": False,
            "url": "https://peer.invalid/mcp",
            "headers": {"Authorization": {"env": "CONSOLE_TEST_SECRET", "prefix": "Bearer "}},
        }
        logs = StringIO()
        with patch.dict(os.environ, {"CONSOLE_TEST_SECRET": secret}), redirect_stderr(logs):
            status, saved, _ = self.change("save", name="remote", settings=settings)
            self.assertEqual(status, 200)
            status, state, _ = self.request("/api/state")
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(state)["servers"][0]["headers"]["Authorization"])
            injected = settings | {"url": settings["url"] + "/" + secret}
            status, error, _ = self.change("save", name="remote", previous="remote", settings=injected)
            self.assertEqual(status, 400)
        for content in (saved, state, error, self.path.read_bytes(), logs.getvalue().encode()):
            self.assertNotIn(secret.encode(), content)

    def test_hand_edit_reload(self):
        revision = json.loads(self.request("/api/state")[1])["revision"]
        self.path.write_text("[limits]\nmax_calls = 5\n", encoding="utf-8")
        self.assertEqual(self.change("limits", revision=revision, limits={"max_calls": 10})[0], 400)
        self.assertEqual(self.change("reload")[0], 200)
        _, _, budgets, _ = self.host.bind_run(include_settings=True)
        self.assertEqual(budgets.effective()["max_calls"].value, 5)
        self.assertFalse(self.path.with_suffix(".toml.bak").exists())

    def test_toml_format_and_header_rows(self):
        self.path.write_text("[limits]\nmax_calls = 32\n", encoding="utf-8")
        settings = {
            "namespace": "remote", "transport": "http", "url": "https://peer.invalid/mcp",
            "expose": "all", "enabled": False, "limits": {},
            "headers": {"Authorization": {"env": "CONSOLE_TEST_FORMAT", "prefix": "Bearer "}},
            "capabilities": {"change.item": {"deny_writes": False}},
        }
        with patch.dict(os.environ, {"CONSOLE_TEST_FORMAT": "available"}):
            self.assertEqual(self.change("save", name="remote", settings=settings)[0], 200)
            self.assertEqual(json.loads(self.change("header_status", env="CONSOLE_TEST_FORMAT")[1]),
                             {"present": True})
        expected = (
            '[limits]\nmax_calls = 32\n\n'
            '[servers.remote]\nnamespace = "remote"\ntransport = "http"\n'
            'url = "https://peer.invalid/mcp"\nexpose = "all"\nenabled = false\n\n'
            '[servers.remote.headers]\nAuthorization = { env = "CONSOLE_TEST_FORMAT", prefix = "Bearer " }\n\n'
            '[servers.remote.capabilities."change.item"]\ndeny_writes = false\n'
        )
        self.assertEqual(self.path.read_text(), expected)
        handwritten = self.directory / "handwritten.toml"
        handwritten.write_text(expected)
        self.assertEqual(load_config(self.path), load_config(handwritten))
        _, page, _ = self.request("/servers")
        self.assertIn(b'id="add-header"', page)
        self.assertNotIn(b"Header references (JSON object)", page)
        shaped = "ghp_" + "x" * 36
        settings["headers"]["Authorization"]["prefix"] += shaped
        self.assertEqual(self.change("save", name="remote", previous="remote", settings=settings)[0], 400)
        self.assertEqual(self.path.read_text(), expected)

    def test_monitor_sources_and_capture_settings(self):
        self.path.write_text('ledger_path = "runs.jsonl"\n', encoding="utf-8")
        self.assertEqual(self.change("reload")[0], 200)
        settings = {"namespace": "remote", "transport": "http", "expose": "all",
                    "enabled": False, "url": "https://peer.invalid/mcp"}
        self.assertEqual(self.change("save", name="remote", settings=settings)[0], 200)
        store = CaptureStore(self.directory / "runs.jsonl")
        settings = json.loads(self.change("capture_status")[1])["servers"][0]
        self.assertEqual((settings["seconds"], settings["source_seconds"]), (0, DEFAULT_SOURCE_SECONDS))
        self.assertFalse(store.path.exists())
        key = {"name": "remote", "namespace": "remote"}
        self.assertEqual(self.request("/api/config", {"action": "capture", "seconds": 60, **key})[0], 403)
        self.assertEqual(self.change("capture", seconds=60, **key)[0], 200)
        self.assertEqual(store.settings(), {("remote", "remote"): 60})
        server_key = ("remote", "remote")
        store.save_source("sample", "const a = 1;\n  return a;", {server_key}, store.source_policies())
        record = {"run_id": "sample", "started_at": 1, "ended_at": 2, "outcome": "SUCCESS", "actions": []}
        with open_ledger(self.directory / "runs.jsonl") as ledger:
            append_record(ledger, record)
        status, response, _ = self.request("/api/monitor?window=hour")
        self.assertEqual(status, 200)
        data = json.loads(response)
        self.assertEqual(data["feed"][0]["ref"], "r1")
        self.assertEqual(data["previews"]["r1"]["text"], "const a = 1;")
        query = f'ref=r1&epoch={data["epoch"]}'
        self.assertEqual(json.loads(self.request(f"/api/source?{query}")[1])["record"], record)
        captures = json.loads(self.request(f"/api/captures?{query}")[1])
        self.assertEqual(captures["source"]["text"], "const a = 1;\n  return a;")
        self.assertEqual(captures["payloads"], [])
        self.assertEqual(self.change("capture_source", seconds=0, **key)[0], 200)
        updated = json.loads(self.request(
            f'/api/monitor?epoch={data["epoch"]}&after=1&start=0&source_revision={data["source_revision"]}'
        )[1])
        self.assertEqual(updated["feed"], [])
        self.assertEqual(updated["previews"], {})
        self.assertNotEqual(updated["source_revision"], data["source_revision"])
        self.assertIsNone(json.loads(self.request(f"/api/captures?{query}")[1])["source"])
        self.assertEqual(self.change("capture", seconds=0, **key)[0], 200)
        self.assertEqual(store.settings(), {})

    @unittest.skipUnless(shutil.which("node"), "Node.js required for proposal validation")
    def test_save_captured_success_creates_pending_and_checks_source_at_submission(self):
        self.path.write_text('worklets_path = "worklets"\nledger_path = "runs.jsonl"\n')
        self.assertEqual(self.change("reload")[0], 200)
        store = CaptureStore(self.host.ledger_path)
        source = "return {value: 42};"
        with open_ledger(self.host.ledger_path) as ledger:
            for run_id, outcome in (("done", "SUCCESS"), ("failed", "FAILED"), ("missing", "SUCCESS")):
                append_record(ledger, {"run_id": run_id, "started_at": 1, "ended_at": 2,
                                       "outcome": outcome, "actions": []})
                if run_id != "missing":
                    store.save_source(run_id, source, set(), {})
        epoch = json.loads(self.request("/api/monitor")[1])["epoch"]
        proposal = {
            "name": "captured-run", "description": "Reuse the captured calculation",
            "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        }
        for index, run_id in enumerate(("done", "failed", "missing"), 1):
            ref = f"r{index}"
            captures = json.loads(self.request(f"/api/captures?ref={ref}&epoch={epoch}")[1])
            self.assertEqual(captures["can_save"], run_id == "done")
            if run_id != "done":
                # Even an explicitly supplied source must originate from an eligible run.
                self.assertEqual(self.change("save_captured_source", ref=ref, epoch=epoch,
                                             run_id=run_id, source=source, **proposal)[0], 400)
        reference = {"ref": "r1", "epoch": epoch, "run_id": "done"}
        self.assertEqual(self.change("save_captured_source", **reference, **proposal,
                                     source='return await tools.call("missing.tool", {});')[0], 400)
        self.assertEqual(self.change("save_captured_source", **reference, **proposal,
                                     source="return " + json.dumps(self.server.change_token) + ";")[0], 400)
        status, reply, _ = self.change("save_captured_source", **reference, **proposal, operator="Proposer")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(reply), {"name": "captured-run", "state": "pending"})
        worklet, = json.loads(self.request("/api/worklets")[1])["worklets"]
        self.assertEqual(worklet["source"], source)
        self.assertEqual(worklet["input_schema"], proposal["input_schema"])
        self.assertEqual(worklet["proposal"]["proposed_by"], "Proposer")
        self.assertEqual(worklet["proposal"]["source_run"],
                         {"outcome": "SUCCESS", "started_at": 1, "ended_at": 2})
        self.assertNotIn("approval", worklet)
        self.assertEqual(self.change("save_captured_source", **reference, **proposal)[0], 400)

    def test_console_starts_stops_and_selects_session_runs(self):
        self.path.write_text('worklets_path = "worklets"\nledger_path = "runs.jsonl"\n')
        self.assertEqual(self.change("reload")[0], 200)
        store = Recordings(self.host.ledger_path)
        store.heartbeat("test-session")
        snapshot = json.loads(self.request("/api/monitor")[1])
        self.assertIn({"id": "test-session", "recording": None}, snapshot["recording_sessions"])
        status, _, _ = self.change("start_recording", session="test-session", name="Lookup", goal="Find items")
        self.assertEqual(status, 200)
        with open_ledger(self.host.ledger_path) as ledger:
            for index, outcome in enumerate(("SUCCESS", "FAILED", "SUCCESS"), 1):
                run = str(index)
                position, recording = store.admit("test-session", run)
                store.save_step({"run_id": run, "source": "return null;", "outcome": outcome,
                                 "calls": [{"capability": "peer.lookup", "class": "read",
                                            "outcome": "FAILED" if index == 2 else "SUCCEEDED",
                                            "code": "TOOL_ERROR" if index == 2 else "SUCCEEDED",
                                            "arguments_available": True, "arguments": {"number": index}}]},
                                set(), {}, {}, recording, position, ())
                append_record(ledger, {"run_id": run, "started_at": index, "ended_at": index + 1,
                                       "outcome": outcome, "actions": []})
        status, reply, _ = self.change("stop_recording", session="test-session")
        self.assertEqual(status, 200)
        stopped = json.loads(reply)
        self.assertEqual(stopped["draft"]["dropped_steps"], [2])
        snapshot = json.loads(self.request("/api/monitor")[1])
        status, reply, _ = self.change("record_selected", refs=["r3", "r2", "r1"], epoch=snapshot["epoch"])
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(reply)["draft"], stopped["draft"])

    @unittest.skipUnless(shutil.which("node"), "Node.js required for console rendering tests")
    def test_worklet_rows_and_summary_render_before_expanding(self):
        asset = Path(__file__).resolve().parents[1] / "src/wyrit/console/assets/console.js"
        script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
class Element {
  dataset = {};
  children = [];
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = children; }
  querySelectorAll() { return []; }
  setAttribute() {}
  addEventListener() {}
  scrollIntoView() { this.scrolled = true; }
}
const panels = {worklets: new Element(), health: new Element()};
const document = {createElement: () => new Element(), createTextNode: String, getElementById: id => panels[id]};
const stats = {runs: 2, success_rate: .5, last_run: 5, average_duration: 2};
const source = "\n\treturn '<script>';  \n\n";
const worklets = [
  ...["runnable", "rejected", "retired"].map(state => ({name: state, state, stats})),
  {name: "publisher", state: "stale", reason: "Capability peer.publish classification changed from read to write.",
    description: "Publish the approved update.", revision: "a".repeat(64), source, input_schema: {type: "object"},
    proposal: {proposed_by: "Agent", proposed_at: "2026-11-25T01:56:58.484846+00:00", source_run: {
      outcome: "SUCCESS", started_at: 1, ended_at: 4}},
    capabilities: {"peer.publish": {class: "read"}}, current_capabilities: {"peer.publish": {class: "write"}}, stats},
  ...["pending", "unapproved"].map(state => ({name: state, state, stats})),
  {name: "pending-two", state: "pending", revision: "b".repeat(64), stats,
    capabilities: {}, current_capabilities: {"peer.missing": null}},
];
const context = vm.createContext({document, titles: {worklets: "Worklets"},
  window: {location: {hash: "#worklet-publisher"}}, timeLabel: String, elapsed: value => value + " s",
  request: async () => ({worklets}), table: () => new Element(), capabilityName: value => value});
const code = fs.readFileSync(process.argv[2], "utf8");
const elements = code.slice(code.indexOf("function node("), code.indexOf("function table("));
const labels = code.slice(code.indexOf("const labels"), code.indexOf("const healthStates"));
const buttons = code.slice(code.indexOf("function rowButton("), code.indexOf("function writeState("));
const date = code.slice(code.indexOf("function localMinute("), code.indexOf("function capabilityName("));
const render = code.slice(code.indexOf("let workletLinkHandled"),
  code.indexOf("document.querySelector('[data-target=\"worklets\"]')"));
vm.runInContext(elements + labels + buttons + date + render + "renderWorklets();", context).then(() => {
  assert.deepEqual(panels.health.children.map(child => child.textContent),
    ["Approved 1", "Pending 2", "Unapproved 1", "Stale 1", "Rejected 1", "Retired 1", "Needs review 4"]);
  const [queue, library] = panels.worklets.children;
  const [heading, review] = queue.children;
  assert.equal(heading.textContent, "Review queue");
  assert.equal(review.id, "worklet-publisher");
  const [details, actions] = review.children;
  assert.equal(details.open, true);
  assert.equal(review.scrolled, true);
  const [summary] = details.children;
  const [fields] = summary.children;
  assert.deepEqual(fields.children.map(child => child.textContent), [
    "publisher", "Stale", "Tool peer.publish can now change things. Review the changes before approving it again.",
    "Publish the approved update.", "Proposed by Agent on ", "peer.publish (Can change things)",
    "Source run Succeeded · ",
  ]);
  const [proposedAt] = fields.children[4].children;
  assert.equal(proposedAt.title, worklets[3].proposal.proposed_at);
  assert.equal(proposedAt.textContent, new Date(proposedAt.title).toLocaleString(undefined, {
    dateStyle: "short", timeStyle: "short",
  }));
  const code = details.children.find(child => child.className === "run-source").children[0];
  assert.equal(code.children.map(child => child.textContent ?? child).join(""), source);
  assert.deepEqual(actions.children.slice(1).map(child => child.textContent), ["Approve", "Reject"]);
  assert.equal(details.children.find(child => child.textContent === "Revision ").children[0].textContent, "aaaaaaaa");
  const [closed, visibleActions] = queue.children.at(-1).children;
  assert(!closed.open);
  assert(visibleActions.children[1].disabled);
  assert.equal(visibleActions.children[3].textContent, "A tool this worklet needs is not available.");
  assert.equal(library.children[0].textContent, "Library");
  assert.deepEqual(library.children[1].children[0].children[0].children[0].children.map(child => child.textContent),
    ["runnable", "Approved", "2 runs · 50.0% succeeded", "Last run ", "Average duration 2 s"]);
}).catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-", str(asset)], input=script, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the feed rendering test")
    def test_run_rows_and_demo_recording_render(self):
        asset = Path(__file__).resolve().parents[1] / "src/wyrit/console/assets/console.js"
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        _, host = seed_demo(root)
        recordings = Recordings(host.ledger_path)
        recording = recordings.get(recordings.finished()[0]["id"])
        result = {"recording": recording, "draft": draft(recording)}
        script = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
class Element {
  constructor(tag) {
    this.tag = tag; this.dataset = {}; this.children = []; this.listeners = {};
    if (tag === "details") this.open = false;
  }
  append(...children) {
    for (const child of children) if (child instanceof Element) child.parent = this;
    this.children.push(...children);
  }
  setAttribute(name, value) { this[name] = value; }
  replaceChildren(...children) { this.children = []; this.append(...children); }
  scrollIntoView() {}
  addEventListener(type, listener) { this.listeners[type] = listener; }
  contains(target) { return target === this || this.children.some(child => child.contains?.(target)); }
  closest(selector) {
    return selector.split(", ").includes(this.tag) ? this : this.parent?.closest(selector);
  }
  click() {
    const event = {target: this, preventDefault() { this.defaultPrevented = true; }};
    for (let current = this; current; current = current.parent) current.listeners.click?.(event);
  }
}
const panel = new Element("section");
const document = {
  createElement: tag => new Element(tag),
  createTextNode: text => text,
  getElementById: id => id === "recording-draft" ? panel : null,
};
const context = vm.createContext({document, URLSearchParams, setTimeout() {}, clearTimeout() {}});
const code = fs.readFileSync(process.argv[2], "utf8");
const labels = code.slice(code.indexOf("const labels"), code.indexOf("const healthStates"));
const sourceCode = code.slice(code.indexOf("function sourceCode("), code.indexOf("function renderWorkletRows("));
const node = code.slice(code.indexOf("function node("), code.indexOf("function button("));
const monitoring = code.slice(code.indexOf("let monitorEpoch"), code.indexOf("function renderMonitoring("));
vm.runInContext(node + labels + sourceCode + monitoring + `
  function table(headers, rows) { const table = node("table"); table.rows = rows; return table; }
  saveSourceForm = () => node("form");
`, context);
const entry = vm.runInContext(`
  runCard({ref: "r1", record: {
    run_id: "abcdef0123456789", started_at: 1, ended_at: 2, outcome: "SUCCESS",
    actions: [{capability: "peer.sample_tool", outcome: "SUCCEEDED"}],
  }}, {text: "  const a = 1;", remaining_seconds: 60})
`, context);
const [select, row] = entry.children;
assert.equal(row.tag, "details");
assert.equal(row.open, false);
const [summary] = row.children;
assert.equal(summary.tag, "summary");
const [fields] = summary.children;
assert.equal(fields.children[2].textContent, "sample_tool");
assert.equal(fields.children[4].textContent, "abcdef01");
assert.equal(fields.children[4].className, "mono");
assert.equal(fields.children[1].children[1].className, undefined);
assert.equal(fields.children.length, 5);
assert.equal(fields.children[1].children[1].textContent, "Succeeded");
assert.equal(summary["aria-label"], "1970-01-01T00:00:02.000Z, Succeeded, sample_tool, 1 s, run abcdef01");
assert(!summary.contains(select));
assert(!fields.children[0].textContent.includes("\n"));
assert.equal(context.elapsed(.0008), "0.8 ms");
assert.equal(context.elapsed(1.2), "1.2 s");
select.click();
assert.equal(row.open, false);
fields.children[2].click();
assert.equal(row.open, true);
const failed = vm.runInContext(`
  runCard({ref: "r2", record: {
    run_id: "archive", started_at: 1, ended_at: 2, outcome: "FAILED",
    actions: [{capability: "tickets.fetch-archive", outcome: "FAILED", code: "TOOL_ERROR"}],
  }}, null)
`, context);
const failure = failed.children[1];
assert.equal(failure.open, false);
failure.click();
assert.equal(failure.open, true);
const [[, , status]] = failure.children.find(child => child.tag === "table").rows;
assert.deepEqual(Array.from(status.children, child => child.textContent), ["Failed", "Tool reported an error"]);
const result = JSON.parse(process.argv[3]);
context.result = result;
vm.runInContext("showRecording(result);", context);
const [name, goal, started, stopped, complete] = panel.children;
assert.equal(name.textContent, result.recording.name);
assert.equal(goal.textContent, result.recording.goal);
for (const [element, key] of [[started, "started_at"], [stopped, "closed_at"]]) {
  const [time] = element.children;
  assert.equal(time.title, String(result.recording[key]));
  assert.equal(time.textContent, new Date(result.recording[key] * 1000).toLocaleString(undefined, {
    dateStyle: "short", timeStyle: "short",
  }));
}
assert.equal(complete.textContent, "Complete");
const [steps, inputs] = panel.children.filter(child => child.tag === "table");
assert.equal(steps.rows[0][3], "Kept");
assert.equal(steps.rows[1][1].textContent, "Failed");
assert.equal(steps.rows[1][1].children[0].textContent, result.recording.steps[1].run_id.slice(0, 8));
assert.equal(steps.rows[1][2].children[0].textContent, "tickets.close-ticket Blocked");
assert.equal(steps.rows[1][3], "Dropped");
assert.deepEqual(Array.from(inputs.rows[0]), ["queue", '"Harbor support"', "1"]);
assert.equal(panel.children.find(child => child.tag === "pre").children[0].children
  .map(child => child.textContent ?? child).join(""), result.draft.source);
const raw = panel.children.find(child => child.tag === "details");
assert.equal(raw.open, false);
assert.equal(raw.children[0].textContent, "Show recording details");
const rendered = JSON.parse(raw.children[1].textContent);
assert.deepEqual(rendered.draft, result.draft);
assert.equal(rendered.recording.steps[0].outcome, "Succeeded");
assert.equal(rendered.recording.steps[1].calls[0].outcome, "Blocked");
const missingId = "a".repeat(64);
result.recording.missing_runs = result.draft.missing_runs = [missingId];
vm.runInContext("showRecording(result);", context);
const details = panel.children.find(child => child.tag === "details").children[1].textContent;
assert(!details.includes(missingId));
assert.equal(JSON.parse(details).draft.missing_runs[0], missingId.slice(0, 8));
"""
        rendered = subprocess.run(["node", "-", str(asset), json.dumps(result)], input=script,
                                  text=True, capture_output=True)
        self.assertEqual(rendered.returncode, 0, rendered.stderr)

    def test_disabled_server_can_show_missing_header(self):
        settings = {
            "namespace": "remote", "transport": "http", "expose": "all", "enabled": False,
            "url": "https://peer.invalid/mcp",
            "headers": {"Authorization": {"env": "CONSOLE_TEST_MISSING"}},
        }
        with patch.dict(os.environ, clear=True):
            self.assertEqual(self.change("save", name="remote", settings=settings)[0], 200)
            status, state, _ = self.request("/api/state")
            self.assertEqual(status, 200)
            self.assertFalse(json.loads(state)["servers"][0]["headers"]["Authorization"])
            self.assertEqual(self.change("enabled", name="remote", enabled=True)[0], 400)
            self.assertEqual(self.change("test", name="remote", previous="remote", settings=settings)[0], 400)


class MemorySocket:
    def __init__(self, incoming):
        self.incoming = incoming
        self.output = BytesIO()

    def makefile(self, mode, *args):
        return BytesIO(self.incoming)

    def sendall(self, data):
        self.output.write(data)

    def settimeout(self, seconds):
        pass
