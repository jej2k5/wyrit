"""Generate and check the CLI and configuration tables in the operator reference."""

import argparse
import asyncio
from dataclasses import MISSING, fields
from pathlib import Path
import sys
import unittest

from src.wyrit import host_config as config
from src.wyrit.budgets import DEFAULTS
from src.wyrit.cli import build_parser, default_config
from src.wyrit.configured_host import ConfiguredHost
from src.wyrit.credentials.__main__ import _parser as credentials_parser
from src.wyrit.credentials import Credentials, StoreConfig
from src.wyrit.invocation import CALL_CODES
from src.wyrit.mcp_server import create_server
from src.wyrit.worklets import Worklets


REFERENCE = Path(__file__).resolve().parents[1] / "docs" / "REFERENCE.md"
START = "<!-- Generated reference start -->"
END = "<!-- Generated reference end -->"


def parser_rows(parser):
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for child in action.choices.values():
                yield from parser_rows(child)
    options = [flag for action in parser._actions for flag in action.option_strings]
    positional = [action.metavar or action.dest.upper() for action in parser._actions
                  if not action.option_strings and not isinstance(action, argparse._SubParsersAction)]
    yield parser.prog, " ".join(positional) or "None", ", ".join(options)


def defaults(model, *, names=None):
    result = {}
    for row in fields(model):
        if names is None or row.name in names:
            if row.default is not MISSING:
                result[row.name] = row.default
            elif row.default_factory is not MISSING:
                result[row.name] = row.default_factory()
    return result


def config_rows():
    required = "Required"
    groups = [
        ("", config.CONFIG_KEYS | {config.LEGACY_WORKLETS_KEY}, {
            **defaults(config.HostConfig, names=config.CONFIG_KEYS), "servers": {},
            "ledger_path": "Wyrit state directory / runs.jsonl",
            "worklets_path": "Worklets disabled",
            "credentials": "{}", "app_tools": "{}",
            config.LEGACY_WORKLETS_KEY: "Unset. Deprecated alias for worklets_path",
        }),
        ("app_tools.", config.APP_TOOLS_KEYS, {"enabled": True, "exclude": [], "policy": {}, "secret_keys": []}),
        ("servers.NAME.", config.SERVER_KEYS | set().union(*config.TRANSPORT_KEYS.values()), {
            **defaults(config.ServerConfig), "expose": required, "command": "Required for stdio",
            "url": "Required for HTTP", "headers": {},
        }),
        ("servers.NAME.capabilities.TOOL.", config.POLICY_KEYS, {
            "deny_writes": "Inherit server policy",
            "classification": "Read when readOnlyHint is true and destructiveHint is false or absent. Otherwise write",
        }),
        ("servers.NAME.headers.HEADER.", config.REFERENCE_KEYS | config.ENV_HEADER_KEYS, {
            "prefix": "", "store": "credentials.default", "field": "Store default or entire value",
            "secret": "Required for store references", "env": "Required for environment references",
        }),
        ("credentials.", config.CREDENTIAL_KEYS, {**defaults(Credentials), "stores": {}}),
        ("credentials.stores.NAME.", config.STORE_KEYS | set().union(*config.STORE_OPTIONS.values()), {
            **defaults(StoreConfig), "type": required, "path": "File store uses /run/secrets. Vault uses an empty path",
            "region": "Required for AWS", "project": "Required for GCP", "vault_url": "Required for Azure",
            "address": "Required for Vault", "vault": "Required for 1Password",
            "field": "Required for Vault. 1Password uses password",
            "token_file": "Required for Vault unless using AppRole",
            "role_id": "Required for Vault AppRole", "secret_id_file": "Required for Vault AppRole",
            "service_account_token_file": "Unset. 1Password uses desktop integration",
            "items": {},
        }),
        ("limits.", DEFAULTS.keys(), DEFAULTS),
        ("servers.NAME.limits.", DEFAULTS.keys(), dict.fromkeys(DEFAULTS, "Inherit global limit")),
    ]
    for prefix, keys, values in groups:
        for key in sorted(keys):
            value = values.get(key, required)
            if value == ():
                value = "[]"
            elif value is None:
                value = "Unset"
            elif value == "":
                value = '""'
            elif isinstance(value, bool):
                value = str(value).lower()
            yield prefix + key, str(value)


def generated():
    base = build_parser()
    credentials = credentials_parser(default_config(), prog="wyrit credentials")
    commands = {name: (positional, flags) for parser in (base, credentials)
                for name, positional, flags in parser_rows(parser)}
    rows = ["## Command flags", "", "| Command | Arguments | Flags |", "| --- | --- | --- |"]
    rows.extend(f"| `{name}` | {positional} | `{flags}` |"
                for name, (positional, flags) in sorted(commands.items()))
    rows.extend(["", "## Configuration keys", "", "| Key | Default |", "| --- | --- |"])
    rows.extend(f"| `{key}` | {value} |" for key, value in config_rows())
    return "\n".join(rows)


class ReferenceTests(unittest.TestCase):
    def test_command_and_config_tables(self):
        tables = REFERENCE.read_text().split(START)[1].split(END)[0].strip()
        self.assertEqual(tables, generated(), "Run PYTHONPATH=tests:. python -m test_reference --write to update the tables.")

    def test_mcp_tools_prompts_and_call_codes_are_documented(self):
        host = ConfiguredHost(None)
        host._worklets = Worklets(Path("worklets"))
        server = create_server(host)
        tools = asyncio.run(server.list_tools())
        prompts = asyncio.run(server.list_prompts())
        reference = REFERENCE.read_text()
        for item in [*(entry.name for entry in tools), *(entry.name for entry in prompts), *CALL_CODES]:
            with self.subTest(item=item):
                self.assertIn(f"| `{item}` |", reference)


if __name__ == "__main__":
    if sys.argv[1:] == ["--write"]:
        prefix, rest = REFERENCE.read_text().split(START)
        suffix = rest.split(END)[1]
        REFERENCE.write_text(prefix + START + "\n\n" + generated() + "\n\n" + END + suffix)
    else:
        unittest.main()
