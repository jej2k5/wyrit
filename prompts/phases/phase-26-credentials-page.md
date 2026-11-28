# Phase 26: Credentials page

Manage credentials from the console across every store phases 22 to 25 added.

- **Stores:** each configured store with its type, writable or read-only, and available or the plain reason it is not (for example "AWS extra not installed" or "no Secret Service running").
- **Credentials:** every credential a server references, with its store, the referencing servers, fingerprint and updated time where the store has them, and the last test result with its time. Environment references appear too, with whether the variable is set (never its value).
- **Writable stores (desktop):** add and rotate through a write-only field; the value goes to the host once and is never sent back, and the page then shows only the new fingerprint. Remove is refused while referenced, naming the servers to change first.
- **Read-only stores:** no add, rotate or remove; the page says where the credential is managed (for example "rotate it in AWS Secrets Manager") and offers Test and Reload.
- **Move a server's credential:** for a server using `{ env = NAME }`, one action copies the current value into a writable store, rewrites the reference to `{ secret = ... }`, and tests it.
- **Overview and Servers:** a failing, unavailable or never-tested credential in use becomes a Needs-you item that links here; the Servers table gains a credential column (store and state).

Every mutating request needs the console's change token and same-origin; responses and errors never echo a value. Tests (offline, fake stores): no response, error, log or ledger line contains a value; read-only stores expose no write actions and the host refuses them; remove is refused while referenced; the move rewrites the TOML as a person would write it and still loads; a failing test produces a Needs-you item. Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
