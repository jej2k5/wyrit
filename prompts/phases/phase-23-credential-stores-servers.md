# Phase 23: Credential stores for containers and servers

Add the read-only stores for hosts with no desktop keychain, so a container or server deployment keeps secrets out of `wyrit.toml` and out of process environments.

- **`file`:** one file per credential in a directory (`path`, default `/run/secrets`), as Docker and Kubernetes mount secrets. The file name is the credential name; one trailing newline is stripped. Refuse a directory or file that is group- or world-writable, or a symlink that leaves the directory, and say which.
- **`systemd`:** systemd credentials from `$CREDENTIALS_DIRECTORY` (LoadCredential / SetCredential), with the same file rules.
- **`env`:** environment variables as a store type (`prefix` optional, so `{ secret = "github", store = "envs" }` with `prefix = "WYRIT_"` reads `WYRIT_GITHUB`), equivalent to today's `{ env }` reference, which stays valid.
All three are read-only from Wyrit. On Linux, `auto` keeps choosing libsecret when a Secret Service is running; a container sets `default` to a named `file` or `systemd` store.

Update `examples/container` to mount one secret as a file and reference it with `{ secret = ... }`, and document the container setup in its README.

**Rules for every store (shared with phases 22 to 25):** a secret value never appears in a process's argv or environment, a log, an exception message, the ledger, a console response or the guest; pass values on stdin, through files the host reads, or through the platform API. Resolution happens only in the trusted host, at connect time, and a value may be cached in memory for at most the store's configured `cache_seconds` (default 300). A store that is unavailable or refuses fails that server closed with the store and credential names, never the value, and never falls back to another store silently.

Tests (offline, temporary directories): values resolve from each store; unsafe permissions and escaping symlinks are refused by name; a missing file fails the server closed naming the store and credential; nothing leaks to argv, environment, logs, exceptions, the ledger or the guest. Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
