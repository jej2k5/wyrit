"""Desktop adapters. Platform APIs load only when used."""

from datetime import datetime, timezone
import os
import re
import shutil
import subprocess
import sys

from . import CredentialError, Metadata, WritableCredentialStore, fingerprint, valid_name


class Libsecret(WritableCredentialStore):
    def _run(self, *args, value=None, capture_value=False):
        env = {key: os.environ[key] for key in (
            "PATH", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "DISPLAY", "WAYLAND_DISPLAY",
        ) if key in os.environ}
        env["LC_ALL"] = "C.UTF-8"
        try:
            executable = shutil.which("secret-tool")
            if executable is None:
                raise OSError
            return subprocess.run(
                [executable, *args], input=b"" if value is None else value.encode(),
                stdout=subprocess.PIPE if capture_value else subprocess.DEVNULL,
                stderr=subprocess.PIPE, env=env, timeout=10,
            )
        except (OSError, subprocess.SubprocessError, UnicodeError, ValueError):
            raise CredentialError("Could not run secret-tool") from None

    def available(self):
        if sys.platform != "linux":
            return False, "requires Linux"
        if not shutil.which("secret-tool"):
            return False, "secret-tool is missing"
        try:
            if self._run("search", "service", "wyrit", "probe", "availability").returncode == 0:
                return True, None
        except CredentialError:
            pass
        return False, "Secret Service is unavailable"

    def _command(self, command, name, *options, value=None, capture_value=False):
        if not valid_name(name):
            raise CredentialError("Invalid credential name")
        return self._run(
            command, *options, "--", "service", "wyrit", "name", name,
            value=value, capture_value=capture_value,
        )

    def get(self, name):
        result = self._command("lookup", name, capture_value=True)
        if result.returncode == 1 and not result.stderr:
            return None
        if result.returncode:
            raise CredentialError("Secret Service lookup failed")
        try:
            return result.stdout.decode()
        except UnicodeError:
            raise CredentialError("Invalid Secret Service credential encoding") from None

    def set(self, name, value):
        try:
            invalid = "\0" in value or len(value.encode()) >= 8192
        except UnicodeError:
            raise CredentialError("Invalid Secret Service credential encoding") from None
        if invalid:
            raise CredentialError("Value exceeds secret-tool input limits")
        if self._command("store", name, "--label=Wyrit credential", value=value).returncode:
            raise CredentialError("Secret Service write failed")

    def delete(self, name):
        if self._command("clear", name).returncode:
            raise CredentialError("Secret Service removal failed")

    def names(self):
        result = self._run("search", "--all", "service", "wyrit")
        if result.returncode:
            raise CredentialError("Secret Service listing failed")
        # secret-tool emits attribute lines on stderr and password data on stdout.
        try:
            attributes = re.findall(r"^attribute\.name = (.+)$", result.stderr.decode(), re.M)
        except UnicodeError:
            raise CredentialError("Invalid Secret Service credential name encoding") from None
        return tuple(sorted({name for name in attributes if valid_name(name)}))

    def metadata(self, name):
        value = self.get(name)
        if value is None:
            return None
        result = self._command("search", name, capture_value=True)
        updated = None
        if not result.returncode:
            marker = b"\nsecret = " + value.encode() + b"\n"
            _, found, tail = result.stdout.partition(marker)
            match = re.match(rb"created = [^\n]*\nmodified = (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\n", tail)
            if found and match:
                try:
                    updated = datetime.fromisoformat(match[1].decode()).replace(tzinfo=timezone.utc)
                except ValueError:
                    pass
        return Metadata(fingerprint(value), updated)


class _PlatformStore(WritableCredentialStore):
    def __init__(self, api=None):
        self._api = api

    def available(self):
        try:
            self._call("probe")
        except CredentialError:
            return False, self.unavailable_reason
        return True, None

    def _call(self, method, *args):
        try:
            if self._api is None:
                if sys.platform != self.platform:
                    raise OSError
                self._api = self.load_api()
            return getattr(self._api, method)(*args)
        except Exception:
            raise CredentialError(f"{self.label} operation failed") from None

    def _read(self, name):
        if not valid_name(name):
            raise CredentialError("Invalid credential name")
        return self._call("read", name)

    def get(self, name):
        item = self._read(name)
        return item[0] if item else None

    def metadata(self, name):
        item = self._read(name)
        if item is None:
            return None
        value, updated = item
        return Metadata(fingerprint(value), updated)

    def names(self):
        return tuple(sorted({name for name in self._call("names") if valid_name(name)}))

    def set(self, name, value):
        if not valid_name(name):
            raise CredentialError("Invalid credential name")
        self._call("write", name, value)

    def delete(self, name):
        if not valid_name(name):
            raise CredentialError("Invalid credential name")
        self._call("delete", name)


class Keychain(_PlatformStore):
    platform = "darwin"
    label = "Keychain"
    unavailable_reason = "macOS Keychain is unavailable"

    @staticmethod
    def load_api():
        from .keychain import KeychainAPI

        return KeychainAPI()


class Wincred(_PlatformStore):
    platform = "win32"
    label = "Windows Credential Manager"
    unavailable_reason = "Windows Credential Manager is unavailable"

    @staticmethod
    def load_api():
        from .wincred import WincredAPI

        return WincredAPI()
