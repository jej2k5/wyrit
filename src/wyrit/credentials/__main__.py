"""Operator CLI for the trusted host's credential stores."""

import argparse
import getpass
from pathlib import Path
import sys
import warnings

from anyio.from_thread import start_blocking_portal

from . import CredentialError, Reference, valid_name
from ..configured_host import ConnectionTestError, ConfiguredHost
from ..host_config import ConfigError, load_config


def _aliases(config):
    credentials = config.credentials
    aliases = {name for name, _ in credentials.stores} | {credentials.default}
    aliases.update(credentials.selection(ref.store)[0] for _, ref in _references(config))
    return sorted(aliases)


def _references(config):
    for server in config.servers:
        for _, reference in server.headers:
            if isinstance(reference, Reference):
                yield server.name, reference


def _referencing(config, alias, name):
    # Aliases of the same desktop type share one native Wyrit namespace.
    _, kind = config.credentials.selection(alias)
    return sorted({
        server for server, ref in _references(config)
        if config.credentials.selection(ref.store)[1] == kind and (
            ref.name.casefold() == name.casefold() if kind == "wincred" else ref.name == name
        )
    })


def _checked_store(credentials, alias, *, writable=False):
    store = credentials.open(alias)
    if writable and not store.writable:
        raise CredentialError(f"Credential store {alias!r} is read-only")
    available, reason = store.available()
    if not available:
        raise CredentialError(f"Credential store {alias!r}: {reason}")
    return store


def _read_value():
    if sys.stdin.isatty():
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                return getpass.getpass("Credential value: ")
        except (getpass.GetPassWarning, EOFError, OSError):
            raise CredentialError("Could not read credential from a hidden prompt") from None
    return sys.stdin.read().removesuffix("\n")


def _stores(config):
    for alias in _aliases(config):
        _, kind = config.credentials.selection(alias)
        try:
            store = config.credentials.open(alias)
        except CredentialError as error:
            print(f"{alias}\t-\t-\t{error}")
            continue
        available, reason = store.available()
        print(f"{alias}\t{kind}\t{'writable' if store.writable else 'read-only'}"
              f"\t{'available' if available else reason}")


def _list(config, selected):
    print("Name\tStore\tFingerprint\tUpdated (UTC)\tReferencing servers")
    failed = False
    for alias in _aliases(config) if selected is None else [selected]:
        try:
            store = _checked_store(config.credentials, alias)
            names = store.names()
            if names is None:
                print(f"{alias}: listing is unsupported", file=sys.stderr)
                continue
            for name in names:
                item = store.metadata(name)
                if item is None:
                    continue
                updated = item.updated.isoformat() if item.updated else "-"
                servers = ", ".join(_referencing(config, alias, name)) or "-"
                print(f"{name}\t{alias}\t{item.fingerprint}\t{updated}\t{servers}")
        except CredentialError as error:
            print(error, file=sys.stderr)
            failed = True
    return int(failed)


def _test(config, name):
    server = next((item for item in config.servers if item.name == name), None)
    if server is None:
        raise ConfigError("Unknown server")
    with start_blocking_portal() as portal:
        host = ConfiguredHost(portal)
        host.test_connection(server, config.secrets, config.credentials)
    print("Connection succeeded")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # A user may mistakenly enter a value as an extra argument.
        super().error("Invalid arguments. Use --help for the command syntax.")


def _parser(default_config=Path("wyrit.toml"), prog="python -m wyrit.credentials"):
    parser = _Parser(prog=prog)
    parser.add_argument("--config", type=Path, default=default_config)
    commands = parser.add_subparsers(dest="action", required=True)
    for action in ("stores", "set", "list", "test", "rm"):
        command = commands.add_parser(action)
        command.add_argument("--config", type=Path, default=argparse.SUPPRESS)
        if action in ("set", "list", "rm"):
            command.add_argument("--store")
        if action in ("set", "test", "rm"):
            command.add_argument("name")
        if action == "rm":
            command.add_argument("--force", action="store_true")
    return parser


def main(argv=None, *, default_config=Path("wyrit.toml"), prog="python -m wyrit.credentials"):
    args = _parser(None if callable(default_config) else default_config, prog).parse_args(argv)
    try:
        try:
            path = args.config if args.config is not None else default_config()
        except ConfigError as error:
            print(error, file=sys.stderr)
            return 1
        config = load_config(path, resolve_environment=args.action == "test",
                             test_server=args.name if args.action == "test" else None)
        if args.action == "stores":
            _stores(config)
        elif args.action == "list":
            return _list(config, args.store)
        elif args.action == "test":
            _test(config, args.name)
        else:
            if not valid_name(args.name):
                raise CredentialError("Invalid credential name")
            alias, _ = config.credentials.selection(args.store)
            store = _checked_store(config.credentials, alias, writable=True)
            if args.action == "set":
                value = _read_value()
                if not value:
                    raise CredentialError("Credential value is empty")
                store.set(args.name, value)
            else:
                servers = _referencing(config, alias, args.name)
                if servers and not args.force:
                    raise CredentialError("Credential is referenced by " + ", ".join(servers))
                store.delete(args.name)
    except ConnectionTestError as error:
        print(f"Connection failed: {error.error_class}", file=sys.stderr)
        return 1
    except (ConfigError, CredentialError) as error:
        prefix = f"{type(error).__name__}: " if args.action == "test" else ""
        print(prefix + str(error), file=sys.stderr)
        return 1
    except Exception as error:
        print(f"Credential command failed: {type(error).__name__}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
