# Phase 38 handoff

Wyrit detects Codex from PATH or `$CODEX_HOME/config.toml`. Setup checks the existing Wyrit registration with `codex mcp get` or `codex mcp list`. It leaves a matching entry alone and reports `codex mcp remove wyrit` when it finds a conflict. The Codex CLI makes registration changes.

Setup offers two skills under `$CODEX_HOME/skills`. Update refreshes the skills Wyrit installed. Uninstall offers to remove the Wyrit registration and the skills Wyrit installed. It leaves edited skills and unrelated files in place.

## Offline verification

From the checkout root, run the suite.

```sh
python -m unittest discover -s tests
```

The CLI tests use a fake Codex command with a separate state file, a temporary home, and a custom `CODEX_HOME`.

## Try it with Codex installed

From the checkout root on a POSIX host with Codex, uv, and Node.js, run this block in a separate shell. The commands use a fresh home directory and tool installation.

```sh
phase_dir="$(mktemp -d "$HOME/wyrit-phase-38.XXXXXX")"
export HOME="$phase_dir"
export CODEX_HOME="$phase_dir/codex"
export CLAUDE_CONFIG_DIR="$phase_dir/claude"
export UV_TOOL_DIR="$phase_dir/tools"
export UV_TOOL_BIN_DIR="$phase_dir/bin"
export PATH="$UV_TOOL_BIN_DIR:$PATH"
mkdir -p "$CODEX_HOME"
uv tool install "$PWD"
config="$phase_dir/wyrit.toml"

wyrit setup --print --config "$config"
wyrit setup --no-open --config "$config"
wyrit setup --no-open --config "$config"
codex mcp get wyrit --json
wyrit status --config "$config"
wyrit doctor --config "$config"
wyrit update --config "$config"
wyrit uninstall --config "$config"
codex mcp list --json
```

Answer yes to the Codex registration and skill prompts in setup and uninstall. Decline any prompts for other clients. The preview prints the registration command and both skill paths. The second setup leaves the matching registration and installed skills alone. Doctor can report that the console is stopped because setup used `--no-open`. After uninstall, the Codex list has no Wyrit entry.

To try manual registration, run these commands while Wyrit is still installed. They remove and recreate the Wyrit entry in the test Codex home.

```sh
codex mcp remove wyrit
codex mcp add wyrit -- "$UV_TOOL_BIN_DIR/wyrit" mcp --config "$config"
```
