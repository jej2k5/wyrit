# Wyrit quickstart

## Install and set up

Install Node.js, npm, Git, and Claude Code first. On Linux, follow the [native sandbox verification handoff](HANDOFF_PHASE_19.md) before running agent scripts.

```sh
npx github:jej2k5/wyrit --no-open
```

Accept the Claude Code registration and skills if the installer offers them. If the installer asks you to add Wyrit to PATH, follow its instructions and open a new terminal before continuing. Run setup again if you skipped registration.

```sh
wyrit setup --no-open
```

## Add a local MCP server

The following server implements one read-only MCP tool. The commands use a separate Python environment for the downstream server. Run this block once in a POSIX shell with Python 3.11 or later.

```sh
cd "${XDG_CONFIG_HOME:-$HOME/.config}/wyrit"
python3 -m venv .venv
.venv/bin/python -m pip install mcp
cat > hello_mcp.py <<'PY'
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

server = FastMCP("hello")

@server.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
def greet(name: str) -> dict[str, str]:
    return {"greeting": f"Hello, {name}!"}

if __name__ == "__main__":
    server.run()
PY
cat >> wyrit.toml <<TOML

[servers.hello]
namespace = "hello"
transport = "stdio"
command = "$PWD/.venv/bin/python"
args = ["$PWD/hello_mcp.py"]
expose = ["greet"]
TOML
```

## Run a task and find it

Start the console from the configuration directory.

```sh
cd "${XDG_CONFIG_HOME:-$HOME/.config}/wyrit"
wyrit console --config wyrit.toml
```

Open **Servers** and check that `hello` is connected. Open a second terminal, start Claude Code from the same directory, and check that Wyrit is connected.

```sh
cd "${XDG_CONFIG_HOME:-$HOME/.config}/wyrit"
claude
```

In Claude Code, run `/mcp` to check the connection. Then paste this task and allow the Wyrit tool calls when prompted.

> Use Wyrit's search tool to find hello.greet. Use Wyrit's execute tool to call hello.greet with name Ada. Return the greeting.

Wyrit returns `Hello, Ada!`. In **Runs**, open the newest row to see the source and the `SUCCEEDED` action. After editing the config, select **Reload file** in the console and start a fresh Claude Code session.

Continue to [Worklets](WORKLETS.md) to record and approve a script built from this tool.
