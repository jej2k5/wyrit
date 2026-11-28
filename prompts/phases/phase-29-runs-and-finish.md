# Phase 29: Runs page and finish

Finish the management console.

- **Runs:** the phase 13 feed and views under the Runs page, with filters by outcome, server, capability and recipe, and a search over run IDs. Opening a run shows its source, per-call table and failure reason as today. The Overview's numbers and Needs-you links land on Runs already filtered.
- **One pass across every page:** keyboard reachable with visible focus, labels on every control, dark theme checked on every page, no horizontal scroll at 1024px, empty and error states written in plain words.
- **Docs:** update `docs/QUICKSTART.md` for the console as it now is (Overview, Credentials, Recipes, MCPxy, Runs), including choosing a credential store per platform (desktop, container, cloud, Vault, 1Password) with a short example of each, and update the README's console section.

Tests (offline): each filter returns exactly the matching runs from a synthetic ledger; every Overview link opens Runs with the right filter; every page renders its empty state; every interactive element has an accessible name. Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
