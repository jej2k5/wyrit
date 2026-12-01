# Phase 52: How-to guides

Wyrit's docs explain what each part is (`docs/REFERENCE.md`, `docs/CONSOLE.md`, `docs/CREDENTIALS.md`, `docs/WORKLETS.md`), and `docs/QUICKSTART.md` gets someone started. Nothing yet walks a person through one specific job from start to finish. The operator asked for how-to guides (2026-12-01).

This phase is documentation only. Don't change code, tests other than doc tests, or any existing doc's meaning.

## Read first

- `docs/VOICE.md`: write in this voice, and follow its rules (no em dashes, the banned words).
- `PRODUCT.md`: who the reader is.
- The code and the existing docs. Every command, flag, button label, file path and message you write must match what Wyrit 0.3.0 actually does. Check commands against the argument parsers in `src/wyrit/cli*.py` and console labels against `src/wyrit/console/assets/`. If something isn't true of the code, leave it out.

## Write

One guide per file in `docs/how-to/`, plus `docs/how-to/README.md` listing them in the order a new user would need them, one line each. Link the index from `README.md` and `docs/QUICKSTART.md`.

Guides, by file name:

1. `install-and-connect.md`: install with `npx github:jej2k5/wyrit`, run `wyrit setup` for Claude Code, Codex, Claude Desktop or Cursor, restart the app, and check it with `wyrit status`.
2. `use-your-app-servers.md`: how Wyrit picks up the MCP servers the app already has, what "not used yet" and "not running" mean, how to exclude one (`[app_tools] exclude`), and how to mark an app tool read-only.
3. `add-a-server.md`: add a server in `wyrit.toml` or the console, with a credential reference for a header.
4. `store-a-credential.md`: store, test and rotate a credential, which store to pick, and how it reaches a server without ever entering the sandbox.
5. `allow-writes.md`: allow writes on one tool or a whole server in the console (Change, the confirm step, Undo), and the same in `wyrit.toml`. Say plainly what turning writes on lets an agent do.
6. `run-a-big-job.md`: how the agent should use Wyrit for multi-step, list or cross-server jobs, the `use-wyrit` skill, and how to check a run on the Runs page.
7. `record-and-approve-a-worklet.md`: record a repeatable job with the `record-a-worklet` skill, turn it into a worklet with `make-a-worklet`, review and approve it in the console, then run it by name.
8. `read-a-run.md`: find a run, read each call's outcome (succeeded, failed, blocked, outcome unknown), and what to do about an unknown outcome before retrying.
9. `pair-mcpxy.md`: optional pairing with MCPxy, and its live check, with the safety advice from `docs/CONSOLE.md`.
10. `update-and-uninstall.md`: `wyrit update` (with `--ref`), what `wyrit uninstall` and `--purge` remove, and what they ask first.
11. `troubleshoot.md`: `wyrit doctor`, the most common problems with their plain fixes (a server stuck connecting, a server down with a reason, writes denied, the app not showing Wyrit, the console not opening), and where the logs and run records live.

Each guide follows the same shape:
- **Title:** what you'll do, as a verb phrase, for example "Allow writes on one tool".
- **One line on when you'd need this.**
- **Before you start:** what must already be true.
- **Steps:** numbered, one action each, with the exact command or the exact console button.
- **Check it worked:** what you should see.
- **Undo:** how to reverse it, where that applies.
- **Related guides.**

Keep each guide short; 150 to 500 words is the target. Link to the reference docs for detail rather than repeating them. Use `wyrit demo` names (harbor-tickets, cedar-crm) for examples, never real servers or credentials.

## Tests

- The existing doc link test passes for every new file, with relative links and headings resolving.
- Add a test that every file in `docs/how-to/` is listed in `docs/how-to/README.md`, has the sections above, contains no em dash, and contains none of the banned words in `docs/VOICE.md`'s Rules.
- Every existing test still passes.

Produce the phase handoff, listing anything you left out because the code didn't support it.

**Files (operator note, 2026-12-01):** write every file as a regular file. buildctl refuses symlinks.
