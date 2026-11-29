# Phase 30 handoff

Run these commands from the local checkout on macOS or Linux. Use a shell with `uv` and a current Node.js on PATH. On Linux, follow the [sandbox verification steps](HANDOFF_PHASE_19.md) before enabling guest execution.

```sh
uv tool install --reinstall .
uv tool update-shell
```

Open a new shell if it needs the PATH change. Use a scratch config path to keep the default Wyrit config untouched.

```sh
trial="$(mktemp -d)"
wyrit setup --config "$trial/wyrit.toml" --print
wyrit setup --config "$trial/wyrit.toml" --no-open
wyrit credentials --config "$trial/wyrit.toml" stores
wyrit console --config "$trial/wyrit.toml"
```

Setup prompts before changing your real MCP client settings. Choose `n` to skip registration, or choose `y` in a test account to try it. While the console runs, use another terminal with the same config path to run `wyrit status --config /absolute/path/to/wyrit.toml` and `wyrit doctor --config /absolute/path/to/wyrit.toml`. Status reads live server health from the console for that config. Use the same `--port` for status and doctor if you changed the console port.

```sh
wyrit mcp --config "$trial/wyrit.toml" </dev/null
wyrit update --config "$trial/wyrit.toml"
wyrit uninstall --config "$trial/wyrit.toml"
```

MCP exits quietly when stdin closes. Update reinstalls from the local checkout because that is the recorded source. A Git-based install accepts `wyrit update --ref TAG_OR_COMMIT`. Uninstall prompts before removing user-level MCP registrations. It keeps config and credentials by default. `--purge` removes the selected config, its install record, and Wyrit entries in configured desktop credential stores. Delete external credentials through their own store.

With the default config path, the Phase 31 installer can hand off to `wyrit setup`. Setup runs the console in the foreground and opens a browser. `wyrit setup --no-open` returns after setup. `wyrit console --no-open` runs the console without opening a browser.

Client registration uses Claude Code user scope, the Claude Desktop config on macOS and Windows, and Cursor's global config. A change to an existing config creates a sibling `.bak.*` file first. [Claude Code settings](https://code.claude.com/docs/en/settings), [Claude Desktop paths](https://py.sdk.modelcontextprotocol.io/get-started/real-host/), [Cursor MCP configuration](https://cursor.com/docs/mcp).

Run the offline suite with `python -m unittest discover -s tests`.
