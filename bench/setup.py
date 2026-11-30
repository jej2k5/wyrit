"""Set up local MCP servers and reviewed fixture worklets."""

import json
import os
from pathlib import Path
import sys

from src.wyrit.capabilities import Capability
from src.wyrit.worklets import Worklets

from .tasks import EMPTY_INPUT_SCHEMA, canonical


ROOT = Path(__file__).resolve().parent.parent


def server_env():
    """The Wyrit server's environment. MCP clients start stdio servers with a minimal
    environment, so the trusted host's Linux sandbox opt-in is passed on explicitly."""
    env = {"PYTHONPATH": str(ROOT / "src")}
    if os.environ.get("WYRIT_ENABLE_LINUX_SANDBOX") == "1":
        env["WYRIT_ENABLE_LINUX_SANDBOX"] = "1"
    return env


def approve_fixture_worklet(directory, task):
    definition = task["worklet"]
    capabilities = {}
    for name, tool in task["tools"].items():
        capability = Capability(
            f"bench.{name}", tool["description"], tool.get("input_schema", EMPTY_INPUT_SCHEMA),
            True, classification="write" if tool.get("write", False) else "read",
        )
        capabilities[capability.id] = capability
    worklets = Worklets(directory)
    worklets.propose(**definition, capabilities=capabilities, secrets=())
    name = definition["name"]
    pending = worklets.get(name, capabilities, ())
    worklets.change("approve", name, pending["revision"], "benchmark fixture", capabilities, ())


def mcp_config(directory, task, approach):
    fixture = directory / "fixture.json"
    fixture.write_text(canonical({"tools": task["tools"]}), encoding="utf-8")
    downstream = [str(ROOT / "bench" / "fixture_stdio.py"), str(fixture),
                  str(directory / "requests.jsonl")]
    if approach == "direct":
        servers = {"bench": {"command": sys.executable, "args": [*downstream, "--direct"]}}
    else:
        config = directory / "wyrit.toml"
        worklet_setting = ""
        if approach == "wyrit-worklet":
            approve_fixture_worklet(directory / "worklets", task)
            worklet_setting = "worklets_path = \"worklets\"\n"
        config.write_text(
            f'{worklet_setting}'
            'ledger_path = "runs.jsonl"\n[servers.bench]\ntransport = "stdio"\n'
            'namespace = "bench"\nexpose = "all"\ndeny_writes = true\n'
            f'command = {json.dumps(sys.executable, ensure_ascii=False)}\n'
            f'args = {json.dumps(downstream, ensure_ascii=False)}\n',
            encoding="utf-8",
        )
        servers = {"wyrit": {
            "command": sys.executable,
            "args": ["-m", "wyrit.mcp_server", "--config", str(config)],
            "env": server_env(),
        }}
    path = directory / "mcp.json"
    config = {"mcpServers": servers}
    path.write_text(canonical(config), encoding="utf-8")
    return path, config
