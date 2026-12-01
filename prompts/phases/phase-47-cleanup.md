# Phase 47: Cleanup before more people install it

Wyrit 0.2.0 is tagged. The phase 43 to 46 reviews left a short list of open items marked fix, and the operator found one more while tagging. Fix these and change nothing else. No new features.

## 1. Old host reports pile up

`app_tools.publish_app_inventory` writes one report file per host session, named by its `monitor_id` (a new uuid each session). Nothing deletes them. `app_inventories()` reads, parses and stats every one on each console poll (every 5 seconds), each `wyrit status` and each `wyrit doctor`.

- When a host shuts down cleanly, it keeps its last report only as long as it is needed to show "not running (last seen <time>)".
- Delete a report when it is stopped or its heartbeat has expired and it is older than a retention window, by default 24 hours. Keep the newest report for each app so "last seen" still works.
- Do the cleanup on the reading side too, so a crash or a killed process doesn't leave files forever.
- Two hosts must never delete each other's live report. Deleting a file another process just removed is not an error.

## 2. Uninstall stops halfway and deletes before it is sure

`wyrit uninstall` (`src/wyrit/cli.py`):

- **One failing app stops everything.** It calls `client.change(None)` and `client.change_skills("remove")` for each app without catching `OperatorError`, so one app's error (for example, Codex missing from PATH) skips the other apps, the skills and `uv tool uninstall`. Catch it for each app, print one plain line saying what was left and what to run, carry on, and exit non-zero at the end if anything was left.
- **`--purge` deletes credentials without listing them.** Before deleting anything, list the credential names (never values) that `--purge` will remove and ask, the same way setup asks. `--yes` skips the question. If the store can't be read or unlocked, stop before changing anything.
- **Order:** run every check that can fail (reading the config, opening the credential store, finding uv) before the first change.

## 3. One very long line from a server

`read_stdout` in `src/wyrit/configured_host.py` appends to its buffer until a newline arrives, with no limit. Cap a single line, by default 16 MB. When a server goes over it, end that server's session, mark it down with the reason "sent a message larger than 16 MB", and keep the other servers running.

## 4. Tests that depend on the machine

- **Real app settings leak into tests.** On the operator's Mac, `test_console.ConsoleTests.test_overview_empty_data` and `test_overview_projects_shared_ledgers_and_worklet_store` fail because Wyrit reads the operator's real `~/.claude.json`, `~/.codex/config.toml` and Claude Desktop settings (7 servers). They pass with an empty HOME. Every test that can reach app settings must run with a temporary HOME, `CODEX_HOME` and `CLAUDE_CONFIG_DIR`. A shared test helper or base class is fine. The whole suite must give the same result on a machine with real app settings as on a clean one.
- **A check that only runs with the sandbox.** In `tests/test_app_tools.py`, the check that a script mentioning the `ALLOWED_PATHS` value is not blocked runs only inside `if not _unsupported_reason()`. Test the source scanner directly so the check always runs. Keep the sandbox version too.
- **The accessibility check is skipped by default.** The browser accessibility test in `tests/test_console.py` is skipped unless `WYRIT_BROWSER_TEST` is set, and it doesn't cover the "not running" labels. Add an offline check that always runs (for example, a Node rendering test like the existing ones) covering the empty states and the "not running (last seen ...)" labels: each has visible text and an accessible name. Keep the browser test.
- **A test that passes for the wrong reason.** The end-to-end redaction test puts a `ghp_`-shaped value under `GITHUB_PAT`, so it passes even if name matching breaks. Use a value that matches no credential pattern, built at runtime, so only the `PAT` name rule redacts it.

Every message is plain words.

## Tests

Offline, with a fake clock and fake process checks. Assert:

- Stopped and expired reports older than the window are deleted. A live report and the newest report for each app are kept. Two hosts don't delete each other's live report.
- Uninstall with one app failing still removes the other apps' entries and the skills, runs `uv tool uninstall`, names what was left, and exits non-zero.
- `--purge` lists the credential names, deletes nothing when the answer is no, and deletes nothing when the store can't be opened.
- A server that sends one line over the cap is marked down with that reason, and another server keeps working.
- The two console tests pass with a fake HOME that holds real-looking app settings.
- Every existing test still passes.

Update `docs/REFERENCE.md` for the uninstall behaviour and the report retention window. Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
