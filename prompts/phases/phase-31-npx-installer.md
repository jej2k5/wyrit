# Phase 31: One command to install

Make installing Wyrit one line, straight from the GitHub repository, with nothing published to npm or PyPI:

```
npx github:jej2k5/wyrit
```

npm can run a package directly from a GitHub repository when the repository root has a `package.json` with a `bin` entry. Use that as the front door, and let `uv` do the real install: npm can't install Python software properly, and uv picks a native Python, isolates it and handles upgrades.

- **`package.json` at the repository root:** name `wyrit`, version equal to `pyproject.toml`'s, a `bin` entry `wyrit` pointing at a single Node script (for example `bin/wyrit-npx.cjs`), no dependencies, and no `install`, `postinstall` or `prepare` scripts (npm runs those for Git installs). It must not change how the existing `src/wyrit/*.cjs` guest files are packaged or run.
- **The shim** (plain Node, standard library only, works on macOS, Linux and Windows):
  1. Check `git` is available (npm needs it for a GitHub install); if not, say how to get it and stop.
  2. Find `uv` on PATH or in its usual install folders. If it's missing, say what uv is in one sentence and ask before installing it with Astral's official installer (`--yes` skips asking). Show the exact command it will run. If the person says no, print the manual install link and stop.
  3. Install Wyrit: `uv tool install git+https://github.com/jej2k5/wyrit` at the ref given by `--ref`, else the `v<version>` tag matching this `package.json` if that tag exists on the remote, else `main` (say which one it used). Reinstall if an older Wyrit is already installed.
  4. Hand off to the installed `wyrit setup`, passing through any remaining arguments (`--yes`, `--print`, `--no-open`, `--config`). If the installed `wyrit` isn't on PATH yet, use the path uv reports and tell the person how to add uv's tool folder to PATH.
  Every message is plain words. The shim never registers itself or `npx` with an MCP client.
- **Releases:** add `docs/RELEASING.md`: bump the version in `pyproject.toml` and `package.json` together, tag `v<version>`, push the tag. A test checks the two versions match.
- **README:** open with the one-liner and what it does (installs, writes the config, offers to add Wyrit to the MCP clients it finds, opens the console), then `wyrit status`, `wyrit update`, `wyrit doctor` and `wyrit uninstall` in one short list. Move the venv-and-pip instructions to `docs/QUICKSTART.md` as the manual path, and update QUICKSTART to use the `wyrit` command.
- **Operator check script:** `scripts/verify_install.sh` runs the shim from the local checkout (`npx --yes <checkout path>`) with a temporary HOME and `--print --no-open`, then runs `wyrit doctor` from that install and reports pass or fail. It needs the network (uv downloads Wyrit's dependencies), so it is for the operator, not the test suite.

Tests (offline, no network): run the shim with Node against a temporary HOME and a PATH holding fake `git`, `uv` and `wyrit` executables that record their arguments. Assert: missing git stops with the fix; missing uv asks and installs only after yes (and with `--yes`), and stops after no; the install uses `--ref` when given, the version tag when it exists, `main` otherwise; arguments pass through to `wyrit setup`; the shim never writes an MCP client config; `package.json` has no install-time scripts and no dependencies; its version equals `pyproject.toml`'s. Skip the Node tests with a clear message when Node isn't on PATH. Produce the phase handoff, including how to try the installer from a pushed branch with `npx github:jej2k5/wyrit#<branch>`.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
