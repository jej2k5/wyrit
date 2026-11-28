"""Read-only credential sources for services without a desktop keychain."""

from collections import deque
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import re
import stat

from . import CredentialError, CredentialStore, valid_name


class StoreRefusal(CredentialError):
    """A server store refusal with an operator-safe reason."""


class FileStore(CredentialStore):
    def __init__(self, path):
        self.path = Path(path) if path else None

    @contextmanager
    def _directory(self):
        if self.path is None:
            raise StoreRefusal("CREDENTIALS_DIRECTORY is unset or empty")
        if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
            raise StoreRefusal("secure directory access is unsupported on this platform")
        try:
            root = self.path.absolute()
            root = root.parent.resolve() / root.name
            if root.is_symlink():
                raise StoreRefusal("credential directory is a symlink")
            fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except StoreRefusal:
            raise
        except (OSError, RuntimeError, ValueError):
            raise StoreRefusal("credential directory is unavailable") from None
        try:
            self._check_mode(os.fstat(fd).st_mode, "credential directory")
            yield root, fd
        finally:
            os.close(fd)

    @staticmethod
    def _check_mode(mode, label):
        if mode & (stat.S_IWGRP | stat.S_IWOTH):
            raise StoreRefusal(f"{label} is group- or world-writable")

    def available(self):
        try:
            with self._directory():
                return True, None
        except StoreRefusal as error:
            return False, str(error)

    def get(self, name):
        if not valid_name(name) or name in {".", ".."} or "/" in name or "\\" in name:
            raise StoreRefusal("expected a single credential filename")
        try:
            with self._directory() as (root, fd):
                return self._read(root, fd, name)
        except FileNotFoundError:
            return None
        except UnicodeError:
            raise StoreRefusal("credential file is not UTF-8") from None
        except OSError:
            raise StoreRefusal("credential file could not be opened or read safely") from None

    def _read(self, root, fd, name):
        # Walk from the open directory without following links during open.
        pending = deque([name])
        directories = [fd]
        links = 0
        with ExitStack() as opened:
            while pending:
                part = pending.popleft()
                if part == "..":
                    if len(directories) == 1:
                        raise StoreRefusal("credential symlink leaves the directory")
                    directories.pop()
                    continue

                parent = directories[-1]
                mode = os.stat(part, dir_fd=parent, follow_symlinks=False).st_mode
                if stat.S_ISLNK(mode):
                    links += 1
                    if links > 40:
                        raise StoreRefusal("credential symlink chain is too long")
                    target = Path(os.readlink(part, dir_fd=parent))
                    if target.is_absolute():
                        if not target.is_relative_to(root):
                            raise StoreRefusal("credential symlink leaves the directory")
                        target = target.relative_to(root)
                        directories = [fd]
                    pending.extendleft(reversed(target.parts))
                    continue

                if pending:
                    child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                    opened.callback(os.close, child)
                    self._check_mode(os.fstat(child).st_mode, "credential subdirectory")
                    directories.append(child)
                    continue

                if not stat.S_ISREG(mode):
                    raise StoreRefusal("credential file is not a regular file")
                child = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                opened.callback(os.close, child)
                mode = os.fstat(child).st_mode
                if not stat.S_ISREG(mode):
                    raise StoreRefusal("credential file is not a regular file")
                self._check_mode(mode, "credential file")
                with os.fdopen(child, "rb", closefd=False) as stream:
                    return stream.read().decode("utf-8").removesuffix("\n")
        raise StoreRefusal("credential file is not a regular file")


class EnvStore(CredentialStore):
    def __init__(self, prefix):
        self.prefix = prefix

    def available(self):
        return True, None

    def get(self, name):
        variable = self.prefix + name.upper()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
            raise StoreRefusal("credential name and prefix must form an environment variable name")
        return os.environ.get(variable)
