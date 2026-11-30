# Phase 43: Use the tools the app already has

Today Wyrit serves only the MCP servers listed in its own `wyrit.toml`. So a new user installs Wyrit, registers it with Claude Code, Codex or Claude Desktop, and then has to set up all their servers again in Wyrit.

The operator decided (2026-11-30) that Wyrit stays one tool inside each app. It should use the servers the app it is running in already has. Nothing is copied into Wyrit, nothing moves, and nothing in the app changes. The app keeps showing those tools directly too, which the operator accepts. Small calls go direct, big jobs go through one Wyrit script.

## Which app Wyrit is running in

- `wyrit setup` writes the app into each registration it creates: `mcp --config <path> --tools-from <app>`, where `<app>` is `claude-code`, `codex`, `claude-desktop` or `cursor`.
- When setup finds an existing Wyrit entry from an earlier version (the same path and config, with no `--tools-from`), it updates that entry to add the flag. Today it refuses a different existing entry, and that refusal still applies to anything else.
- Cross-check against the name the app sends when it starts Wyrit (MCP `initialize` `clientInfo.name`). The operator recorded on 2026-11-30:
  - Claude Code 2.1.325 sends `claude-code`.
  - Codex 0.166.0 sends `codex-mcp-client`.
  - Claude Desktop is not recorded.
- `--tools-from` always wins. If the sent name clearly belongs to a different app, add one plain line to `wyrit status` and the run feed. With no flag, use the sent name if it is one of the recorded names, and otherwise use no app tools and say why.

## Reading the app's servers

Read them fresh each time Wyrit starts or reloads its config. Never write them anywhere.

- **Claude Code:**
  - `mcpServers` in `~/.claude.json` (or `$CLAUDE_CONFIG_DIR/.claude.json`), which are the user-level servers.
  - The `mcpServers` of the `projects` entry for Wyrit's working directory, which are local servers.
  - Servers from `.mcp.json` in the working directory, but only those approved in that project's `enabledMcpjsonServers`, and none in `disabledMcpjsonServers`.
  - Skip any server named in that project's `disabledMcpServers`.
- **Codex:** `[mcp_servers.*]` in `$CODEX_HOME/config.toml` (default `~/.codex/config.toml`). Skip `enabled = false`.
- **Claude Desktop:** `mcpServers` in its `claude_desktop_config.json`, at the per-platform path setup already uses.
- **Cursor:** `mcpServers` in `~/.cursor/mcp.json`.

Each server becomes a Wyrit server under its own name, with these rules:

- **Writes start off,** as they do for every server.
- **`wyrit.toml` wins on names.** A server there with the same name wins over the app's, and status says so.
- **Supported forms:**
  - stdio servers (`command`, `args`, `env`).
  - Streamable HTTP servers with a URL and plain headers, or a header from an environment variable (Codex's `bearer_token_env_var`).
- **Skip, and list with a plain reason:**
  - Wyrit itself: any entry that runs the installed `wyrit` or `wyrit mcp`.
  - Servers that sign in through the app (remote servers with no header, which rely on the app's own login).
  - Servers bundled with the app, meaning a command inside the app's own install or plugin folders, such as Codex's `codex_app` and `node_repl` under `~/.codex/plugins` or `/Applications/ChatGPT.app`.
  - SSE, WebSocket and any other transport Wyrit can't speak.
  - Anything that fails validation.

## Secrets stay in the app's file

Values in an app server's `env` or headers are often tokens.

- Hold them only in the running host's memory.
- Pass `env` only to that server's process. Never put them in `wyrit.toml`, the run log, captures, recordings, the console, status or doctor output, or error messages.
- Show them as "set in Claude Code", or whichever app it is.
- Expand `${VAR}` references from Wyrit's own environment.
- Apply the same redaction and credential-pattern checks as existing secrets.
- The guest never sees any of it.

## A skill that says when to use Wyrit

The app still shows its tools directly, so the agent needs a clear rule for when to go through Wyrit instead. Ship a third skill beside `record-a-worklet` and `make-a-worklet`.

- **Location:** `src/wyrit/skills/use-wyrit/SKILL.md`, in Agent Skills format. Its front-matter description is what makes the agent load it: "Use when a job needs more than a few tool calls, loops over a list, or combines tools from more than one server."
- **What the body tells the agent, in plain instructions:**
  - **Use Wyrit for:** jobs of more than about three tool calls, anything over a list ("all open issues", "every account"), anything that combines two servers, and any change, so it is checked against the write policy and recorded.
  - **Go direct for:** a single quick lookup.
  - **Look for an approved worklet first,** and run it by name if one fits.
  - **Otherwise, work in two steps:** use `search` to find the tools, then write one `execute` script for the whole job.
  - **Suggest recording** when the job looks like it will come back, using the `record-a-worklet` skill.
  - **Never put a credential** in a script.
- **Prompt:** serve it as the MCP prompt `use_wyrit` too.
- **Install:** `wyrit setup` installs it for Claude Code and Codex the same way as the other two skills: ask first, `--yes`, `--print`, and a second run does nothing. Status, doctor, update and uninstall cover it.
- **Wyrit's tool description:** sharpen the `execute` description to match, saying it is for multi-step, list and cross-server jobs.

## Control

`wyrit.toml` gets an optional table:

```toml
[app_tools]
enabled = true
exclude = ["name"]
```

`enabled` defaults to true. `exclude` keeps named servers out.

## Where you see it

- **`wyrit status` and `wyrit doctor`:** "Using N servers from Claude Code. Skipped M," with each skip and its reason.
- **The console's Servers page:** each server's source, for example "from Claude Code", with its tools and policy. App servers are not edited in Wyrit. The page says to change them in the app.
- **Docs:** README, `docs/QUICKSTART.md` (no server setup needed when the app already has servers), `docs/REFERENCE.md` (`--tools-from`, `[app_tools]`) and `docs/CONSOLE.md`.

Every message is plain words.

## Tests (offline)

Use fake app config files in a temporary HOME, `CODEX_HOME` and `CLAUDE_CONFIG_DIR`, and fake stdio servers. Assert:

- **Claude Code:**
  - Wyrit loads user, local and approved `.mcp.json` servers.
  - It skips disabled and unapproved ones.
- **Codex:** it skips `enabled = false` and the bundled servers.
- **Claude Desktop and Cursor:** they load.
- **Skips:** Wyrit's own entry, servers that sign in through the app, and unsupported transports are skipped, each with its reason.
- **Names:** `wyrit.toml` wins a name clash.
- **Secrets:**
  - An inline `env` token reaches the server process.
  - Build that token at runtime, as noted below.
  - It never appears in the ledger, captures, console responses, status output or saved files.
- **Which app:**
  - `--tools-from` picks the app.
  - The `clientInfo` fallback works for `claude-code` and `codex-mcp-client`.
  - An unknown name with no flag uses no app tools and says why.
- **Setup:** it adds `--tools-from` to an earlier Wyrit entry and is otherwise a no-op the second time.
- **Control:** `[app_tools] enabled = false` and `exclude` work.
- **Reload:** it picks up a server added to the app's file.
- **The `use-wyrit` skill:** it parses (front matter with `name` and `description`), matches the `use_wyrit` MCP prompt, and installs, updates and uninstalls like the other two skills.
- **Existing tests:** every one still passes.

Produce the phase handoff, with the operator's live check:

1. Run `wyrit setup` again.
2. Restart the apps.
3. In Claude Code, ask for a small job across two tools from a server Claude Code already has, through Wyrit.
4. Confirm the run in the console's Runs page.
5. Give Claude Code a job over 20 items without mentioning Wyrit, and check in Runs whether it went through Wyrit. Then try `/use-wyrit` and check that it always does.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
