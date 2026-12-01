# Phase 44: Match secret names by whole word

Phase 43 decides which settings in an app's server `env` are secrets by their key name, using `_CREDENTIAL_KEY = re.compile(r"TOKEN|KEY|SECRET|PASSWORD|PASSWD|AUTH|CREDENTIAL|PAT", re.IGNORECASE)` in `src/wyrit/host_config.py`, matched anywhere in the key. That catches the wrong names. `PYTHONPATH` and `ALLOWED_PATHS` contain `PAT`, `AUTHOR` contains `AUTH`, and `KEYBOARD_LAYOUT` and `MONKEY` contain `KEY`. Wyrit matches secrets by substring, so a filesystem server set up with its folder under `ALLOWED_PATHS` has its results blocked. The operator's ruling (`decisions/ADR-phase-43.md`) says paths and other plain configuration are not secrets. The phase 43 review raised this as a medium finding for the operator.

Fix the name match and change nothing else about the ruling.

- **Split the key into parts:** at `_`, `-`, `.` and spaces, and between a lowercase letter and an uppercase one (`apiKey` becomes `api`, `Key`). Compare without regard to case.
- **A key names a secret when either is true:**
  - A part equals one of `TOKEN`, `KEY`, `SECRET`, `PASSWORD`, `PASSWD`, `PASS`, `AUTH`, `CREDENTIAL`, `CREDENTIALS`, `PAT`, `PWD`.
  - A part ends with one of `TOKEN`, `KEY`, `SECRET`, `PASSWORD`, `CREDENTIAL`, `CREDENTIALS`. This catches joined forms like `APIKEY`, `GHTOKEN` and `CLIENTSECRET`.
  - `PAT`, `PASS`, `PWD` and `AUTH` count only as a whole part, never inside a longer word.
- **Leave the rest of the ruling as it is:**
  - Header values, and Codex's `bearer_token_env_var` and `env_http_headers` values, are always secrets.
  - A value that matches `contains_credential` is a secret under any key.
  - `[app_tools] secret_keys` names are always secrets.
- **Docs:** state the rule in `docs/REFERENCE.md` with a few examples each way.

Every message is plain words.

Tests (offline):
- These count as secret names: `GITHUB_PAT`, `GH_TOKEN`, `API_KEY`, `APIKEY`, `apiKey`, `client_secret`, `CLIENTSECRET`, `DB_PASSWORD`, `PGPASS`, `MYSQL_PWD`, `AUTH`, `AWS_SECRET_ACCESS_KEY`, `SERVICE_CREDENTIALS`.
- These do not: `PYTHONPATH`, `ALLOWED_PATHS`, `PATH`, `AUTHOR`, `AUTHORITY_URL`, `KEYBOARD_LAYOUT`, `MONKEY`, `PASSAGE_DIR`, `NODE_ENV`, `AWS_REGION`, `API_BASE_URL`.
- End to end: a fake filesystem server set up with `ALLOWED_PATHS=<long temp path>` returns results containing that path without `INVALID_RESULT`, and scripts and tool descriptions mentioning it are not blocked.
- A token under `GITHUB_PAT` is still redacted everywhere. Build it at runtime, as noted below.
- Every existing test still passes.

Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
