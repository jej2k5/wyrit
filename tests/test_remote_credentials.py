import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import httpx

from src.wyrit.credentials import CredentialError, Credentials, Reference, StoreConfig
from src.wyrit.credentials import remote
from src.wyrit.host_config import ConfigError, load_config


VALUE = "ghp_" + "v" * 36
AUTH = "ghp_" + "a" * 36
LEASE = "ghp_" + "l" * 36


class RemoteStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory()))
        self.auth_file = self.directory / "auth"
        self.auth_file.write_text(AUTH + "\n")
        self.auth_file.chmod(0o600)

    def credentials(self, kind, **options):
        config = StoreConfig(kind, **options)
        credentials = Credentials("production", (("production", config),))
        self.addCleanup(credentials.clear_cloud_cache)
        return credentials

    def vault(self, handler, **options):
        credentials = self.credentials(
            "vault", address="https://vault.example.invalid", mount="kv", vault_path="team",
            field="access", namespace="office", **options,
        )

        def client(config):
            return httpx.Client(
                base_url=config.address, transport=httpx.MockTransport(handler),
            )

        self.enterContext(patch.object(remote, "_vault_client", side_effect=client))
        return credentials

    def test_vault_file_token_and_failures(self):
        status = 200
        calls = []

        def handler(request):
            calls.append(request.url.path)
            self.assertEqual(request.url.scheme, "https")
            self.assertEqual(request.headers["X-Vault-Namespace"], "office")
            self.assertEqual(request.headers["X-Vault-Token"], AUTH)
            if request.url.path.endswith("/lookup-self"):
                return httpx.Response(200, json={"data": {"ttl": 3600, "renewable": False}})
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.path, "/v1/kv/data/team/github")
            document = {"data": {"data": {"access": VALUE}}} if status == 200 else {"error": VALUE}
            return httpx.Response(status, json=document, headers={"Location": "https://other.invalid"})

        credentials = self.vault(handler, token_file=self.auth_file)
        reference = Reference("github")
        self.assertEqual(credentials.resolve(reference), (VALUE, VALUE))
        self.assertEqual(credentials.resolve(reference), (VALUE, VALUE))
        self.assertEqual(calls, [
            "/v1/auth/token/lookup-self", "/v1/kv/data/team/github",
        ])
        for status, reason in ((403, "access denied"), (503, "sealed"), (404, "not found"), (307, "unreachable")):
            credentials.clear_cloud_cache()
            with self.assertRaisesRegex(CredentialError, f"github.*production.*{reason}") as error:
                credentials.resolve(reference)
            self.assertNotIn(VALUE, str(error.exception))
            self.assertNotIn(AUTH, str(error.exception))

    def test_vault_tokens_renew_without_lookups(self):
        for approle in (False, True):
            with self.subTest(approle=approle):
                with patch.object(remote, "monotonic", return_value=100) as now, \
                        patch.object(remote, "Timer", side_effect=lambda delay, callback: Mock(
                            delay=delay, callback=callback,
                        )) as timers:
                    expiry = 3700
                    renew_status = 200
                    calls = []
                    token = LEASE if approle else AUTH

                    def handler(request):
                        nonlocal expiry
                        calls.append(request.url.path)
                        if request.url.path.endswith("/login"):
                            expiry = now.return_value + 3600
                            self.assertNotIn("X-Vault-Token", request.headers)
                            self.assertEqual(json.loads(request.content), {"role_id": "role", "secret_id": AUTH})
                            return httpx.Response(200, json={"auth": {
                                "client_token": LEASE, "renewable": True, "lease_duration": 3600,
                            }})
                        self.assertEqual(request.headers["X-Vault-Token"], token)
                        if request.url.path.endswith("/lookup-self"):
                            expiry = now.return_value + 3600
                            return httpx.Response(200, json={"data": {"ttl": 3600, "renewable": True}})
                        self.assertLess(now.return_value, expiry)
                        if request.url.path.endswith("/renew-self"):
                            self.assertEqual(request.method, "POST")
                            if renew_status != 200:
                                return httpx.Response(renew_status, json={"error": VALUE})
                            expiry = now.return_value + 3600
                            return httpx.Response(200, json={"auth": {
                                "renewable": True, "lease_duration": 3600,
                            }})
                        return httpx.Response(200, json={"data": {"data": {"access": VALUE}}})

                    options = (dict(role_id="role", secret_id_file=self.auth_file) if approle
                               else dict(token_file=self.auth_file))
                    credentials = self.vault(handler, **options)
                    self.assertEqual(credentials.resolve(Reference("github"))[0], VALUE)
                    first_timer = credentials.open()._lease.timer
                    self.assertEqual(first_timer.delay, 2400)
                    now.return_value = 2500
                    first_timer.callback()
                    self.assertEqual(calls[-1], "/v1/auth/token/renew-self")
                    now.return_value = 3800
                    self.assertEqual(credentials.resolve(Reference("other"))[0], VALUE)
                    self.assertEqual(len(calls), 4)
                    second_timer = credentials.open()._lease.timer
                    renew_status = 403
                    now.return_value = 4900
                    second_timer.callback()
                    for _ in range(2):
                        with self.assertRaisesRegex(CredentialError, "other.*production.*renewal failed: access denied"):
                            credentials.resolve(Reference("other"))
                    self.assertEqual(len(calls), 5)
                    credentials.clear_cloud_cache()
                    self.assertEqual(credentials.resolve(Reference("github"))[0], VALUE)
                    third_timer = credentials.open()._lease.timer
                    credentials.close_remote_stores()
                    third_timer.cancel.assert_called_once()
                    third_timer.callback()
                    self.assertEqual(len(calls), 7)
                    self.assertEqual(timers.call_count, 3)

    def test_remote_refusal_cached_even_when_value_cache_disabled(self):
        handler = Mock(return_value=httpx.Response(403, json={"error": VALUE}))
        credentials = self.vault(handler, token_file=self.auth_file, cache_seconds=0)
        reference = Reference("github")
        with patch("src.wyrit.credentials.cloud.monotonic", return_value=100) as now:
            for _ in range(2):
                with self.assertRaisesRegex(CredentialError, "github.*production.*access denied"):
                    credentials.resolve(reference)
            self.assertEqual(handler.call_count, 1)
            now.return_value += 6
            with self.assertRaises(CredentialError):
                credentials.resolve(reference)
            self.assertEqual(handler.call_count, 2)

    def test_op_on_path(self):
        if os.name != "posix":
            self.skipTest("fake CLI uses a Unix executable script")
        cli = self.directory / "op"
        cli.write_text(f"#!{sys.executable}\n" + """
import os
import sys

value = "ghp_" + "v" * 36
assert not any(value in arg for arg in sys.argv)
assert not any(value in item for item in os.environ.values())
assert "OP_SERVICE_ACCOUNT_TOKEN" not in os.environ
assert "OP_SESSION_TEST" not in os.environ
assert sys.argv[1] == "read" and sys.argv[3:] == ["--no-newline"]
ref = sys.argv[2]
if ref == "op://Production/GitHub API/access":
    sys.stdout.write(value)
elif ref.endswith("/signed-out/access"):
    sys.stderr.write("not signed in " + value)
    sys.exit(1)
else:
    sys.stderr.write("item not found " + value)
    sys.exit(1)
""")
        cli.chmod(0o700)
        credentials = self.credentials("1password", vault="Production", field="access",
                                       items=(("github", "GitHub API"),))
        with patch.dict(os.environ, PATH=str(self.directory), OP_SERVICE_ACCOUNT_TOKEN=VALUE, OP_SESSION_TEST=VALUE):
            self.assertEqual(credentials.resolve(Reference("github")), (VALUE, VALUE))
            for name, reason in (("signed-out", "not signed in"), ("missing", "not found")):
                with self.assertRaisesRegex(CredentialError, f"{name}.*production.*{reason}") as error:
                    credentials.resolve(Reference(name))
                self.assertNotIn(VALUE, str(error.exception))

    def test_op_service_account_is_in_process(self):
        credentials = self.credentials(
            "1password", vault="Production", field="password", token_file=self.auth_file,
        )
        with patch.object(remote, "_op_sdk_read", return_value=VALUE) as sdk, \
                patch.object(remote.subprocess, "run") as spawn:
            self.assertEqual(credentials.resolve(Reference("github", field="access"))[0], VALUE)
            sdk.assert_awaited_once_with(AUTH, "op://Production/github/access")
            spawn.assert_not_called()

    def test_config_selects_only_file_based_auth_and_https(self):
        config = self.directory / "wyrit.toml"
        base = """
[credentials]
default = "production"
[credentials.stores.production]
type = "vault"
address = "https://vault.example.invalid"
mount = "kv"
path = "team"
field = "access"
"""
        config.write_text(base + 'token_file = "auth"\n')
        store = dict(load_config(config).credentials.stores)["production"]
        self.assertEqual(store.token_file, self.auth_file)
        self.assertEqual(store.vault_path, "team")
        for text in (
            base, base + 'role_id = "role"\n',
            base + 'token_file = "auth"\nsecret_id_file = "auth"\n',
            base.replace("https://", "http://") + 'token_file = "auth"\n',
        ):
            config.write_text(text)
            with self.assertRaises(ConfigError):
                load_config(config)
