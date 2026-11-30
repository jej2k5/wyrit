# Phase 45: App servers in the counts, with reasons and read-only tools

On 2026-11-30 the operator opened the console after phase 43. The Servers page listed the three servers Wyrit takes from Claude Code:

| Server | Status | Tools |
|---|---|---|
| `rea` | Connecting, and stayed there | none |
| `debate-relay` | Connected | every tool shown as "write denied" |
| `buildctl-discover` | Down | none |

Three things were wrong. Fix them and change nothing else.

1. **The counts ignore app servers.** The status counters at the top of the Servers page (Connected 0, Connecting 0, Pending reload 0, Down 0, Disabled 0), the Overview health strip ("0 connected · 0 exposed capabilities") and `wyrit status` / `wyrit doctor` ("0 servers configured") count only servers in `wyrit.toml`.
   - Count app servers in all of them, using the health the running host reported for each one.
   - `wyrit status` names each server with its source and health, for example "rea from Claude Code: connecting".
   - The total says where the servers come from: "3 servers: 0 in wyrit.toml, 3 from Claude Code".
   - If no app has started Wyrit since the app's settings last changed, say "not used yet" for those servers. Don't show a count that looks like zero.
2. **A stuck or down server gives no reason.** When a server, from an app or from `wyrit.toml`, is down or has been connecting for longer than its startup timeout, show the plain reason Wyrit got. Examples: the command was not found, it exited with a code and a short excerpt of its stderr, it timed out after N seconds, or the handshake failed.
   - Redact the excerpt with the same rules as every other secret.
   - Show the reason on the Servers page and in `wyrit status` and `wyrit doctor`.
   - A doctor failure names one thing to try.
3. **Read-only tools look like writes.** An app server's tools that carry no `readOnlyHint` count as writes. That is the safe default, so `debate-relay`'s `debate_inbox`, `debate_status` and `debate_transcript` were all denied.
   - Let the operator mark an app server's tools as read-only on the console's Servers page or Capabilities and policy page. Allow one tool at a time, and also a "mark the selected tools read-only" action.
   - Store the choice in `wyrit.toml` under the server's name without editing the app, for example `[app_tools.policy."debate-relay".tools.debate_inbox] classification = "read"`. Validate it like existing per-tool policy.
   - A tool the server marks `readOnlyHint: true` (and not `destructiveHint`) is already read, so keep that.
   - Writes stay denied by default. Marking a tool read-only never allows writes.
   - Keep the setting if the server is removed from the app, and show it as unused.

Every message is plain words.

Tests (offline, fake app config and fake stdio servers, including one that never answers and one that exits at once with stderr). Assert:
- The counters, the Overview strip and `wyrit status` include app servers by health, and status names them.
- "Not used yet" shows before any app host has run.
- A server that never answers shows a timeout reason after its startup timeout.
- A server that exits shows its exit code and a redacted stderr excerpt. Build a fake token at runtime and check it never appears.
- Marking a tool read-only writes only that setting to `wyrit.toml`, never touches the app's file, and makes the tool callable as a read, while writes stay denied.
- A `readOnlyHint` tool is read without any setting.
- Every existing test still passes.

Produce the phase handoff, with the operator's console check.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
