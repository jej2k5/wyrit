# Phase 25: Vault and 1Password

Add read-only stores for teams that keep secrets in HashiCorp Vault or 1Password.

- **`vault`:** HashiCorp Vault KV version 2 over HTTPS (`address`, `mount`, `path` prefix, `field`; namespace optional). Authentication by token from a file (`token_file`, never inline) or AppRole (`role_id` and `secret_id_file`), renewing the token before expiry. TLS verification on, with an optional CA bundle path.
- **`1password`:** the 1Password CLI, `op read op://<vault>/<item>/<field>` (`vault` configured; item = credential name unless mapped), using the CLI's own session or a service-account token file. The value comes back on stdout and is never echoed.
Both are read-only from Wyrit. **Rules for every store (shared with phases 22 to 25):** a secret value never appears in a process's argv or environment, a log, an exception message, the ledger, a console response or the guest; pass values on stdin, through files the host reads, or through the platform API. Resolution happens only in the trusted host, at connect time, and a value may be cached in memory for at most the store's configured `cache_seconds` (default 300). A store that is unavailable or refuses fails that server closed with the store and credential names, never the value, and never falls back to another store silently.

Tests (offline): Vault against a fake HTTPS endpoint behind a seam (token and AppRole, renewal, permission denied, sealed vault, not found); 1Password against a fake `op` on PATH (success, not signed in, item missing); no value in argv of any process Wyrit starts, logs, exceptions, the ledger, responses or the guest. Produce the phase handoff, with a manual check for each against a real instance.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
