import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import anyio

from src.wyrit.configured_host import _resolve_headers
from src.wyrit.credentials import CloudCredentialError, Credentials, Reference, StoreConfig
from src.wyrit.credentials import cloud
from src.wyrit.host_config import ServerConfig


VALUE = "ghp_" + "y" * 36
CONFIGS = {
    "aws": StoreConfig("aws", prefix="production/", region="us-east-1"),
    "gcp": StoreConfig("gcp", project="production", version="7"),
    "azure": StoreConfig("azure", vault_url="https://example.vault.azure.net"),
}
METHODS = {"aws": "get_secret_value", "gcp": "access_secret_version", "azure": "get_secret"}


class CloudTests(unittest.TestCase):
    def credentials(self, config):
        credentials = Credentials("production", (("production", config),))
        self.addCleanup(credentials.clear_cloud_cache)
        return credentials

    def test_lookup_and_classification(self):
        for kind, config in CONFIGS.items():
            with self.subTest(kind=kind):
                credentials = self.credentials(config)
                client = Mock()
                method = getattr(client, METHODS[kind])
                field = None
                if kind == "aws":
                    field = "access"
                    method.return_value = {"SecretString": json.dumps({field: VALUE})}
                elif kind == "gcp":
                    method.return_value = SimpleNamespace(payload=SimpleNamespace(data=VALUE.encode()))
                else:
                    method.return_value = SimpleNamespace(value=VALUE)
                reference = Reference("github", prefix="Bearer ", field=field)
                with patch.object(cloud, "_client", return_value=client):
                    self.assertEqual(credentials.resolve(reference), (VALUE, "Bearer " + VALUE))
                    self.assertEqual(credentials.resolve(reference)[0], VALUE)
                    if kind == "aws":
                        method.assert_called_once_with(SecretId="production/github")
                    elif kind == "gcp":
                        method.assert_called_once_with(
                            request={"name": "projects/production/secrets/github/versions/7"},
                            retry=None, timeout=cloud.LOOKUP_TIMEOUT,
                        )
                    else:
                        method.assert_called_once_with("github", logging_enable=False)
                    for expected, status, aws_code in (
                        ("not found", 404, "ResourceNotFoundException"),
                        ("access denied", 403, "AccessDeniedException"),
                        ("unreachable", None, None),
                    ):
                        credentials.clear_cloud_cache()
                        error = TimeoutError(VALUE) if status is None else Exception(VALUE)
                        if kind == "aws":
                            error.response = {"Error": {"Code": aws_code, "Message": VALUE}}
                        else:
                            error.status_code = status
                        method.side_effect = error
                        with self.assertRaisesRegex(CloudCredentialError, f"github.*production.*{expected}") as caught:
                            credentials.resolve(reference)
                        self.assertNotIn(VALUE, str(caught.exception))

    def test_missing_extra(self):
        for kind, config in CONFIGS.items():
            with self.subTest(kind=kind), patch.object(cloud, "import_module", side_effect=ImportError(VALUE)):
                credentials = self.credentials(config)
                expected = f"unavailable (install with pip install 'wyrit[{kind}]')"
                self.assertEqual(credentials.open().available(), (False, expected))
                with self.assertRaises(CloudCredentialError) as caught:
                    credentials.resolve(Reference("github"))
                self.assertIn(expected, str(caught.exception))
                self.assertNotIn(VALUE, str(caught.exception))

    def test_cache_expiration_and_field_isolation(self):
        credentials = self.credentials(CONFIGS["aws"])
        client = Mock()
        client.get_secret_value.return_value = {"SecretString": json.dumps({"access": VALUE, "other": "second"})}
        with patch.object(cloud, "_client", return_value=client), patch.object(cloud, "monotonic") as clock:
            clock.return_value = 10
            access = Reference("github", field="access")
            self.assertEqual(credentials.resolve(access)[0], VALUE)
            self.assertEqual(credentials.resolve(Reference("github", field="other"))[0], "second")
            with self.assertRaisesRegex(CloudCredentialError, "not found"):
                credentials.resolve(Reference("github", field="absent"))
            clock.return_value = 309
            self.assertEqual(credentials.resolve(access)[0], VALUE)
            self.assertEqual(client.get_secret_value.call_count, 3)
            clock.return_value = 310
            self.assertEqual(credentials.resolve(access)[0], VALUE)
            self.assertEqual(client.get_secret_value.call_count, 4)

    def test_host_deadline_includes_client_creation(self):
        from threading import Event

        release = Event()
        self.addCleanup(release.set)
        credentials = self.credentials(CONFIGS["aws"])
        server = ServerConfig(
            "example", "example", "http", None, url="https://example.invalid",
            headers=(("Authorization", Reference("github")),),
        )

        def stalled_client(config):
            release.wait(2)
            raise TimeoutError(VALUE)

        with patch.object(cloud, "_client", side_effect=stalled_client), patch.object(cloud, "LOOKUP_TIMEOUT", 0.05):
            with self.assertRaisesRegex(CloudCredentialError, "github.*production.*unreachable"):
                anyio.run(_resolve_headers, server, credentials)
            release.set()
