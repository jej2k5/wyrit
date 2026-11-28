# Phase 26 handoff

Start the local console with `python -m wyrit.console --config wyrit.toml` and open Credentials. The page lists configured stores, referenced credentials, and desktop entries the stores can enumerate. Store rows show availability and where to manage read-only credentials. Credential rows show references, fingerprints and modification times where supported, and the most recent test result. Direct environment references show presence. The Servers table shows store and credential state, and Overview links enabled servers with credential issues to Credentials.

- `GET /api/credentials` provides inventory. `POST /api/credentials` requires the console change token, the exact console Origin, and the current configuration revision.
- Desktop values enter through a password field and go to the selected store through the trusted host. Rotation refreshes live connections that use that credential, including references through aliases of the same desktop backend. Removal checks both disk and live references.
- Move stages and validates the configuration before writing the desktop entry, preserves the header prefix, commits the inline TOML reference, and tests the downstream connection. If a store write succeeds and the configuration update fails, the entry remains in the store for inspection.
- Test runs discovery through each referencing server and checks store presence for unreferenced desktop entries. Test history lives in console memory and resets on restart or credential-store configuration changes. As with other console edits, a successful move uses the existing canonical TOML serializer and keeps the original in the configuration backup.
- Reload clears the selected remote store cache and refreshes affected sessions. Remote credential metadata is fetched on the Credentials page and during explicit tests. Overview and Servers reuse that observation to avoid polling remote providers.

Offline coverage uses fake desktop credentials and a simulated downstream failure. It exercises write authorization, read-only refusal, referenced removal, rotation, move, Needs-you integration, and redaction across responses, logs, and ledger files.

Run `python -m unittest discover -s tests` and `node --check src/wyrit/console/assets/console.js`.
