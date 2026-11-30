"""Read installation provenance and invoke the tool manager."""

from dataclasses import dataclass
from importlib.metadata import distribution
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from urllib.parse import urlsplit, urlunsplit
from urllib.request import url2pathname

from .cli_clients import OperatorError, replace_text


DEFAULT_SOURCE = "git+https://github.com/jej2k5/wyrit"


def _tool_cache_dir(tool, *arguments):
    executable = shutil.which(tool)
    if executable is None:
        return None
    try:
        result = subprocess.run(
            [executable, *arguments], stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None
    path = Path(result.stdout.strip())
    if result.returncode == 0 and path.is_absolute():
        return path
    return None


def executable_cache(executable):
    home = Path.home()
    if sys.platform == "win32":
        local = Path(os.environ.get("LOCALAPPDATA") or home / "AppData" / "Local")
        npm_default = local / "npm-cache"
        uv_default = local / "uv" / "cache"
    else:
        npm_default = home / ".npm"
        uv_default = Path(os.environ.get("XDG_CACHE_HOME") or home / ".cache") / "uv"

    launcher = Path(executable).absolute()
    launcher_in_real_directory = launcher.parent.resolve() / launcher.name
    resolved = launcher.resolve()

    def inside(cache):
        real_cache = cache.resolve()
        return (launcher.is_relative_to(cache.absolute())
                or launcher_in_real_directory.is_relative_to(real_cache)
                or resolved.is_relative_to(real_cache))

    npm_cache = _tool_cache_dir("npm", "config", "get", "cache") or npm_default
    if inside(npm_cache / "_npx"):
        return "npm npx cache"
    uv_override = os.environ.get("UV_CACHE_DIR")
    if uv_override:
        uv_cache = Path(uv_override).expanduser()
    else:
        uv_cache = _tool_cache_dir("uv", "cache", "dir") or uv_default
    if inside(uv_cache):
        return "uv cache"
    return None


@dataclass(frozen=True)
class Installation:
    version: str
    installer: str
    source: str | None
    commit: str | None

    @property
    def label(self):
        source = self.source or self.installer
        return f"Wyrit {self.version} from {source}" + (f" at {self.commit}" if self.commit else "")


def installation():
    package = distribution("wyrit")
    installer = (package.read_text("INSTALLER") or "").strip() or "an unknown installer"
    if (Path(sys.prefix) / "uv-receipt.toml").is_file():
        installer = "uv tool"
    try:
        direct = json.loads(package.read_text("direct_url.json") or "{}")
    except ValueError:
        direct = {}
    if not isinstance(direct, dict):
        direct = {}
    url = direct.get("url")
    vcs = direct.get("vcs_info", {})
    source = commit = None
    if url:
        parts = urlsplit(url)
        if vcs.get("vcs") == "git":
            # Do not report or persist credentials from an installation URL.
            authority = parts.netloc.rsplit("@", 1)[-1]
            if parts.scheme == "ssh" and parts.username == "git":
                authority = "git@" + authority
            source = "git+" + urlunsplit((parts.scheme, authority, parts.path, "", ""))
            revision = vcs.get("requested_revision")
            if revision:
                source += "@" + revision
            if direct.get("subdirectory"):
                source += "#subdirectory=" + direct["subdirectory"]
            commit = vcs.get("commit_id")
        elif parts.scheme == "file":
            source = url2pathname(parts.path) if parts.netloc in {"", "localhost"} else url
        elif not parts.username and not parts.query and not parts.fragment:
            source = url
    return Installation(package.version, installer, source, commit)


def source_path(config):
    return config.with_suffix(".install.json")


def recorded_source(config):
    try:
        record = json.loads(source_path(config).read_text(encoding="utf-8"))
        source = record["source"]
        if not isinstance(source, str) or not source or source.startswith("-"):
            raise ValueError
        return source
    except FileNotFoundError:
        return None
    except (ValueError, TypeError, KeyError):
        raise OperatorError(f"Install source is invalid. Fix {source_path(config)} and try again.") from None


def record_source(config, source):
    if recorded_source(config) != source:
        config.parent.mkdir(parents=True, exist_ok=True)
        replace_text(source_path(config), json.dumps({"source": source}, indent=2) + "\n")


def uv_tool(info, alternative):
    if info.installer != "uv tool":
        raise OperatorError(f"Wyrit appears to be installed by {info.installer}. {alternative}")
    uv = shutil.which("uv")
    if uv is None:
        raise OperatorError("uv is missing from PATH. Restore uv and try again.")
    return uv


def update(config, ref):
    info = installation()
    alternative = {
        "pip": "Run python -m pip install --force-reinstall with the original source.",
        "uv": "Run uv pip install --reinstall with the original source from its environment.",
    }.get(info.installer, "Reinstall with the installer you used originally.")
    uv = uv_tool(info, alternative)
    source = recorded_source(config) or info.source or DEFAULT_SOURCE
    if ref is not None:
        if not re.fullmatch(r"[A-Za-z0-9_.][A-Za-z0-9_./+-]*", ref):
            raise OperatorError("Git ref is invalid. Give a branch, tag or commit.")
        if not source.startswith("git+"):
            raise OperatorError("This installation uses a non-Git source. Run wyrit update without --ref.")
        base, separator, fragment = source.partition("#")
        parts = urlsplit(base[4:])
        base = "git+" + urlunsplit(parts._replace(path=parts.path.rsplit("@", 1)[0]))
        source = base + "@" + ref + separator + fragment
    command = [uv, "tool", "install", "--reinstall"]
    if sys.executable and Path(sys.executable).is_file() and os.access(sys.executable, os.X_OK):
        command.extend(["--python", sys.executable])
    else:
        print("Wyrit could not find its current Python. uv will choose a Python for this update.",
              file=sys.stderr)
    result = subprocess.run([*command, source],
                            stdin=subprocess.DEVNULL, capture_output=True)
    if result.returncode:
        raise OperatorError("uv could not reinstall Wyrit. Check the source and your access to it.")
    record_source(config, source)
    print("Wyrit updated.")
