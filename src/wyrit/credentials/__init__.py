"""Trusted-host credential interfaces and store selection."""

from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
import re
import sys
from threading import Lock


class CredentialError(RuntimeError):
    """A credential error safe to report to the operator."""


class CloudCredentialError(CredentialError):
    """A classified cloud lookup failure safe for the console."""


@dataclass(frozen=True)
class Metadata:
    fingerprint: str
    updated: datetime | None = None


def fingerprint(value):
    return sha256(value.encode()).hexdigest()[:8]


class CredentialStore:
    writable = False

    def get(self, name: str) -> str | None:
        raise NotImplementedError

    def metadata(self, name: str) -> Metadata | None:
        value = self.get(name)
        return None if value is None else Metadata(fingerprint(value))

    def names(self) -> tuple[str, ...] | None:
        return None

    def available(self) -> tuple[bool, str | None]:
        raise NotImplementedError


class WritableCredentialStore(CredentialStore):
    writable = True

    def set(self, name: str, value: str) -> None:
        raise NotImplementedError

    def delete(self, name: str) -> None:
        raise NotImplementedError


def valid_name(name):
    return isinstance(name, str) and bool(name.strip()) and not re.search(r"[\x00-\x1f\x7f]", name)


@dataclass(frozen=True)
class Reference:
    name: str
    store: str | None = None
    prefix: str = ""
    field: str | None = None


@dataclass(frozen=True)
class StoreConfig:
    type: str
    cache_seconds: float = 300
    path: Path = Path("/run/secrets")
    prefix: str = ""

    region: str | None = None
    project: str | None = None
    version: str = "latest"
    vault_url: str | None = None
    address: str | None = None
    mount: str = "secret"
    vault_path: str = ""
    field: str | None = None
    namespace: str | None = None
    token_file: Path | None = None
    role_id: str | None = None
    secret_id_file: Path | None = None
    ca_bundle: Path | None = None
    vault: str | None = None
    items: tuple[tuple[str, str], ...] = ()


DESKTOP_TYPES = ("keychain", "libsecret", "wincred")
SERVER_TYPES = ("file", "systemd", "env")
CLOUD_TYPES = ("aws", "gcp", "azure")
REMOTE_TYPES = CLOUD_TYPES + ("vault", "1password")


def _desktop(store_type):
    from .desktop import Keychain, Libsecret, Wincred

    factories = {"keychain": Keychain, "libsecret": Libsecret, "wincred": Wincred}
    return factories[store_type]()


@dataclass(frozen=True)
class Credentials:
    default: str = "auto"
    stores: tuple[tuple[str, StoreConfig], ...] = ()

    _cloud_stores: dict = field(default_factory=dict, init=False, compare=False, repr=False)
    _cloud_lock: Lock = field(default_factory=Lock, init=False, compare=False, repr=False)

    def clear_cloud_cache(self):
        self.clear_remote_cache(dict(self.stores))

    def clear_remote_cache(self, aliases):
        with self._cloud_lock:
            for alias in aliases:
                if alias in self._cloud_stores:
                    self._cloud_stores[alias].clear()

    def reuse_remote_stores(self, previous):
        retired = []
        old_configs = dict(previous.stores)
        configs = dict(self.stores)
        with previous._cloud_lock:
            for alias, store in previous._cloud_stores.items():
                if configs.get(alias) == old_configs[alias]:
                    self._cloud_stores[alias] = store
                else:
                    retired.append(store)
        for alias, config in self.stores:
            if config.type in REMOTE_TYPES:
                self.open(alias)
        return retired

    def close_remote_stores(self):
        with self._cloud_lock:
            stores = tuple(self._cloud_stores.values())
        for store in stores:
            store.close()

    def store_signature(self, store):
        alias, kind = self.selection(store)
        return alias, kind, dict(self.stores).get(alias)

    def selection(self, store=None):
        alias = self.default if store is None else store
        if alias == "auto":
            kind = {"darwin": "keychain", "linux": "libsecret", "win32": "wincred"}.get(sys.platform)
            return alias, kind
        config = dict(self.stores).get(alias)
        return alias, config.type if config else None

    def open(self, store=None):
        from .server import EnvStore, FileStore

        alias, kind = self.selection(store)
        if kind is None:
            platform = f" on {sys.platform}" if alias == "auto" else ""
            raise CredentialError(f"Credential store {alias!r} is unavailable{platform}")
        if kind in DESKTOP_TYPES:
            return _desktop(kind)
        config = dict(self.stores)[alias]
        if kind in REMOTE_TYPES:
            from .cloud import CloudStore
            from .remote import OnePasswordStore, VaultStore

            with self._cloud_lock:
                if alias not in self._cloud_stores:
                    factory = {"vault": VaultStore, "1password": OnePasswordStore}.get(kind, CloudStore)
                    self._cloud_stores[alias] = factory(config)
                return self._cloud_stores[alias]
        if kind == "file":
            return FileStore(config.path)
        if kind == "systemd":
            return FileStore(os.environ.get("CREDENTIALS_DIRECTORY"))
        if kind == "env":
            return EnvStore(config.prefix)
        raise CredentialError(f"Credential store {alias!r} is unavailable")

    def label(self, reference):
        alias, _ = self.selection(reference.store)
        label = f"Credential {reference.name!r} in store {alias!r}"
        if alias == "auto":
            label += f" on {sys.platform}"
        return label

    def resolve(self, reference):
        from .server import StoreRefusal

        _, kind = self.selection(reference.store)
        label = self.label(reference)
        try:
            store = self.open(reference.store)
            if kind in REMOTE_TYPES:
                value = store.get(reference.name, reference.field)
            elif kind in SERVER_TYPES:
                value = store.get(reference.name)
            else:
                available, _ = store.available()
                value = store.get(reference.name) if available else None
        except StoreRefusal as error:
            error_type = CloudCredentialError if kind in REMOTE_TYPES else CredentialError
            raise error_type(f"{label}: {error}") from None
        except Exception:
            raise CredentialError(f"{label}: lookup failed") from None
        if not isinstance(value, str) or not value:
            raise CredentialError(f"{label}: unavailable or missing")
        header = reference.prefix + value
        if not re.fullmatch(r"[ -~]+", header) or header != header.strip():
            raise CredentialError(f"{label}: invalid HTTP header value")
        return value, header
