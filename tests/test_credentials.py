import io
import json
import logging
import os
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from src.wyrit.capabilities import RunAuthorization
from src.wyrit.capture import RunCapture
from src.wyrit.configured_host import ConnectionTestError, configured_host
from src.wyrit.credentials import CredentialError, Credentials, Reference, WritableCredentialStore, fingerprint
from src.wyrit.credentials import __main__ as cli
from src.wyrit.credentials.desktop import Keychain, Libsecret, Wincred
from src.wyrit.host_config import load_config
from src.wyrit.runtime import RunResult, run_javascript
from test_host_config import INITIALIZED, TOOLS


FAKE_VALUE = "ghp_" + "x" * 36
CONFIG = """
ledger_path = "runs.jsonl"
[credentials]
default = "office"

[credentials.stores.office]
type = "keychain"
cache_seconds = 0

[credentials.stores.other]
type = "wincred"

[servers.remote]
namespace = "remote"
transport = "http"
url = "https://example.invalid/mcp"
expose = "all"

[servers.remote.headers]
Authorization = { secret = "github", prefix = "Bearer " }
X-Service-Key = { secret = "service", store = "other" }
X-Legacy = { env = "WY_CREDENTIAL_LEGACY" }
"""


class MemoryStore(WritableCredentialStore):
    def __init__(self, values=()):
        self.values = dict(values)
        self.reads = []

    def available(self):
        return True, None

    def get(self, name):
        self.reads.append(name)
        return self.values.get(name)

    def names(self):
        return tuple(self.values)

    def set(self, name, value):
        self.values[name] = value

    def delete(self, name):
        self.values.pop(name, None)


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.directory / "wyrit.toml"
        self.path.write_text(CONFIG)
        self.enterContext(patch.dict(os.environ, WY_CREDENTIAL_LEGACY="legacy-value"))
        self.primary = MemoryStore({"github": FAKE_VALUE})
        self.secondary = MemoryStore({"service": "another-value"})
        self.desktop = self.enterContext(patch(
            "src.wyrit.credentials._desktop",
            side_effect={"keychain": self.primary, "wincred": self.secondary}.__getitem__,
        ))

    def test_host_resolves_only_at_connection_and_filters_echoes(self):
        requests = []

        def downstream(request):
            if request.method != "POST":
                return httpx.Response(405)
            message = json.loads(request.content)
            method = message["method"]
            requests.append((method, request.headers))
            logging.getLogger("test.credential_wire").warning("wire payload: %s", FAKE_VALUE)
            if "id" not in message:
                return httpx.Response(202)
            if method == "initialize":
                result = dict(INITIALIZED, protocolVersion=message["params"]["protocolVersion"])
            elif method == "tools/list":
                result = {"tools": TOOLS}
            else:
                result = {"content": [{"type": "text", "text": FAKE_VALUE}]}
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": message["id"], "result": result})

        client = httpx.AsyncClient
        config = load_config(self.path)
        self.assertEqual(self.primary.reads, [])
        self.assertNotIn(FAKE_VALUE, repr(config))
        with patch.object(httpx, "AsyncClient", side_effect=lambda **kw: client(
            transport=httpx.MockTransport(downstream), **kw,
        )), self.assertLogs("test.credential_wire", level="WARNING") as captured:
            with configured_host(config) as host:
                self.assertEqual(set(host.ids), {"remote.listed", "remote.hidden"})
                self.assertNotIn(FAKE_VALUE, json.dumps(host.catalog(None), default=str))
                self.assert_guest_reply_and_ledger(host)
        self.assertEqual(self.primary.reads, ["github"])
        self.assertEqual(self.secondary.reads, ["service"])
        self.assertNotIn(FAKE_VALUE, "\n".join(captured.output))
        self.assertFalse(any(FAKE_VALUE in value for value in os.environ.values()))
        self.assertNotIn(FAKE_VALUE, (self.directory / "runs.jsonl.health.jsonl").read_text())
        self.assertTrue(any(method == "tools/call" for method, _ in requests))
        for _, headers in requests:
            self.assertEqual(headers["Authorization"], "Bearer " + FAKE_VALUE)
            self.assertEqual(headers["X-Service-Key"], "another-value")
            self.assertEqual(headers["X-Legacy"], "legacy-value")

    def assert_guest_reply_and_ledger(self, host):
        source = 'return await tools.call("remote.listed", {});'
        capture = RunCapture("test-run", source)
        ids, dispatch, budgets, ledger = host.bind_run(include_settings=True, capture_run=capture)
        capture.start(ledger)

        def exchange(child, start, protocol, *args, **kwargs):
            self.assertNotIn(FAKE_VALUE.encode(), start)
            reply = protocol.respond(protocol.envelope(
                "call", call_id=1, capability="remote.listed", args={},
            ))
            self.assertEqual(reply["type"], "call_error")
            self.assertEqual(reply["code"], "INVALID_RESULT")
            self.assertNotIn(FAKE_VALUE, json.dumps(reply))
            return RunResult("SUCCESS", value=reply["code"])

        with (
            patch("src.wyrit.runtime.shutil.which", return_value="/trusted/node"),
            patch("src.wyrit.runtime.native_command", return_value=nullcontext((["/trusted/node"], ()))),
            patch("src.wyrit.runtime.subprocess.Popen") as spawn,
            patch("src.wyrit.runtime._exchange", side_effect=exchange),
        ):
            result = run_javascript(
                source, run_id="test-run", authorization=RunAuthorization("test-run", ids),
                dispatch=dispatch, budgets=budgets, ledger_path=ledger, tracks_send=True, _capture=capture,
            )
        self.assertEqual(result.value, "INVALID_RESULT")
        self.assertEqual(spawn.call_args.kwargs["env"], {})
        self.assertNotIn(FAKE_VALUE, repr(spawn.call_args.args))
        self.assertNotIn(FAKE_VALUE, ledger.read_text())

    def test_auto_selection_and_fail_closed(self):
        config = load_config(self.path)
        for platform, kind in (("darwin", "keychain"), ("linux", "libsecret"), ("win32", "wincred")):
            with self.subTest(platform=platform), patch.object(sys, "platform", platform):
                self.assertEqual(Credentials().selection(), ("auto", kind))
                self.desktop.side_effect = None
                self.desktop.return_value = self.primary
                self.assertEqual(Credentials().resolve(Reference("github"))[0], FAKE_VALUE)
                self.desktop.assert_called_with(kind)
        with patch.object(sys, "platform", "freebsd"):
            with self.assertRaisesRegex(CredentialError, "github.*auto.*freebsd"):
                Credentials(stores=config.credentials.stores).resolve(Reference("github"))
        with patch.object(sys, "platform", "linux"), patch.object(
            self.primary, "available", return_value=(False, "Secret Service is unavailable"),
        ):
            with self.assertRaisesRegex(CredentialError, "github.*auto.*linux"):
                Credentials(stores=config.credentials.stores).resolve(Reference("github"))
            self.desktop.assert_called_with("libsecret")
        with patch.object(self.primary, "get", side_effect=RuntimeError(FAKE_VALUE)):
            with self.assertRaisesRegex(CredentialError, "github.*office") as failure:
                config.credentials.resolve(Reference("github"))
        self.assertNotIn(FAKE_VALUE, str(failure.exception))

    def test_unavailable_store_never_opens_transport(self):
        with patch.object(self.primary, "available", return_value=(False, "locked")), patch(
            "src.wyrit.configured_host._session",
        ) as session, configured_host(load_config(self.path)) as host:
            self.assertEqual(host.health["remote"].status, "down")
            self.assertRegex(host.health["remote"].reason, "github.*office")
            self.assertEqual(host.ids, ())
            session.assert_not_called()

    def test_test_connection_reports_error_class_without_message(self):
        config = load_config(self.path)

        def fail(*args):
            raise RuntimeError(FAKE_VALUE)

        with patch("src.wyrit.configured_host._session", side_effect=fail):
            with configured_host(config) as host:
                with self.assertRaises(ConnectionTestError) as failure:
                    host.test_connection(config.servers[0], config.secrets, config.credentials)
            self.assertEqual(self.command("test", "remote"), (1, "Connection failed: RuntimeError\n"))
        self.assertEqual(str(failure.exception), "RuntimeError")

    def command(self, *args, value=None):
        output, errors = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors), patch.object(sys, "stdin", io.StringIO(value or "")):
            status = cli.main(["--config", str(self.path), *args])
        result = output.getvalue() + errors.getvalue()
        self.assertNotIn(FAKE_VALUE, result)
        return status, result

    def test_cli_listing_writes_and_reference_protection(self):
        with patch.dict(os.environ, clear=True):
            self.assertEqual(self.command("stores")[0], 0)
            status, result = self.command("list")
            self.assertEqual(status, 0)
            self.assertIn("github\toffice\t" + fingerprint(FAKE_VALUE) + "\t-\tremote", result)
            self.assertEqual(self.command("set", "fresh", value=FAKE_VALUE + "\n")[0], 0)
            self.assertEqual(self.primary.get("fresh"), FAKE_VALUE)
            self.assertEqual(self.command("rm", "github")[0], 1)
            self.assertEqual(self.command("rm", "github", "--force")[0], 0)
            self.assertIsNone(self.primary.get("github"))
            with patch.object(self.primary, "writable", False):
                status, result = self.command("set", "missing", value=FAKE_VALUE)
                self.assertEqual(status, 1)
                self.assertIn("read-only", result)
                self.assertIsNone(self.primary.get("missing"))

    def test_cli_parse_failure_does_not_echo_extra_argument(self):
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit):
            cli.main(["set", "example", FAKE_VALUE])
        self.assertNotIn(FAKE_VALUE, errors.getvalue())


class NativeAdapterTests(unittest.TestCase):
    def test_keychain_and_wincred_injected_native_api(self):
        class FakeAPI:
            def probe(self):
                pass

            def read(self, name):
                return items.get(name)

            def names(self):
                return tuple(items)

            def write(self, name, value):
                items[name] = value, now

            def delete(self, name):
                del items[name]

        now = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for cls in (Keychain, Wincred):
            with self.subTest(store=cls):
                items = {}
                store = cls(FakeAPI())
                self.assertEqual(store.available(), (True, None))
                store.set("example", FAKE_VALUE)
                self.assertEqual(store.names(), ("example",))
                self.assertEqual(store.get("example"), FAKE_VALUE)
                self.assertEqual(store.metadata("example").updated, now)
                self.assertEqual(store.metadata("example").fingerprint, fingerprint(FAKE_VALUE))
                store.delete("example")
                self.assertIsNone(store.get("example"))

    def test_libsecret_uses_stdin_and_filters_helper_output(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        helper = directory / "secret-tool"
        helper.write_text("#!" + sys.executable + "\n" + """
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
root = Path(__file__).parent
path = root / "stored"
audit = root / "audit"
with audit.open("a") as stream:
    stream.write(json.dumps([args, dict(os.environ)]) + "\\n")
if args[0] == "store":
    path.write_bytes(sys.stdin.buffer.read())
elif args[0] == "lookup":
    if not path.exists():
        sys.exit(1)
    sys.stdout.buffer.write(path.read_bytes())
elif args[0] == "clear":
    path.unlink()
elif args[0] == "search" and "probe" not in args and path.exists():
    sys.stdout.buffer.write(b"[/1]\\nlabel = Wyrit credential\\nsecret = " + path.read_bytes()
                            + b"\\ncreated = 2026-01-01 00:00:00\\nmodified = 2026-02-02 00:00:00\\n")
    print("attribute.name = example", file=sys.stderr)
""")
        helper.chmod(0o700)
        with patch.dict(os.environ, PATH=str(directory), WY_NOT_FOR_HELPER=FAKE_VALUE), patch.object(
            sys, "platform", "linux",
        ):
            store = Libsecret()
            self.assertEqual(store.available(), (True, None))
            store.set("example", FAKE_VALUE)
            self.assertEqual(store.get("example"), FAKE_VALUE)
            self.assertEqual(store.names(), ("example",))
            self.assertEqual(store.metadata("example").updated,
                             datetime(2026, 2, 2, tzinfo=timezone.utc))
            self.assertEqual(store.metadata("example").fingerprint, fingerprint(FAKE_VALUE))
            store.delete("example")
            self.assertIsNone(store.get("example"))
        audit = (directory / "audit").read_text()
        self.assertNotIn(FAKE_VALUE, audit)
        self.assertNotIn("WY_NOT_FOR_HELPER", audit)
