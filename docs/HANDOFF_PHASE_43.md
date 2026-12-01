# Phase 43 handoff

Wyrit reads supported MCP servers from the app that launches it. Setup adds the app name to each registration and upgrades matching older entries. App servers start with writes denied. A server in `wyrit.toml` takes precedence when names match.

The console shows the source, discovered tools, and write policy last reported by each app’s Wyrit process. `wyrit status` and `wyrit doctor` show import counts and skip reasons after the app connects.

## Operator live check

1. Run `wyrit setup` again. Accept the registration and skill updates.
2. Restart the apps.
3. In Claude Code, ask Wyrit to do a small read-only job using two tools from an MCP server that Claude Code already has.
4. Open **Runs** in the Wyrit console. Confirm the run lists both calls.
5. Ask Claude Code to do a read-only job over 20 items without mentioning Wyrit. Check **Runs** for the job. Repeat with `/use-wyrit` and confirm the job appears in **Runs** each time you invoke the skill.

The live check is pending. The offline tests use temporary app config files and a fake stdio server.
