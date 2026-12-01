# Phase 44 handoff

Wyrit now checks parts of imported environment keys and recognizes joined names such as `APIKEY` and `CLIENTSECRET`. It recognizes `PGPASS` as a credential name and exempts the part `MONKEY` from the `KEY` suffix rule. The matcher leaves plain configuration under names such as `ALLOWED_PATHS` and `PYTHONPATH` available to scripts and tool results.

The offline regression uses a fake stdio server with a temporary directory under `ALLOWED_PATHS`. It checks the tool result and description, and checks script execution where the native sandbox is available. It also checks that a runtime-generated `GITHUB_PAT` is blocked in tool results and kept out of console state, status output, and saved files.

Run the offline suite with `python3 -m unittest discover -s tests`. This host denied nested sandbox startup, so the run did not exercise native script execution.
