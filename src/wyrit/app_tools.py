"""Import app-owned MCP settings for the trusted host."""

from contextlib import contextmanager
from dataclasses import replace
import fcntl
from glob import escape
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import tomllib

from .capture import contains_credential, sidecar
from .host_config import _ENV_NAME, _HEADER_NAME, _is_secret_env, _server, _valid_url
from .mcp_adapter import _contains_secret

APPS = {"claude-code": "Claude Code", "codex": "Codex",
        "claude-desktop": "Claude Desktop", "cursor": "Cursor"}
CLIENTS = {"claude-code": "claude-code", "codex-mcp-client": "codex"}
APP_HEARTBEAT_INTERVAL = 15
APP_REPORT_RETENTION = 24 * 60 * 60
_END_OF_YEAR_9999 = 253402300800
_VARIABLE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def desktop_config(home):
    if sys.platform == "darwin":
        root = home / "Library/Application Support"
    elif sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or home / "AppData/Roaming")
    else:
        return None
    return root / "Claude/claude_desktop_config.json"


def _mapping(value):
    if not isinstance(value, dict):
        raise ValueError
    return value


def _read(path, parse=json.loads):
    if path is None:
        return {}
    try:
        return _mapping(parse(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}


def _names(project, key):
    names = project.get(key, [])
    if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
        raise ValueError
    return set(names)


def _app_paths(app, cwd):
    home = Path.home()
    if app == "codex":
        return (Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser() / "config.toml",)
    if app == "claude-code":
        return (Path(os.environ.get("CLAUDE_CONFIG_DIR") or home) / ".claude.json", cwd / ".mcp.json")
    if app == "claude-desktop":
        return (desktop_config(home),)
    if app == "cursor":
        return (home / ".cursor/mcp.json",)
    return ()


def app_config_revision(config_path, app, cwd):
    revision = []
    for path in (config_path, *_app_paths(app, cwd)):
        try:
            info = path.stat() if path is not None else None
        except OSError:
            info = None
        revision.append(None if info is None else (info.st_ino, info.st_mtime_ns, info.st_size))
    return tuple(revision)


def _entries(app, cwd):
    paths = _app_paths(app, cwd)
    if app == "codex":
        return _mapping(_read(paths[0], tomllib.loads).get("mcp_servers", {})), {}
    data = _read(paths[0])
    if app != "claude-code":
        return _mapping(data.get("mcpServers", {})), {}
    project = _mapping(_mapping(data.get("projects", {})).get(str(cwd), {}))
    shared = _mapping(_read(paths[1]).get("mcpServers", {}))
    approved = _names(project, "enabledMcpjsonServers")
    denied = _names(project, "disabledMcpjsonServers")
    tables = {**_mapping(data.get("mcpServers", {})),
              **{name: entry for name, entry in shared.items() if name in approved - denied},
              **_mapping(project.get("mcpServers", {}))}
    skips = {name: "Disabled in this project." if name in denied else "Not approved in this project."
             for name in shared if name not in tables}
    skips.update({name: "Disabled in this project."
                  for name in _names(project, "disabledMcpServers") if name in tables or name in shared})
    return tables, skips


def _expand(value):
    if not isinstance(value, str):
        raise ValueError
    return _VARIABLE.sub(lambda match: os.environ[match[1]], value)


def _stdio(entry, app, home, codex_home):
    command = os.path.expanduser(_expand(entry.get("command")))
    args = entry.get("args", [])
    if not isinstance(args, list):
        raise ValueError
    args = [_expand(arg) for arg in args]
    executable = Path(shutil.which(command) or command).resolve()
    installed = shutil.which("wyrit")
    if (Path(command).name.lower() in {"wyrit", "wyrit.exe", "wyrit.cmd"}
            or installed and executable == Path(installed).resolve()
            or any(Path(arg).name in {"wyrit", "wyrit-npx.cjs"} and args[i + 1:i + 2] == ["mcp"]
                   for i, arg in enumerate(args))
            or args[:2] in (["-m", "wyrit.mcp_server"], ["-m", "wyrit.cli"])):
        return None, "This entry starts Wyrit."
    roots = {
        "codex": (codex_home / "plugins", home / ".codex/plugins", Path("/Applications/ChatGPT.app")),
        "claude-code": (home / ".claude/plugins", home / ".local/share/claude",
                        Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude") / "plugins"),
        "claude-desktop": (Path("/Applications/Claude.app"), home / "Library/Application Support/Claude/Claude Extensions"),
        "cursor": (Path("/Applications/Cursor.app"), home / ".cursor/extensions"),
    }
    if any(executable.is_relative_to(root.resolve()) for root in roots[app]):
        return None, "The app bundles this server."
    env = {key: _expand(value) for key, value in _mapping(entry.get("env", {})).items()}
    if any(not _ENV_NAME.fullmatch(key) or "\0" in value for key, value in env.items()):
        raise ValueError
    return ({"transport": "stdio", "command": command, "args": args}, env, {}), None


def _http(entry, app):
    plain = _mapping(entry.get("headers", {}))
    if app == "codex":
        codex_headers = _mapping(entry.get("http_headers", {}))
        if {name.lower() for name in plain} & {name.lower() for name in codex_headers}:
            raise ValueError
        plain = {**plain, **codex_headers}
    headers = {key: _expand(value) for key, value in plain.items()}
    if app == "codex":
        for key, var in _mapping(entry.get("env_http_headers", {})).items():
            if any(key.lower() == name.lower() for name in headers):
                raise ValueError
            headers[key] = os.environ[var]
        if "bearer_token_env_var" in entry:
            token = os.environ[entry["bearer_token_env_var"]]
            if not token or any(key.lower() == "authorization" for key in headers):
                raise ValueError
            headers["Authorization"] = "Bearer " + token
    url = _expand(entry.get("url"))
    if not _valid_url(url):
        raise ValueError
    if not headers:
        return None, "This server signs in through the app."
    if (not url.startswith("https://") or len({key.lower() for key in headers}) != len(headers)
            or any(not _HEADER_NAME.fullmatch(key) or not re.fullmatch(r"[ -~]+", value)
                   or value != value.strip() for key, value in headers.items())):
        raise ValueError
    return ({"transport": "http", "url": url}, {}, headers), None


def _convert(name, entry, config, app, home, codex_home):
    entry = _mapping(entry)
    transport = entry.get("type", "http" if "url" in entry else "stdio")
    if type(entry.get("enabled", True)) is not bool or ("url" in entry and "command" in entry):
        raise ValueError
    if transport == "stdio":
        converted, reason = _stdio(entry, app, home, codex_home)
    elif transport in ("http", "streamable-http", "streamable_http"):
        converted, reason = _http(entry, app)
    else:
        return None, "Wyrit does not support this transport."
    if converted is None:
        return None, reason
    table, env, headers = converted
    if contains_credential(table) or contains_credential(name):
        raise ValueError
    server = _server(name, dict(table, namespace=name.lower(), expose="all"), {}, set(), config.credentials)
    return replace(server, source=APPS[app], env=tuple(env.items()), headers=tuple(headers.items()),
                   capabilities=config.app_tools_policy.get(name, {})), None


def select_app(explicit, client_name):
    fallback = CLIENTS.get(client_name)
    reported = fallback or (client_name if client_name in {"claude-desktop", "cursor"} else None)
    if explicit:
        notice = (f"Wyrit is using {APPS[explicit]} tools, but the client identified itself as {APPS[reported]}."
                  if reported and reported != explicit else None)
        return explicit, notice
    return fallback, None if fallback else "No app tools loaded. Wyrit did not recognize the client. Run wyrit setup."


def _server_secrets(server, entry, app, secret_keys):
    if server.transport == "stdio":
        original = entry.get("env", {})
        for key, value in server.env:
            if _is_secret_env(key, value, secret_keys):
                if value:
                    yield value
                for var in _VARIABLE.findall(original[key]):
                    if os.environ[var]:
                        yield os.environ[var]
        return
    for key, value in server.headers:
        yield value
        if key.lower() == "authorization" and value.startswith("Bearer ") and value[7:]:
            yield value[7:]
    fields = ("headers", "http_headers") if app == "codex" else ("headers",)
    for field in fields:
        for value in entry.get(field, {}).values():
            for var in _VARIABLE.findall(value):
                if os.environ[var]:
                    yield os.environ[var]


def import_app_tools(config, app, cwd, notice=None):
    if not config.app_tools_enabled:
        report = ("App tools are disabled in wyrit.toml.",)
        return replace(config, app_tools_report=report + ((notice,) if notice else ()),
                       app_tools_notice=notice)
    if app is None:
        return replace(config, app_tools_report=(notice,) if notice else (), app_tools_notice=notice)
    home = Path.home()
    codex_home = Path(os.environ.get("CODEX_HOME") or home / ".codex").expanduser()
    try:
        tables, skips = _entries(app, cwd)
    except (OSError, ValueError, RecursionError):
        report = (f"Could not read the {APPS[app]} MCP settings.",)
        return replace(config, app_tools_report=report + ((notice,) if notice else ()),
                       app_tools_notice=notice)
    names = {server.name for server in config.servers}
    namespaces = {server.namespace for server in config.servers}
    secrets = set(config.secrets)
    imported = []
    for name, entry in tables.items():
        if name in skips:
            continue
        if name in names:
            skips[name] = "wyrit.toml has a server with this name."
        elif name in config.app_tools_exclude:
            skips[name] = "Excluded in wyrit.toml."
        elif isinstance(entry, dict) and entry.get("enabled") is False:
            skips[name] = "Disabled in the app."
        else:
            try:
                server, reason = _convert(name, entry, config, app, home, codex_home)
            except (ValueError, OSError, KeyError, TypeError, RuntimeError):
                server, reason = None, "Invalid server settings."
            if server is None:
                skips[name] = reason
            elif server.namespace in namespaces:
                skips[name] = "Another server uses this namespace."
            else:
                namespaces.add(server.namespace)
                imported.append(server)
                secrets.update(_server_secrets(server, entry, app, config.app_tools_secret_keys))
    report = [f"Using {len(imported)} servers from {APPS[app]}. Skipped {len(skips)}."]
    for name, reason in sorted(skips.items()):
        safe = (re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", name)
                and not contains_credential(name) and not _contains_secret(name, secrets))
        report.append(f"{name if safe else 'Server with a hidden name'}. {reason}")
    if notice:
        report.append(notice)
    return replace(config, servers=(*config.servers, *imported), secrets=frozenset(secrets),
                   app_tools_report=tuple(report), app_tools_notice=notice)


def _inventory_path(config_path, ledger_path, app):
    identity = sha256(os.fsencode(config_path.resolve())).hexdigest()[:24]
    return sidecar(ledger_path, f".{identity}.{app or 'unknown'}.app-tools.json")


@contextmanager
def _inventory_lock(path):
    # Reports are replaced on each heartbeat, so lock a stable file.
    fd = os.open(path.with_suffix(".lock"),
                 os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def publish_app_inventory(config_path, ledger_path, app, cwd, revision, report, servers, *,
                          host_id, stopped=False):
    base = _inventory_path(config_path, ledger_path, app)
    path = base.with_name(f"{base.stem}.{host_id}.json")
    temporary = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"report": report, "servers": servers, "cwd": str(cwd),
                       "revision": revision, "pid": os.getpid(), "heartbeat": time.time(),
                       "stopped": stopped}, stream)
        with _inventory_lock(base):
            temporary.replace(path)
            if stopped:
                _retained_reports(base, time.time())
    except OSError:
        pass
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _process_exists(pid):
    if sys.platform != "darwin" and not sys.platform.startswith("linux"):
        return True
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True
    except (OSError, OverflowError):
        return False
    return True


def _inventory_reports(path, now):
    for report_path in (*sorted(path.parent.glob(f"{escape(path.stem)}.*.json")), path):
        try:
            inventory = _read(report_path)
            if not inventory:
                continue
            heartbeat = inventory.get("heartbeat")
            if type(heartbeat) not in (int, float) or not 0 <= heartbeat < _END_OF_YEAR_9999:
                heartbeat = None
            pid = inventory.get("pid")
            expired = heartbeat is None or now - heartbeat > 3 * APP_HEARTBEAT_INTERVAL
            live = (not expired and heartbeat <= now
                    and not inventory.get("stopped") and type(pid) is int and pid > 0
                    and _process_exists(pid))
            last_seen = heartbeat if heartbeat is not None else report_path.stat().st_mtime
        except (OSError, ValueError, RecursionError):
            continue
        cwd = Path(inventory["cwd"]) if isinstance(inventory.get("cwd"), str) else Path.cwd()
        if (isinstance(inventory.get("report"), list)
                and all(isinstance(line, str) for line in inventory["report"])
                and isinstance(inventory.get("servers"), list)):
            yield live, last_seen, inventory, cwd, report_path, inventory.get("stopped") or expired


def _retained_reports(path, now):
    reports = list(_inventory_reports(path, now))
    if not reports:
        return []
    newest = max(reports, key=lambda report: report[1])[4]
    retained = []
    for live, last_seen, inventory, cwd, report_path, removable in reports:
        if report_path != newest and removable and now - last_seen > APP_REPORT_RETENTION:
            try:
                report_path.unlink(missing_ok=True)
            except OSError:
                pass
            else:
                continue
        retained.append((live, last_seen, inventory, cwd))
    return retained


def _read_retained_reports(path, now):
    if not path.with_suffix(".lock").exists() and not path.exists() and not any(
        path.parent.glob(f"{escape(path.stem)}.*.json")
    ):
        return []
    try:
        with _inventory_lock(path):
            return _retained_reports(path, now)
    except OSError:
        return [report[:4] for report in _inventory_reports(path, now)]


def app_inventories(config_path, config):
    inventories = []
    now = time.time()
    for app in (*APPS, None):
        path = _inventory_path(config_path, config.ledger_path, app)
        candidates = sorted(_read_retained_reports(path, now),
                            key=lambda report: report[:2], reverse=True)
        reports = []
        for live, last_seen, inventory, cwd in candidates:
            revision = app_config_revision(config_path, app, cwd)[1:]
            if inventory.get("revision") == [list(item) if item else None for item in revision]:
                reports.append((live, last_seen, inventory))
        if reports:
            rows = {}
            for live, last_seen, inventory in reports:
                for row in inventory["servers"]:
                    name = row["name"]
                    if not live:
                        row = {**row, "health": "not_running", "reason": None,
                               "last_seen": last_seen, "tools": [], "exposed": 0}
                    if name not in rows or (row["health"] == "connected"
                                            and rows[name]["health"] != "connected"):
                        rows[name] = row
            lines = dict.fromkeys(line for _, _, inventory in reports for line in inventory["report"])
            inventories.append({"report": list(lines), "servers": list(rows.values())})
        elif app and config.app_tools_enabled:
            # Inspect settings without opening downstream connections.
            cwd = candidates[0][3] if candidates else Path.cwd()
            imported = import_app_tools(config, app, cwd)
            rows = [{"name": server.name, "source": server.source, "transport": server.transport,
                     "health": "not_used",
                     "reason": None, "tools": [], "exposed": 0,
                     "credentials_in_app": bool(server.env or server.headers)}
                    for server in imported.servers if server.source
                    and not _contains_secret(server.name, imported.secrets)]
            if rows:
                inventories.append({"report": [], "servers": rows})
    if not config.app_tools_enabled:
        return [{"report": ["App tools are disabled in wyrit.toml.", *dict.fromkeys(
            line for inventory in inventories for line in inventory["report"] if line.startswith("Wyrit is using ")
        )], "servers": []}]
    return inventories


def app_server_rows(config, inventories):
    excluded = {*config.app_tools_exclude, *(server.name for server in config.servers)}
    return [row for inventory in inventories for row in inventory["servers"]
            if row["name"] not in excluded]
