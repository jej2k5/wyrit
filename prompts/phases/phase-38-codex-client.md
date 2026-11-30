# Phase 38: Codex as an MCP client

`wyrit setup` finds Claude Code, Claude Desktop and Cursor (`src/wyrit/cli_clients.py`). Codex can run Wyrit too, but today someone has to add it by hand with `codex mcp add`. Make Codex a first-class client everywhere the other three are: setup, status, doctor, update and uninstall.

- **Finding Codex:** Codex is present when the `codex` command is on PATH or `$CODEX_HOME/config.toml` (default `~/.codex/config.toml`) exists. Use the `codex` command to change its MCP servers, the same way Claude Code goes through `claude mcp`. Never edit `config.toml` directly.
- **Registering:** after a `y`, run `codex mcp add wyrit -- <absolute path of the installed wyrit> mcp --config <config path>`. `--yes` registers without asking. `--print` changes nothing and prints that exact command.
  - Before adding, check what Codex already has (`codex mcp get wyrit`, or `codex mcp list` if `get` isn't available). If Codex already has the same entry, do nothing. If it has a different `wyrit` entry, stop and say exactly what to run to remove it, as setup already does for Claude Code.
  - Never register `npx` or a temporary path.
- **Skills:** Codex reads skills from `$CODEX_HOME/skills/<name>/SKILL.md` (default `~/.codex/skills/`). Offer to install `record-a-worklet` and `make-a-worklet` there, the same way setup offers them for Claude Code: ask first, `--yes` to accept, `--print` to show the paths, and a second run does nothing.
  - `update` refreshes the skills there.
  - `uninstall` removes only the skill folders setup installed.
- **Status and doctor:** list Codex with whether Wyrit is registered and whether the skills are installed. A failure names the one command that fixes it.
- **Uninstall:** asks, then `codex mcp remove wyrit`. It removes only Wyrit's entry.
- **Docs:** add Codex wherever the README, `docs/QUICKSTART.md` and `docs/REFERENCE.md` list clients, including the manual command for someone who skips setup.

Every message is plain words.

Tests (offline). Use a fake `codex` executable first on PATH that records its arguments and keeps a small state file of its MCP servers, plus a temporary HOME and `CODEX_HOME`. Assert:
- Codex is found by the command alone and by the config file alone.
- Setup asks, then registers the installed path with `mcp --config <path>` after a yes, and skips after a no.
- `--yes` registers without asking. `--print` runs no changing command and prints the exact line.
- A second run is a no-op.
- A different existing `wyrit` entry stops setup with the fix.
- Skills install once into `CODEX_HOME/skills` and are refreshed by update.
- Uninstall removes only Wyrit's entry and only the skills setup installed.
- `doctor` reports a missing registration with the fix.
- Setup never writes to `config.toml` itself.

The existing client tests still pass. Produce the phase handoff, with the exact commands to try it on a machine with Codex installed.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
