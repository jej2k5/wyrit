# Phase 24: Cloud secret managers

Add read-only stores that resolve credentials from a cloud secret manager using the host's own cloud identity, so production deployments never copy secrets onto the machine.

- **`aws`:** AWS Secrets Manager (`region`, optional `prefix`; secret id = prefix + credential name; a JSON secret may name a `field`). Identity from the standard AWS credential chain of the host.
- **`gcp`:** Google Secret Manager (`project`, version `latest` unless set). Identity from Application Default Credentials.
- **`azure`:** Azure Key Vault (`vault_url`). Identity from the default Azure credential chain.
Each SDK is an optional extra (`wyrit[aws]`, `wyrit[gcp]`, `wyrit[azure]`) with an upper-bounded version; without it, the store reports unavailable with the install command. Calls run only in the trusted host, never through the guest, with a timeout, and the error class reaches the console (not found, access denied, unreachable) without any value or response body. Values are cached in memory per `cache_seconds` and dropped on reload.

**Rules for every store (shared with phases 22 to 25):** a secret value never appears in a process's argv or environment, a log, an exception message, the ledger, a console response or the guest; pass values on stdin, through files the host reads, or through the platform API. Resolution happens only in the trusted host, at connect time, and a value may be cached in memory for at most the store's configured `cache_seconds` (default 300). A store that is unavailable or refuses fails that server closed with the store and credential names, never the value, and never falls back to another store silently.

Tests (offline): each store against a fake client injected through a seam (no network, no real SDK import needed), covering success, JSON field selection, not found, access denied, timeout and the missing-extra message; no value in logs, exceptions, the ledger, responses or the guest. Produce the phase handoff, listing for the operator a one-command manual check per cloud.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
