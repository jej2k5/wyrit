"""Operator commands for installing, running, and diagnosing Wyrit."""

import argparse
from collections import Counter
import http.client
from importlib.metadata import PackageNotFoundError
from importlib.resources import files
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from uuid import uuid4

from .app_tools import APPS, app_inventories, app_server_rows
from .cli_clients import CodexClient, OperatorError, clients, confirm
from .host_config import ConfigError
from .cli_install import (
    DEFAULT_SOURCE, executable_cache, installation, record_source, recorded_source, source_path, update, uv_tool,
)


def default_config():
    windows = sys.platform == "win32"
    root = os.environ.get("APPDATA" if windows else "XDG_CONFIG_HOME")
    if not root:
        home = os.environ.get("USERPROFILE" if windows else "HOME")
        if not home and windows:
            home = os.environ.get("HOMEDRIVE", "") + os.environ.get("HOMEPATH", "")
        if not home:
            raise ConfigError("Wyrit could not find your home folder. Pass --config with the path to your config file.")
        root = Path(home) / ("AppData/Roaming" if windows else ".config")
    return Path(root) / "wyrit" / "wyrit.toml"


def console_port(value):
    port = int(value)
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def node_checks():
    node = shutil.which("node")
    fix = "Install a current Node.js release and put node on PATH."
    if node is None:
        return [(False, f"Node.js is missing. {fix}"),
                (False, "The sandbox needs Node.js. Install Node.js and run wyrit doctor.")]
    try:
        probe = subprocess.run(
            [node, "--permission", "--no-allow-net", "--experimental-vm-modules", "--version"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=5,
        )
        version = probe.stdout.strip()
        supported = probe.returncode == 0 and version.startswith("v")
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        supported = False
    if not supported:
        return [(False, f"Node.js lacks the required runtime flags. {fix}"),
                (False, "The sandbox could not be checked. Upgrade Node.js and run wyrit doctor.")]
    from .capabilities import RunAuthorization
    from .runtime import run_javascript

    run_id = str(uuid4())
    result = run_javascript("return 42;", run_id=run_id,
                            authorization=RunAuthorization(run_id, frozenset()), timeout=5,
                            ledger_sink=lambda record: None)
    if result.status == "SUCCESS" and result.value == 42:
        sandbox = True, "The native sandbox ran a local guest check."
    else:
        if sys.platform == "linux":
            action = "Follow docs/HANDOFF_PHASE_19.md to verify and enable the Linux sandbox."
        elif sys.platform == "darwin":
            action = "Check that sandbox-exec and otool work with your Node.js binary."
        else:
            action = "Run guest execution on a supported macOS or Linux host."
        sandbox = False, f"The native sandbox could not run a guest. {action}"
    return [(True, "Node.js supports the required runtime flags."), sandbox]


def config_check(path):
    from .host_config import ConfigError, load_config

    try:
        return load_config(path), f"Config loaded from {path}."
    except ConfigError:
        action = "Fix the TOML and its required environment variables." if path.exists() else "Run wyrit setup to create it."
        return None, f"Config could not load from {path}. {action}"


def console_check(path, port):
    from .console.__main__ import config_identity

    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/api/cli-status")
        response = connection.getresponse()
        if response.status == 200:
            data = json.loads(response.read(1024 * 1024))
            if isinstance(data, dict) and data.get("config") == config_identity(path):
                healthy = data.get("healthy")
                if type(healthy) is int and healthy >= 0:
                    return data
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return None


SERVER_HEALTH_LABELS = {"not_used": "not used yet", "pending": "pending reload",
                        "not_running": "not running"}


def status(args, *, doctor=False):
    checks = []
    try:
        info = installation()
        checks.append((True, info.label + "."))
    except (PackageNotFoundError, ValueError, OSError):
        checks.append((False, "Wyrit install metadata is unavailable. Reinstall Wyrit."))

    config, message = config_check(args.config)
    checks.append((config is not None, message))
    console = console_check(args.config, args.port)
    if config is not None:
        inventories = app_inventories(args.config, config)
        apps = app_server_rows(config, inventories)
        native = console.get("servers") if console is not None else None
        if native is None:
            native = [{"name": server.name, "source": "wyrit.toml",
                       "health": "unknown" if server.enabled else "disabled", "reason": None}
                      for server in config.servers]
        rows = [*native, *apps]
        if rows:
            sources = [f"{len(config.servers)} in wyrit.toml"]
            sources.extend(f"{sum(row['source'] == source for row in apps)} from {source}"
                           for source in dict.fromkeys(row["source"] for row in apps))
            counts = Counter(row["health"] for row in rows)
            health_summary = ", ".join(f"{count} {SERVER_HEALTH_LABELS.get(health, health)}"
                                       for health, count in sorted(counts.items()))
            checks.append((True, f"{len(rows)} servers: " + ", ".join(sources) + f". {health_summary}."))
        else:
            checks.append((True, "0 servers configured. 0 healthy."))
        for row in rows:
            health = row["health"]
            source = row["source"]
            label = f"{row['name']} in wyrit.toml" if source == "wyrit.toml" else f"{row['name']} from {source}"
            status_label = SERVER_HEALTH_LABELS.get(health, health)
            if health == "not_running":
                seen = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime(row["last_seen"]))
                status_label += f" (last seen {seen})"
            message = f"{label}: {status_label}."
            reason = row["reason"]
            if reason:
                message += f" {reason}."
            passed = health in {"connected", "disabled"}
            if doctor and not passed:
                if health in {"not_used", "not_running"}:
                    message += f" Start a Wyrit session from {source}."
                elif health == "pending":
                    message += " Reload the configuration in the console."
                elif health == "unknown":
                    message += " Start wyrit console."
                elif reason and "command was not found" in reason:
                    message += " Check the server command on PATH."
                elif reason and "timed out" in reason:
                    message += " Check whether the server answers MCP initialization."
                else:
                    message += " Check the server's MCP settings."
            checks.append((passed, message))
        for inventory in inventories:
            checks.extend((True, line) for line in inventory["report"])
        checks.append(credential_check(config.credentials, probe=doctor))
    elif not doctor:
        checks.append((False, "Server health and the credential store are unknown until the config loads."))
    checks.append((console is not None, "The console is running." if console is not None
                   else "The console is not running for this config. Start wyrit console."))
    detected = list(clients())
    if not detected:
        checks.append((False, "No MCP clients found. Install Claude Code, Claude Desktop, Cursor, or Codex."))
    for client in detected:
        for path in client.skill_paths():
            if path.is_file():
                checks.append((True, f"Installed skill at {path}."))
            else:
                checks.append((False, f"{client.name} skill {path.parent.name} is missing. Run wyrit setup to install it."))
        if isinstance(client, CodexClient) and not client.command:
            checks.append((False, "Wyrit registration is missing from Codex. "
                           "Put codex on PATH, then run wyrit setup."))
            continue
        try:
            registered = client.registered()
        except OperatorError as error:
            checks.append((False, str(error)))
            continue
        message = (f"Wyrit is registered with {client.name}." if registered
                   else f"Wyrit is missing from {client.name}. Run wyrit setup to register it.")
        checks.append((registered, message))
    if doctor:
        checks = node_checks() + checks
    for passed, message in checks:
        prefix = ("PASS " if passed else "FAIL ") if doctor else ""
        print(prefix + message)
    return int(doctor and any(not passed for passed, _ in checks))


def credential_check(credentials, *, probe):
    from .credentials import CredentialError, REMOTE_TYPES

    alias, kind = credentials.selection()
    label = f"Credential store {alias} ({kind})."
    if kind and (not probe or kind in REMOTE_TYPES):
        return True, label
    try:
        if kind and credentials.open().available()[0]:
            return True, label
    except (CredentialError, OSError):
        pass
    return False, f"Credential store {alias} is unavailable. Run wyrit credentials stores to check it."


def console(args):
    from .console.__main__ import main

    return main(["--config", str(args.config), "--port", str(args.port)], open_browser=not args.no_open)


def setup(args):
    config = args.config
    detected = [client for client in clients()
                if client.command != "" or isinstance(client, CodexClient)]
    if not detected:
        print("No MCP clients found. Install Claude Code, Claude Desktop, Cursor, or Codex to register Wyrit.")
    if detected:
        launcher = Path(sys.argv[0])
        names = {"wyrit", "wyrit.exe"}
        executable = str(launcher.absolute()) if launcher.name.lower() in names and launcher.is_file() else shutil.which("wyrit")
        if not executable:
            raise OperatorError("The installed wyrit command is missing from PATH. Install Wyrit and run setup again.")
        cache = executable_cache(executable)
        if cache:
            raise OperatorError(f"Wyrit is running from the {cache}. Run uv tool install {DEFAULT_SOURCE}, then run wyrit setup.")
        entry = {"command": os.path.abspath(executable), "args": ["mcp", "--config", str(config)]}
    if args.print_only:
        for client in detected:
            print(f"{client.name} ({client.path})")
            print(client.plan(client.registration_entry(entry)))
            for path in client.skill_paths():
                print(path)
        return 0

    config.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    template = files(__package__).joinpath("wyrit.example.toml").read_text(encoding="utf-8")
    try:
        descriptor = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        print(f"Config already exists at {config}.")
    else:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(template)
        print(f"Created config at {config}.")
    record_source(config, installation().source or recorded_source(config) or DEFAULT_SOURCE)
    checks = node_checks()
    loaded, message = config_check(config)
    checks.append((loaded is not None, message))
    for _, message in checks:
        print(message)
    if loaded is None:
        return 1
    failed = False
    for client in detected:
        try:
            app_entry = client.registration_entry(entry)
            if isinstance(client, CodexClient) and not client.command:
                client.change_skills("install", yes=args.yes)
                if all(path.is_file() for path in client.skill_paths()):
                    print("Codex skills are installed.")
                print("Wyrit can't register with Codex until codex is on PATH.")
                print(f"Then run {client.plan(app_entry)}")
                continue
            client.change(app_entry, yes=args.yes)
            client.change_skills("install", yes=args.yes)
        except OperatorError as error:
            print(error, file=sys.stderr)
            failed = True
    if not args.no_open:
        console(args)
    return int(failed or any(not passed for passed, _ in checks))


def credentials_to_purge(config):
    from .credentials import DESKTOP_TYPES

    credentials = config.credentials
    aliases = {credentials.default, *(alias for alias, _ in credentials.stores)}
    seen_kinds = set()
    for alias in sorted(aliases):
        _, kind = credentials.selection(alias)
        if kind not in DESKTOP_TYPES or kind in seen_kinds:
            continue
        store = credentials.open(alias)
        names = store.names()
        if names is None:
            raise OperatorError(f"Could not list credentials in {alias}. Unlock the store and try again.")
        for name in names:
            # Some stores list attributes even when the password data is locked.
            if store.get(name) is None:
                raise OperatorError(f"Could not read credentials in {alias}. Unlock the store and try again.")
        yield alias, store, tuple(sorted(names))
        seen_kinds.add(kind)


def uninstall(args):
    from .credentials import CredentialError
    from .host_config import ConfigError, load_config

    info = installation()
    alternative = {
        "pip": "Run python -m pip uninstall wyrit.",
        "uv": "Run uv pip uninstall wyrit from its environment.",
    }.get(info.installer, "Remove it with the installer you used originally.")
    uv = uv_tool(info, alternative)
    config = args.config
    loaded = None
    try:
        config.stat()
    except FileNotFoundError:
        pass
    except OSError:
        raise OperatorError(f"Could not read {config}. Check file access and retry.") from None
    else:
        try:
            loaded = load_config(config, resolve_environment=False)
        except ConfigError:
            raise OperatorError(f"Could not read {config}. Fix the TOML and retry.") from None
    purge = []
    if args.purge and loaded is not None:
        try:
            purge = list(credentials_to_purge(loaded))
        except (CredentialError, OSError):
            raise OperatorError("Could not read desktop credentials. Unlock the credential store and retry.") from None
    detected = list(clients())
    if args.purge:
        print("Desktop credentials to remove")
        for alias, _, names in purge:
            for name in names:
                print(f"  {alias} / {name}")
        if not any(names for _, _, names in purge):
            print("  None")
        if not args.yes and not confirm("Continue with uninstall and purge"):
            print("Canceled uninstall.")
            return 0
    failed = False
    for client in detected:
        errors = []
        try:
            client.change(None, yes=args.yes)
        except (OperatorError, OSError, subprocess.TimeoutExpired):
            if isinstance(client, CodexClient):
                fix = "Run codex mcp remove wyrit when codex is on PATH."
            elif client.name == "Claude Code":
                fix = "Run claude mcp remove --scope user wyrit when claude is on PATH."
            else:
                fix = f"Remove mcpServers.wyrit from {client.path}."
            errors.append(f"Wyrit's registration may be left in {client.name}. {fix}")
        try:
            client.change_skills("remove", yes=args.yes)
        except (OperatorError, OSError, UnicodeError):
            errors.append(f"Wyrit skills may be left in {client.name}. Remove the Wyrit skills under {client.skills}.")
        if errors:
            print(" ".join(errors), file=sys.stderr)
            failed = True
    if purge:
        try:
            for _, store, names in purge:
                for name in names:
                    store.delete(name)
        except CredentialError:
            raise OperatorError("Could not purge desktop credentials. Unlock the credential store and retry.") from None
    result = subprocess.run([uv, "tool", "uninstall", "wyrit"], stdin=subprocess.DEVNULL,
                            capture_output=True)
    if result.returncode:
        raise OperatorError("uv could not uninstall Wyrit. Run uv tool list to check the installation.")
    if args.purge:
        config.unlink(missing_ok=True)
        source_path(config).unlink(missing_ok=True)
        print(f"Purged config and install record at {config.parent}.")
        if loaded:
            print("Purged Wyrit entries in the configured desktop credential stores.")
        print("For credentials in an external store, remove them through that store.")
    else:
        print(f"Kept config at {config}.")
        if loaded:
            alias, kind = loaded.credentials.selection()
            location = f" at {dict(loaded.credentials.stores)[alias].path}" if kind == "file" else ""
            print(f"Kept credentials in the stores configured in that file. The default is {alias} ({kind}){location}.")
        else:
            print("Kept credentials in their existing stores.")
    print("Wyrit uninstalled.")
    return int(failed)


def build_parser():
    parser = argparse.ArgumentParser(prog="wyrit")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("setup", "console", "mcp", "status", "update", "doctor", "credentials", "uninstall"):
        command = commands.add_parser(name)
        command.add_argument("--config", type=Path)
        if name in {"setup", "console", "status", "doctor"}:
            command.add_argument("--port", type=console_port, default=4790)
        if name in {"setup", "console"}:
            command.add_argument("--no-open", action="store_true")
        if name in {"setup", "uninstall"}:
            command.add_argument("--yes", action="store_true")
        if name == "setup":
            command.add_argument("--print", dest="print_only", action="store_true")
        if name == "mcp":
            command.add_argument("--tools-from", choices=APPS)
        if name == "update":
            command.add_argument("--ref")
        if name == "uninstall":
            command.add_argument("--purge", action="store_true")
    demo = commands.add_parser("demo", help="Open the console with fictional data")
    demo.add_argument("--port", type=console_port, default=4790)
    demo.add_argument("--no-open", action="store_true")
    return parser


def main(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    if arguments and arguments[0] == "credentials":
        from .credentials.__main__ import main as credentials_main

        return credentials_main(arguments[1:], default_config=default_config, prog="wyrit credentials")

    parser = build_parser()
    args = parser.parse_args(arguments)

    try:
        if args.command == "demo":
            from .demo import demo

            return demo(args)
        args.config = (args.config if args.config is not None else default_config()).expanduser().resolve()
        if args.command == "mcp":
            from .mcp_server import main as mcp_main

            options = ["--config", str(args.config)]
            if args.tools_from:
                options.extend(["--tools-from", args.tools_from])
            return mcp_main(options)
        if args.command in {"status", "doctor"}:
            return status(args, doctor=args.command == "doctor")
        if args.command == "update":
            update(args.config, args.ref)
            for client in clients():
                client.change_skills("refresh")
            return 0
        return {"setup": setup, "console": console, "uninstall": uninstall}[args.command](args)
    except (OperatorError, ConfigError) as error:
        print(error, file=sys.stderr)
    except subprocess.TimeoutExpired:
        print("A command timed out. Check the client state before trying again.", file=sys.stderr)
    except (OSError, RuntimeError):
        print("Wyrit could not complete the command. Check file and executable access.", file=sys.stderr)
    except PackageNotFoundError:
        print("Wyrit install metadata is missing. Reinstall Wyrit.", file=sys.stderr)
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    sys.exit(main())
