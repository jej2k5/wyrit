import io
import json
import logging
import os
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import anyio
import httpx
from anyio.from_thread import start_blocking_portal

from app_settings_support import isolate_app_settings
from src.wyrit.capabilities import RunAuthorization
from src.wyrit.capture import RunCapture
from src.wyrit.configured_host import ConfiguredHost, ConnectionTestError, configured_host
from src.wyrit.console.configuration import Configuration
from src.wyrit.credentials import CredentialError, Credentials, Reference, StoreConfig, WritableCredentialStore, fingerprint
from src.wyrit.credentials import __main__ as cli
from src.wyrit.credentials.desktop import Keychain, Libsecret, Wincred
from src.wyrit.host_config import ConfigError, load_config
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
        isolate_app_settings(self)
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

    def test_credential_retry_backoff_caps_and_resets_after_recovery(self):
        host = ConfiguredHost(None)
        slot = SimpleNamespace(generation=0)
        refusal = CredentialError("Credential 'github' in store 'office': unavailable")
        connect = AsyncMock(side_effect=[refusal] * 8 + ["Session ended", refusal])

        class StopSupervision(Exception):
            pass

        delays = []

        async def sleep(delay):
            delays.append(delay)
            if len(delays) == 10:
                raise StopSupervision

        with patch.object(host, "_connect", connect), patch.object(host, "_update"), \
                patch("anyio.sleep", side_effect=sleep):
            async def supervise():
                await host._supervise(slot, task_status=Mock())

            with self.assertRaises(StopSupervision):
                anyio.run(supervise)
        self.assertEqual(delays, [1, 2, 4, 8, 16, 32, 60, 60, 0.25, 1])

    def test_host_resolves_only_at_connection_and_filters_echoes(self):
        self.assert_private_connection(load_config(self.path))
        self.assertEqual(self.primary.reads, ["github"])
        self.assertEqual(self.secondary.reads, ["service"])

    def assert_private_connection(self, config, *, in_host_environment=False, reload_config=False,
                                  change_selected_store=False):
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
        self.assertEqual(self.primary.reads, [])
        self.assertNotIn(FAKE_VALUE, repr(config))
        with patch.object(httpx, "AsyncClient", side_effect=lambda **kw: client(
            transport=httpx.MockTransport(downstream), **kw,
        )), self.assertLogs("test.credential_wire", level="WARNING") as captured:
            with configured_host(config) as host:
                self.assertEqual(set(host.ids), {"remote.listed", "remote.hidden"})
                self.assertNotIn(FAKE_VALUE, json.dumps(host.catalog(None), default=str))
                self.assert_guest_reply_and_ledger(host)
                if reload_config:
                    initializations = sum(method == "initialize" for method, _ in requests)
                    host.reload(config)
                    self.assertEqual(sum(method == "initialize" for method, _ in requests), initializations)
                if change_selected_store:
                    stores = dict(config.credentials.stores)
                    stores["unused"] = StoreConfig("env", prefix="UNUSED_")
                    host.reload(replace(config, credentials=replace(
                        config.credentials, stores=tuple(stores.items()),
                    )))
                    self.assertEqual(sum(method == "initialize" for method, _ in requests), initializations)
                    stores["office"] = replace(stores["office"], cache_seconds=0)
                    host.reload(replace(config, credentials=replace(
                        config.credentials, stores=tuple(stores.items()),
                    )))
                    self.assertEqual(sum(method == "initialize" for method, _ in requests), initializations + 1)
        self.assertNotIn(FAKE_VALUE, "\n".join(captured.output))
        self.assertNotIn(FAKE_VALUE, repr([record.__dict__ for record in captured.records]))
        self.assertEqual(any(FAKE_VALUE in value for value in os.environ.values()), in_host_environment)
        self.assertNotIn(FAKE_VALUE, (self.directory / "runs.jsonl.health.jsonl").read_text())
        self.assertTrue(any(method == "tools/call" for method, _ in requests))
        for _, headers in requests:
            self.assertEqual(headers["Authorization"], "Bearer " + FAKE_VALUE)
            self.assertEqual(headers["X-Service-Key"], "another-value")
            self.assertEqual(headers["X-Legacy"], "legacy-value")

    def test_cloud_headers_are_private_and_sessions_survive_reload(self):
        for kind, options, method, result in (
            ("aws", 'region = "us-east-1"', "get_secret_value",
             {"SecretString": FAKE_VALUE}),
            ("gcp", 'project = "production"', "access_secret_version",
             SimpleNamespace(payload=SimpleNamespace(data=FAKE_VALUE.encode()))),
            ("azure", 'vault_url = "https://sample.vault.azure.net"', "get_secret",
             SimpleNamespace(value=FAKE_VALUE)),
        ):
            with self.subTest(kind=kind):
                self.path.write_text(CONFIG.replace(
                    'type = "keychain"\ncache_seconds = 0', f'type = "{kind}"\n{options}',
                ))
                client = Mock()
                def reply(*args, **kwargs):
                    logging.getLogger("test.credential_wire").warning(
                        "provider payload: %s", FAKE_VALUE, extra={"response": {"payload": FAKE_VALUE}},
                    )
                    return result

                getattr(client, method).side_effect = reply
                with patch("src.wyrit.credentials.cloud._client", return_value=client):
                    self.assert_private_connection(
                        load_config(self.path), reload_config=True, change_selected_store=True,
                    )
                self.assertEqual(getattr(client, method).call_count, 2)

    def test_vault_and_onepassword_headers_use_the_private_connection_path(self):
        (self.directory / "auth").write_text("local-" + "authentication")
        (self.directory / "auth").chmod(0o600)

        def vault_reply(request):
            logging.getLogger("test.credential_wire").warning("provider payload: %s", FAKE_VALUE)
            if request.url.path.endswith("/lookup-self"):
                return httpx.Response(200, json={"data": {"ttl": 0, "renewable": False}})
            return httpx.Response(200, json={"data": {"data": {"access": FAKE_VALUE}}})

        with patch("src.wyrit.credentials.remote._vault_client", side_effect=lambda config: httpx.Client(
            base_url=config.address, transport=httpx.MockTransport(vault_reply),
        )):
            self.write_server_store_config("vault", """
address = "https://vault.example.invalid"
field = "access"
token_file = "auth"
""")
            self.assert_private_connection(load_config(self.path), reload_config=True)

        with patch("src.wyrit.credentials.remote._op_sdk_read", return_value=FAKE_VALUE):
            self.write_server_store_config("1password", """
vault = "Production"
service_account_token_file = "auth"
""")
            self.assert_private_connection(load_config(self.path), reload_config=True)

    def test_console_connection_check_redacts_vault_failure(self):
        import tomllib

        self.write_server_store_config("vault", """
address = "https://vault.example.invalid"
field = "access"
token_file = "auth"
""")
        auth = self.directory / "auth"
        auth.write_text(FAKE_VALUE)
        auth.chmod(0o600)
        settings = tomllib.loads(self.path.read_text())["servers"]["remote"]
        transport = httpx.MockTransport(lambda request: httpx.Response(403, json={"errors": [FAKE_VALUE]}))
        with start_blocking_portal() as portal, patch(
            "src.wyrit.credentials.remote._vault_client",
            return_value=httpx.Client(base_url="https://vault.example.invalid", transport=transport),
        ), patch("src.wyrit.configured_host._session") as session:
            host = ConfiguredHost(portal)
            console = Configuration(self.path, host, "console-change")
            with self.assertRaisesRegex(ConfigError, "github.*office.*access denied") as caught:
                console.apply({"action": "test", "name": "remote", "previous": "remote", "settings": settings})
            self.assertNotIn(FAKE_VALUE, str(caught.exception))
            session.assert_not_called()
            host.close()

    def test_console_connection_check_reports_cloud_failure_safely(self):
        import tomllib

        self.write_server_store_config("aws", 'region = "us-east-1"')
        settings = tomllib.loads(self.path.read_text())["servers"]["remote"]
        settings["headers"]["Authorization"]["field"] = "access"
        error = Exception(FAKE_VALUE)
        error.response = {"Error": {"Code": "AccessDeniedException", "Message": FAKE_VALUE}}
        client = Mock()
        client.get_secret_value.side_effect = error
        with start_blocking_portal() as portal, patch(
            "src.wyrit.credentials.cloud._client", return_value=client,
        ), patch("src.wyrit.configured_host._session") as session:
            host = ConfiguredHost(portal)
            console = Configuration(self.path, host, "console-change")
            with self.assertRaisesRegex(ConfigError, "github.*office.*access denied") as caught:
                console.apply({"action": "test", "name": "remote", "previous": "remote", "settings": settings})
            self.assertNotIn(FAKE_VALUE, str(caught.exception))
            session.assert_not_called()
            host.close()

    def write_server_store_config(self, kind, options=""):
        self.path.write_text(CONFIG.replace('type = "keychain"', f'type = "{kind}"\n{options}'))

    @unittest.skipUnless(os.open in os.supports_dir_fd, "requires directory-relative file access")
    def test_file_store_connects_through_projected_volume_links(self):
        self.write_server_store_config("file", 'path = "mounted"')
        config = load_config(self.path)
        mounted = self.directory / "mounted"
        payload = mounted / "..revision"
        payload.mkdir(parents=True)
        (payload / "github").write_text(FAKE_VALUE + "\n")
        (mounted / "..data").symlink_to(payload.name)
        (mounted / "github").symlink_to("..data/github")
        self.assert_private_connection(config)
        (payload / "github").write_text(FAKE_VALUE + "\n\n")
        store = config.credentials.open()
        self.assertEqual(store.get("github"), FAKE_VALUE + "\n")
        self.assertEqual(StoreConfig("file").path, Path("/run/secrets"))

    @unittest.skipUnless(os.open in os.supports_dir_fd, "requires directory-relative file access")
    def test_systemd_store_connects_using_current_credentials_directory(self):
        self.write_server_store_config("systemd")
        config = load_config(self.path)
        with patch.dict(os.environ, CREDENTIALS_DIRECTORY=""):
            with self.assertRaisesRegex(CredentialError, "github.*office.*CREDENTIALS_DIRECTORY"):
                config.credentials.resolve(Reference("github"))
        mounted = self.directory / "systemd"
        mounted.mkdir()
        (mounted / "github").write_text(FAKE_VALUE)
        with patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(mounted)):
            self.assert_private_connection(config)

    def test_env_store_connects_using_current_environment(self):
        self.write_server_store_config("env", 'prefix = "WYRIT_"')
        config = load_config(self.path)
        with patch.dict(os.environ, WYRIT_GITHUB=FAKE_VALUE):
            self.assert_private_connection(config, in_host_environment=True)
        with patch.dict(os.environ, GITHUB=FAKE_VALUE):
            self.write_server_store_config("env")
            store = load_config(self.path).credentials.open()
            self.assertEqual(store.get("github"), FAKE_VALUE)
        for action in ("set", "rm"):
            self.assertIn("read-only", self.command(action, "github")[1])

    @unittest.skipUnless(os.open in os.supports_dir_fd, "requires directory-relative file access")
    def test_file_store_refuses_missing_and_unsafe_credentials_by_name(self):
        self.write_server_store_config("file", 'path = "mounted"')
        config = load_config(self.path)
        mounted = self.directory / "mounted"
        mounted.mkdir()
        credential = mounted / "github"
        outside = self.directory / "outside"
        outside.write_text(FAKE_VALUE)

        def assert_closed(reason):
            with patch("src.wyrit.configured_host._session") as session, configured_host(config) as host:
                self.assertEqual(host.health["remote"].status, "down")
                detail = host.health["remote"].reason
                self.assertRegex(detail, "github.*office.*" + reason)
                self.assertNotIn(FAKE_VALUE, detail)
                self.assertEqual(host.ids, ())
                session.assert_not_called()

        assert_closed("missing")
        credential.symlink_to("../outside")
        assert_closed("symlink leaves the directory")
        credential.unlink()
        credential.write_text(FAKE_VALUE)
        credential.chmod(0o620)
        assert_closed("file is group- or world-writable")
        credential.chmod(0o600)
        mounted.chmod(0o702)
        assert_closed("directory is group- or world-writable")
        mounted.chmod(0o700)
        credential.write_bytes(FAKE_VALUE.encode() + bytes([255]))
        with self.assertRaisesRegex(CredentialError, "github.*office.*UTF-8") as failure:
            config.credentials.resolve(Reference("github"))
        self.assertNotIn(FAKE_VALUE, str(failure.exception))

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
