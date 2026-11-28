# Phase 27 handoff

Run `python -m wyrit.console --config wyrit.toml` and open Recipes. The review queue lists pending, stale, and unapproved recipes. Each Overview Needs-you entry opens the corresponding recipe. Expand a recipe to read the exact stored JavaScript, input schema, and recorded and current capability classifications. Stale reasons identify capabilities that became unavailable, changed classification, or changed input schema.

The console records an operator label, the reviewed revision, and a UTC timestamp for each approval, rejection, retirement, or restoration. The recipe JSON keeps the history with the state transition in the same atomic write. Reject moves a recipe to the library. Retire blocks new runs and keeps the recipe and its ledger history. Restore returns retired or rejected recipes to the queue and requires a fresh approval. Existing console API clients can still revoke or explicitly delete recipes.

Proposals saved from Runs keep the entered proposer label and a summary copied from the source run's ledger record. MCP proposals record the client-reported name. Proposals without a linked source run and legacy files without provenance display the available information.

The library groups approved, rejected, and retired recipes. Statistics aggregate completed run records by recipe name across revisions. Success rate counts runs with a `SUCCESS` outcome, last run uses the latest end time, and average duration uses elapsed run time. Approval still uses the existing host admission path, which applies the caller's capability scope, sandbox, budgets, and write policy.

Verify with `python -m unittest discover -s tests` and `node --check src/wyrit/console/assets/console.js`. Offline tests exercise review mutations and revision conflicts, stale and retired runtime refusals, ledger statistics, and exact script rendering.
