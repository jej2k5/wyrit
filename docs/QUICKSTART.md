# Wyrit quickstart

## Install and set up

Install Node.js, npm, Git, and either Claude Code or Codex first. On Linux, follow the [Linux sandbox verification guide](LINUX.md) before running agent scripts.

```sh
npx github:jej2k5/wyrit --no-open
```

Accept the registration and skills for Claude Code or Codex if the installer offers them. If the installer asks you to add Wyrit to PATH, follow its instructions and open a new terminal before continuing. Run setup again if you skipped registration.

```sh
wyrit setup --no-open
```

To register with Codex manually, replace both example paths with your installed Wyrit launcher and config file.

```sh
codex mcp add wyrit -- /absolute/path/to/wyrit mcp --config /absolute/path/to/wyrit.toml --tools-from codex
```

Restart your app after setup. If it already has supported MCP servers, you can use them through Wyrit without adding any servers to `wyrit.toml`. Ask the agent to use Wyrit for a read-only job that needs several calls, then open **Runs** in the console to see the calls.

## Add a local MCP server if you need one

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

Check the status line, then open **Servers** and check that `hello` is connected. App servers appear under **From your apps** after setup. On a phone, use **Console page** to switch pages. Open a second terminal and start Claude Code or Codex from the same directory.

```sh
cd "${XDG_CONFIG_HOME:-$HOME/.config}/wyrit"
claude
```

If you use Codex, run `codex` in place of `claude`. In either client, run `/mcp` to check the connection. Then paste this task and allow the Wyrit tool calls when prompted.

> Use Wyrit's search tool to find hello.greet. Use Wyrit's execute tool to call hello.greet with name Ada. Return the greeting.

Wyrit returns `Hello, Ada!`. In **Runs**, open the newest row to see the source and the call marked **Succeeded**. After editing the config, select **Reload** in the console and start a fresh client session.

Continue to [Worklets](WORKLETS.md) to record and approve a script built from this tool.

For write settings, limits, and worklet review, see the [Console guide](CONSOLE.md). Run `wyrit demo` to try those flows with fictional data.

See the [how-to guides](how-to/README.md) for specific tasks.
