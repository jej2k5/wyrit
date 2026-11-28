"""Read-only cloud secret lookups in the trusted host."""

from importlib import import_module
import json
import re
from threading import Lock, TIMEOUT_MAX, Timer
from time import monotonic

from . import CredentialStore
from .server import StoreRefusal


LOOKUP_TIMEOUT = 5
REFUSAL_TTL = 5
_MODULES = {
    "aws": ("boto3", "botocore.config"),
    "gcp": ("google.cloud.secretmanager",),
    "azure": ("azure.keyvault.secrets", "azure.identity"),
}


def _modules(kind):
    try:
        return tuple(import_module(name) for name in _MODULES[kind])
    except ImportError:
        pass
    raise StoreRefusal(f"unavailable (install with pip install 'wyrit[{kind}]')")


def _client(config):
    modules = _modules(config.type)
    if config.type == "aws":
        boto, options = modules
        return boto.client(
            "secretsmanager", region_name=config.region,
            config=options.Config(
                connect_timeout=LOOKUP_TIMEOUT, read_timeout=LOOKUP_TIMEOUT,
                retries={"total_max_attempts": 1},
            ),
        )
    if config.type == "gcp":
        return modules[0].SecretManagerServiceClient()
    secrets, identity = modules
    return secrets.SecretClient(
        vault_url=config.vault_url, credential=identity.DefaultAzureCredential(),
        connection_timeout=LOOKUP_TIMEOUT, read_timeout=LOOKUP_TIMEOUT, retry_total=0,
    )


def _failure(error):
    response = getattr(error, "response", None)
    code = type(error).__name__
    status = getattr(error, "status_code", None)
    if isinstance(response, dict):
        code = response.get("Error", {}).get("Code", code)
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode", status)
    if status == 404 or code in ("ResourceNotFoundException", "ResourceNotFoundError", "NotFound"):
        return "not found"
    if status in (401, 403) or code in (
        "AccessDenied", "AccessDeniedException", "PermissionDenied", "Forbidden", "Unauthenticated",
        "Unauthorized", "NoCredentialsError", "PartialCredentialsError", "DefaultCredentialsError",
        "ClientAuthenticationError", "CredentialUnavailableError", "UnrecognizedClientException",
        "InvalidClientTokenId", "ExpiredTokenException",
    ):
        return "access denied"
    return "unreachable"


class CachedRemoteStore(CredentialStore):
    _failure = staticmethod(lambda error: "unreachable")

    def __init__(self, config):
        self.config = config
        self._lock = Lock()
        self._cache = {}
        self._generation = 0
        self._closed = False

    def _clear_cache(self):
        self._generation += 1
        for _, _, _, timer in self._cache.values():
            timer.cancel()
        self._cache.clear()

    def clear(self):
        with self._lock:
            self._clear_cache()

    def close(self):
        with self._lock:
            self._closed = True
            self._clear_cache()

    def _expire(self, key, deadline):
        with self._lock:
            entry = self._cache.get(key)
            if entry and entry[0] == deadline:
                del self._cache[key]

    def get(self, name, field=None):
        key = (name, field)
        started = monotonic()
        with self._lock:
            if self._closed:
                raise StoreRefusal("unavailable")
            generation = self._generation
            entry = self._cache.get(key)
            if entry:
                deadline, value, reason, timer = entry
                if deadline > monotonic():
                    if reason is not None:
                        raise StoreRefusal(reason)
                    return value
                timer.cancel()
                del self._cache[key]

        value = None
        try:
            value = self._read(name, field)
        except StoreRefusal as error:
            reason = str(error)
        except Exception as error:
            reason = self._failure(error)
        else:
            if monotonic() - started >= LOOKUP_TIMEOUT:
                reason = "unreachable"
            elif not isinstance(value, str) or not value:
                reason = "not found"
            else:
                reason = None

        seconds = REFUSAL_TTL if reason is not None else min(self.config.cache_seconds, TIMEOUT_MAX)
        if seconds:
            with self._lock:
                if generation == self._generation and key not in self._cache:
                    deadline = monotonic() + seconds
                    timer = Timer(seconds, self._expire, (key, deadline))
                    timer.daemon = True
                    self._cache[key] = (deadline, value if reason is None else None, reason, timer)
                    timer.start()
        if reason is not None:
            raise StoreRefusal(reason)
        return value


class CloudStore(CachedRemoteStore):
    _failure = staticmethod(_failure)

    def available(self):
        try:
            _modules(self.config.type)
        except StoreRefusal as error:
            return False, str(error)
        return True, None

    def _read(self, name, field):
        config = self.config
        if config.type != "aws" and not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            raise StoreRefusal("not found")
        client = _client(config)
        if config.type == "aws":
            reply = client.get_secret_value(SecretId=config.prefix + name)
            value = reply["SecretString"] if "SecretString" in reply else reply["SecretBinary"]
        elif config.type == "gcp":
            resource = f"projects/{config.project}/secrets/{name}/versions/{config.version}"
            value = client.access_secret_version(
                request={"name": resource}, retry=None, timeout=LOOKUP_TIMEOUT,
            ).payload.data
        else:
            value = client.get_secret(name, logging_enable=False).value
        if isinstance(value, bytes):
            value = value.decode("utf-8")
        if field is not None:
            try:
                document = json.loads(value)
            except (TypeError, ValueError, RecursionError):
                document = None
            value = document.get(field) if isinstance(document, dict) else None
        return value
