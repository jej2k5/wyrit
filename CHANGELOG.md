# Changelog

## 0.3.0 (unreleased)

- The console has a shared status line, page tabs, a phone menu, and light and dark themes. Overview and Servers show recent calls in Live activity.
- Servers show which tools can write. Turning writes on requires confirmation, and saved write changes offer Undo for 10 seconds. Remove actions are under More and open a confirmation dialog. For a server, it lists the tools agents will lose.
- Credentials, Tools and writes, Worklets, Runs, and MCPxy pairing use plain labels. Phone layouts stack tables and give controls larger touch targets.
- The fictional demo tours show write confirmation and Undo, worklet review, and run and recording details.
- `wyrit demo` no longer reads your own app settings. Before, it listed the names of servers from your Claude Code, Codex and Claude Desktop settings next to the fictional ones.

## 0.2.1

- Wyrit removes old app session reports while keeping live reports and the newest report for each app.
- Uninstall finishes its cleanup attempts and asks before purging desktop credentials.
- An oversized message stops the affected local server session. Calls without a reply keep their unknown outcome.
- Console tests use isolated app settings.

## 0.2.0

- Wyrit uses supported MCP servers already configured in Claude Code, Claude Desktop, Cursor, and Codex. App servers start with writes blocked. The release adds the `use-wyrit` skill.
- The console and command-line status include app server health and reasons for startup failures. Servers from ended sessions appear as not running.
- The Servers page can mark eligible app tools read-only. Credential checks match parts of environment variable names, so ordinary settings such as `PYTHONPATH` remain usable.

## 0.1.0

- First tagged release. Install from GitHub, connect an agent app, and run JavaScript tool calls in Wyrit's sandbox. The host manages credentials, write settings, and run records.
- The console shows runs and recordings, supports worklet review, and includes a fictional demo.
