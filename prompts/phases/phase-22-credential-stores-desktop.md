# Phase 22: Credential stores, and the desktop ones

Let Wyrit resolve downstream credentials from a credential store that differs by platform, behind one interface. This phase adds the interface, the configuration, the command line and the three desktop stores; phases 23 to 25 add the rest. Environment-variable references keep working unchanged.

**Interface:** a `CredentialStore` with `get(name)`, `metadata(name)` (updated time where the store has one, and a fingerprint: the first 8 hex characters of the value's SHA-256), `names()` where the store can list, `available()` with a plain reason when not, and, only for writable stores, `set(name, value)` and `delete(name)`. Each store type declares whether it is writable from Wyrit.

**Configuration:**
```toml
[credentials]
default = "auto"          # the platform's desktop store, or the named store below

[credentials.stores.prod]
type = "aws"              # added in phase 24; types: keychain, libsecret, wincred (this phase),
region = "us-east-1"      # env, file, systemd (23), aws, gcp, azure (24), vault, 1password (25)
```
A header reference names a credential and optionally a store: `Authorization = { secret = "github", prefix = "Bearer " }` uses the default store; `{ secret = "github", store = "prod" }` uses a named one. `{ env = "NAME" }` stays valid. `auto` means the macOS Keychain on macOS, libsecret on Linux when a Secret Service is running, and Windows Credential Manager on Windows; with none available, `auto` resolves nothing and the server fails closed naming the platform.

**Desktop stores (writable):** the macOS Keychain (generic password, service `wyrit`, account = credential name, through the Security framework, not the `security` command with a value argument); libsecret through `secret-tool` (attributes `service wyrit name <name>`, value on stdin); Windows Credential Manager (generic credential `wyrit/<name>` through the Win32 Credential API). Wyrit's sandbox does not run on Windows; the Windows store still serves the console and future hosts.

**Command line:** `python -m wyrit.credentials` with `stores` (each configured store, its type, writable or read-only, available or the reason), `set <name> [--store S]` (value from a hidden prompt or stdin, never an argument; refused for read-only stores), `list` (names, store, fingerprint, updated time, referencing servers), `test <server>` (connects and reports success or the error class), `rm <name>` (refuses while referenced unless `--force`).

**Rules for every store (shared with phases 22 to 25):** a secret value never appears in a process's argv or environment, a log, an exception message, the ledger, a console response or the guest; pass values on stdin, through files the host reads, or through the platform API. Resolution happens only in the trusted host, at connect time, and a value may be cached in memory for at most the store's configured `cache_seconds` (default 300). A store that is unavailable or refuses fails that server closed with the store and credential names, never the value, and never falls back to another store silently.

Tests (offline): against an in-memory fake store and fakes for each desktop backend (a fake `secret-tool` on PATH; the Keychain and Windows calls behind an injectable seam), references resolve by default and named store, values never reach argv, environment, logs, exceptions, the ledger or the guest, `auto` picks per platform and fails closed when nothing is available, read-only stores refuse `set`, and `{ env }` still works. The real stores cannot run inside the build sandbox: write `scripts/verify_credentials.sh`, which round-trips a throwaway credential through the platform's real desktop store and reports pass or fail, for the operator to run on a Mac at the checkpoint (and on a Linux desktop if one is available). Produce the phase handoff with that check; record Windows as unverified on a real host.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
