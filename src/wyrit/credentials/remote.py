"""Vault and 1Password lookups owned by the trusted host."""

import asyncio
from contextvars import copy_context
from dataclasses import dataclass, field
from functools import partial
from math import isfinite
import os
import re
import shutil
import ssl
import subprocess
from threading import Lock, TIMEOUT_MAX, Timer
from time import monotonic
from urllib.parse import quote

import httpx

from .cloud import CachedRemoteStore, LOOKUP_TIMEOUT, REFUSAL_TTL
from .server import FileStore, StoreRefusal


def _auth_file(path):
    value = FileStore(path.parent).get(path.name)
    if value is not None:
        value = value.removesuffix("\r")
    if not value or not all("!" <= char <= "~" for char in value):
        raise StoreRefusal("authentication file is missing or invalid")
    return value


def _vault_path(value):
    parts = value.split("/")
    if any(part in ("", ".", "..") or "\\" in part for part in parts):
        raise StoreRefusal("invalid Vault path")
    return "/".join(quote(part, safe="") for part in parts)


def _vault_client(config):
    context = ssl.create_default_context(cafile=config.ca_bundle)
    return httpx.Client(
        base_url=config.address, verify=context, trust_env=False,
        follow_redirects=False, timeout=LOOKUP_TIMEOUT,
    )


@dataclass(frozen=True)
class _VaultLease:
    token: str = field(repr=False)
    expires: float
    timer: Timer | None


class VaultStore(CachedRemoteStore):
    def __init__(self, config):
        super().__init__(config)
        self._auth_lock = Lock()
        self._lease = None
        self._renewal_failure = None

    def available(self):
        return True, None

    def clear(self):
        with self._auth_lock:
            self._clear_lease()
            self._renewal_failure = None
            super().clear()

    def close(self):
        with self._auth_lock:
            self._clear_lease()
            self._renewal_failure = None
            super().close()

    def _clear_lease(self):
        if self._lease and self._lease.timer:
            self._lease.timer.cancel()
        self._lease = None

    def _maintain_lease(self, timer, renewable):
        with self._auth_lock:
            lease = self._lease
            if not lease or lease.timer is not timer:
                return
            started = monotonic()
            if not renewable:
                self._clear_lease()
                return
        try:
            if started >= lease.expires:
                raise StoreRefusal("Vault token expired before renewal")
            with _vault_client(self.config) as client:
                reply = self._request(
                    client, min(lease.expires, started + LOOKUP_TIMEOUT),
                    "POST", "auth/token/renew-self", lease.token, {},
                )
            auth = reply["auth"]
            ttl = self._ttl(auth["lease_duration"])
            with self._auth_lock:
                if self._lease is lease:
                    self._install_lease(lease.token, started, ttl, auth["renewable"])
            return
        except StoreRefusal as error:
            reason = str(error)
        except Exception:
            reason = "unreachable"

        with self._auth_lock:
            if self._lease is lease:
                self._clear_lease()
                self._renewal_failure = (monotonic() + REFUSAL_TTL, reason)
                super().clear()

    def _install_lease(self, token, started, ttl, renewable):
        if not isinstance(token, str) or not token or not all("!" <= char <= "~" for char in token):
            raise StoreRefusal("invalid Vault authentication response")
        expires = started + ttl if ttl else float("inf")
        timer = None
        if ttl or renewable:
            remaining = expires - monotonic()
            if not ttl or remaining <= 0:
                raise StoreRefusal("invalid Vault token lease")
            delay = min(TIMEOUT_MAX, remaining * (2 / 3) if renewable else remaining)
            context = copy_context()
            timer = Timer(delay, lambda: context.run(self._maintain_lease, timer, renewable))
            timer.daemon = True
        self._clear_lease()
        self._lease = _VaultLease(token, expires, timer)
        if timer:
            timer.start()

    def _request(self, client, deadline, method, path, token=None, body=None):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise StoreRefusal("unreachable")
        headers = {}
        if self.config.namespace:
            headers["X-Vault-Namespace"] = self.config.namespace
        if token is not None:
            headers["X-Vault-Token"] = token
        reply = client.request(method, "/v1/" + path, headers=headers, json=body, timeout=remaining)
        if reply.status_code == 503:
            # Vault uses 503 for sealed nodes and certain unavailable nodes.
            raise StoreRefusal("sealed or unavailable")
        if reply.status_code in (401, 403):
            raise StoreRefusal("access denied")
        if reply.status_code == 404:
            raise StoreRefusal("not found")
        if not reply.is_success:
            raise StoreRefusal("unreachable")
        return reply.json()

    @staticmethod
    def _ttl(seconds):
        if type(seconds) not in (int, float) or not isfinite(seconds) or seconds < 0:
            raise StoreRefusal("invalid Vault token lease")
        return seconds

    def _token(self, request):
        config = self.config
        with self._auth_lock:
            started = monotonic()
            if self._closed:
                raise StoreRefusal("unavailable")
            if self._renewal_failure:
                until, reason = self._renewal_failure
                if started < until:
                    raise StoreRefusal(f"Vault token renewal failed: {reason}")
                self._renewal_failure = None
            file_token = _auth_file(config.token_file) if config.token_file else None
            if (self._lease and started < self._lease.expires
                    and (file_token is None or file_token == self._lease.token)):
                return self._lease.token
            self._clear_lease()
            if file_token is not None:
                token = file_token
                lease = request("GET", "auth/token/lookup-self", token)["data"]
                ttl = self._ttl(lease["ttl"])
            else:
                lease = request("POST", "auth/approle/login", body={
                    "role_id": config.role_id, "secret_id": _auth_file(config.secret_id_file),
                })["auth"]
                token = lease["client_token"]
                ttl = self._ttl(lease["lease_duration"])
            self._install_lease(token, started, ttl, lease["renewable"])
            return token

    def _read(self, name, field):
        deadline = monotonic() + LOOKUP_TIMEOUT
        config = self.config
        mount = _vault_path(config.mount)
        path = _vault_path("/".join(filter(None, (config.vault_path, name))))
        with _vault_client(config) as client:
            request = partial(self._request, client, deadline)
            token = self._token(request)
            data = request("GET", f"{mount}/data/{path}", token)
        return data["data"]["data"].get(field or config.field)


_OP_ENV = frozenset({
    "PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS",
    "LANG", "LC_ALL", "TMPDIR", "TEMP", "TMP",
})


async def _op_sdk_read(token, reference):
    from onepassword.client import Client

    client = await Client.authenticate(
        auth=token, integration_name="Wyrit", integration_version="0.3.0",
    )
    return await client.secrets.resolve(reference)


class OnePasswordStore(CachedRemoteStore):
    def available(self):
        if self.config.token_file:
            try:
                import onepassword.client  # noqa: F401
            except ImportError:
                return False, "install with pip install 'wyrit[1password]'"
            return True, None
        return (True, None) if shutil.which("op") else (False, "1Password CLI unavailable")

    def _read(self, name, field):
        config = self.config
        item = dict(config.items).get(name, name)
        components = (config.vault, item, field or config.field)
        if any(not part.strip() or not re.fullmatch(r"[A-Za-z0-9_. -]+", part) for part in components):
            raise StoreRefusal("invalid 1Password reference")
        reference = "op://" + "/".join(components)
        if config.token_file:
            try:
                return asyncio.run(asyncio.wait_for(
                    _op_sdk_read(_auth_file(config.token_file), reference), LOOKUP_TIMEOUT,
                ))
            except ImportError:
                raise StoreRefusal("install with pip install 'wyrit[1password]'") from None

        executable = shutil.which("op")
        if not executable:
            raise StoreRefusal("1Password CLI unavailable")
        result = subprocess.run(
            [executable, "read", reference, "--no-newline"],
            env={key: value for key, value in os.environ.items() if key.upper() in _OP_ENV},
            stdin=subprocess.DEVNULL, capture_output=True, timeout=LOOKUP_TIMEOUT,
        )
        if result.returncode == 0:
            return result.stdout.decode("utf-8")
        error = result.stderr.lower()
        if any(message in error for message in (b"not signed in", b"sign in", b"signin", b"no accounts")):
            raise StoreRefusal("not signed in")
        if any(message in error for message in (b"not found", b"isn't an item", b"isn't a field", b"could not find")):
            raise StoreRefusal("not found")
        if b"denied" in error or b"unauthorized" in error:
            raise StoreRefusal("access denied")
        raise StoreRefusal("unreachable")
