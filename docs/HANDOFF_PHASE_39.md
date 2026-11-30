# Phase 39 handoff

Setup offers Wyrit skills when it finds `$CODEX_HOME/config.toml`. If `codex` is missing from PATH, setup prints the manual `codex mcp add` command. Status and doctor show the skills and registration separately. Put `codex` on PATH and rerun `wyrit setup` to register Wyrit.

Uninstall skips registration removal when `codex` or `claude` is missing from PATH. It prints the config path and the location where the Wyrit entry may remain. The entry does nothing without its client. Uninstall leaves both client configs untouched in this case and still offers to remove the skills Wyrit installed.

## Verification

Run the suite from the checkout root.

```sh
python -m unittest discover -s tests
```

The offline CLI tests use fake client commands and temporary home folders. They check that uninstall reaches `uv tool uninstall wyrit`, removes Wyrit's skills, and preserves both client configs byte for byte. They also check that setup with only the Codex config installs the skills after a yes, status and doctor report the missing registration, and repeat setup leaves the installed files alone.
