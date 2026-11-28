# Phase 23 handoff

The trusted host supports named read-only `file`, `systemd`, and `env` stores. Configure one under `[credentials.stores.NAME]` and select it with `credentials.default` or a header reference’s `store` field. Linux `auto` still selects libsecret. Legacy `{ env = "NAME" }` references remain valid.

- `file` reads one UTF-8 file per credential. Its `path` defaults to `/run/secrets`. Relative paths are based on the TOML file’s directory.
- `systemd` applies the same checks to the directory supplied by `CREDENTIALS_DIRECTORY`.
- `env` looks up the optional prefix followed by the uppercased credential name in the trusted host’s existing environment. Use a file-backed store when the deployment needs to keep values out of the host environment.

The file-backed stores remove one trailing LF. They open credentials relative to the store directory, allow links confined to that directory, and reject group- or world-writable directories and files. The configured mount directory itself must be a directory rather than a symlink. File-backed access requires directory-relative opens and no-follow support.

Lookup runs before opening an HTTPS session and repeats on each connection. The stores retain no lookup cache. The active session retains its authentication headers and uses their values for redaction. Failed lookups name the selected store and credential and prevent that server from opening its transport.

The container README and configuration show how to mount one credential file. Run `python3 -m unittest discover -s tests` for offline verification. The credential tests cover file and systemd directories, Kubernetes-style volume links, the prefixed environment store, fail-closed diagnostics, and redaction from logs, exceptions, ledgers, guest protocol data, and guest process arguments and environment. The tests use temporary directories and a mocked downstream HTTP server. Live Docker, Kubernetes, and systemd deployments are unverified.
