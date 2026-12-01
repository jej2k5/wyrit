# Phase 47 handoff

- Host shutdown and report reads remove stopped or expired app reports after 24 hours. They keep live reports and the newest report for each app. Publishers and readers share a file lock so a reader cannot delete a report after a host refreshes it.
- `wyrit uninstall` checks for `uv` and reads the config before making changes. With `--purge`, it also checks that it can read the listed desktop credentials. It prints their names and asks before changing anything. `--yes` skips the prompts. App cleanup failures leave a nonzero exit status after Wyrit attempts the other app cleanup and runs `uv tool uninstall`.
- The stdio reader limits each line to 16 MiB. It closes the affected server session and records `sent a message larger than 16 MB`. Other server sessions keep running. Calls sent before the session ends retain their unknown outcome if no reply arrives.
- The tests isolate app settings, check the source scanner without a native sandbox, check accessible labels without a browser, and use a test value that depends on the `PAT` name rule for redaction.

`python3 -m unittest discover -s tests` passed with 200 passes and 42 skips. The full suite gave the same result with a temporary home containing Claude Code, Codex, and Claude Desktop settings. The optional browser and native sandbox tests still use their existing prerequisites.
