"""Trusted-host credential interfaces and store selection."""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import os
from pathlib import Path
import re
import sys


class CredentialError(RuntimeError):
    """A credential error safe to report to the operator."""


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


@dataclass(frozen=True)
class StoreConfig:
    type: str
    cache_seconds: float = 300
    path: Path = Path("/run/secrets")
    prefix: str = ""


DESKTOP_TYPES = ("keychain", "libsecret", "wincred")
SERVER_TYPES = ("file", "systemd", "env")


def _desktop(store_type):
    from .desktop import Keychain, Libsecret, Wincred

    factories = {"keychain": Keychain, "libsecret": Libsecret, "wincred": Wincred}
    return factories[store_type]()


@dataclass(frozen=True)
class Credentials:
    default: str = "auto"
    stores: tuple[tuple[str, StoreConfig], ...] = ()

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
        if kind == "file":
            return FileStore(config.path)
        if kind == "systemd":
            return FileStore(os.environ.get("CREDENTIALS_DIRECTORY"))
        if kind == "env":
            return EnvStore(config.prefix)
        raise CredentialError(f"Credential store {alias!r} is unavailable")

    def resolve(self, reference):
        from .server import StoreRefusal

        alias, kind = self.selection(reference.store)
        label = f"Credential {reference.name!r} in store {alias!r}"
        if alias == "auto":
            label += f" on {sys.platform}"
        try:
            store = self.open(reference.store)
            if kind in SERVER_TYPES:
                value = store.get(reference.name)
            else:
                available, _ = store.available()
                value = store.get(reference.name) if available else None
        except StoreRefusal as error:
            raise CredentialError(f"{label}: {error}") from None
        except Exception:
            raise CredentialError(f"{label}: lookup failed") from None
        if not isinstance(value, str) or not value:
            raise CredentialError(f"{label}: unavailable or missing")
        header = reference.prefix + value
        if not re.fullmatch(r"[ -~]+", header) or header != header.strip():
            raise CredentialError(f"{label}: invalid HTTP header value")
        return value, header
