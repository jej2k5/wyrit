# Phase 39: Codex edge cases

The phase 38 review passed Codex support but marked two findings as fix. Fix both and change nothing else.

1. **Uninstall gets stuck when the `codex` command is gone** (`src/wyrit/cli.py`, `src/wyrit/cli_clients.py`). If Codex is found only by its config file because the `codex` command has been removed, `wyrit uninstall` stops with "Restore the codex command." and names nothing to run. Uninstall must never be blocked by a missing client program.
   - When the `codex` command is missing, skip the Codex registration step. Say in plain words that Wyrit's entry may still be in `<path to config.toml>` under `[mcp_servers.wyrit]`, and that it does nothing without Codex. Then carry on with everything else.
   - Still never edit `config.toml`.
   - Remove the skills setup installed in `$CODEX_HOME/skills`, as normal.
   - Do the same for Claude Code when the `claude` command is missing.
2. **Setup and status disagree about the skills when only Codex's config file is found.** Today setup skips the skills in that case, while status and doctor report them missing and say to run setup, which skips them again. Make the two agree:
   - Installing skills only needs the skills folder, not the `codex` command, so setup offers them whenever Codex is found, by command or by config.
   - Registration still needs the command. When it's missing, setup says the skills are installed but Wyrit can't be registered until `codex` is on PATH, and it names the manual `codex mcp add` line.
   - Status and doctor report each part on its own, registration and skills, each with the one thing to do.

Every message is plain words.

Tests (offline, fake `codex` and `claude`, temporary HOME and `CODEX_HOME`). Assert:
- Uninstall with the Codex config but no `codex` command finishes, removes Wyrit's Codex skills, leaves `config.toml` untouched, and prints the path and the note.
- The same holds for Claude Code without `claude`.
- Setup with only the config file installs the skills after a yes and says registration needs `codex`.
- Status and doctor then report the skills as installed and the registration as missing, with the fix.
- A second setup run does nothing.
- Every existing client test still passes.

Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
