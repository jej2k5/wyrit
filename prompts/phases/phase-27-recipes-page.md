# Phase 27: Recipes page

Turn the phase 16 recipe list into a review workspace.

- **Queue first:** recipes waiting for review at the top, each with its name, description, who proposed it and when, the capabilities it calls (read or write each), and how its source run went.
- **Review:** the recipe's script in full (monospace, whitespace preserved), its input schema, the capabilities it uses and their current classification, and what approving means in one sentence (any agent may run it by name, under the same sandbox, budgets and write policy). Approve and reject record the operator, the revision and the time. A recipe whose capabilities changed since approval shows as stale with the change named, and needs re-approval.
- **Library:** approved, rejected and retired recipes with their run count, success rate, last run and average duration from the ledger. Retire stops a recipe running without deleting it; restore brings it back to review.
- **Overview:** each recipe waiting for review is a Needs-you item that links to its review.

Tests (offline, synthetic recipe store and ledger): approve, reject, retire and restore move state and record operator and revision; a stale recipe cannot run and says why; per-recipe statistics match a hand computation; the review shows the exact stored script. Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
