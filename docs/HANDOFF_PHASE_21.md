# Phase 21 handoff

The loopback console opens on Overview. The left rail groups Servers, Credentials, and MCPxy under Connect, Capabilities and policy and Recipes under Control, and Runs under Watch. Credentials and MCPxy describe their intended contents. Capabilities and policy includes the catalog, write allowances, and execution limits. The existing page URLs and APIs remain available, including the Runs alias at `/monitor`.

Overview reads the same incremental run and health records as Runs and the same recipe store as Recipes. The configured file supplies server names and targets, including disabled servers in the total. Recorded health and tool counts come from the current host session. The console process's local calendar day determines daily totals. Success rate divides successful runs by all runs completed today. Write denials count actions denied by write policy. Failures and unknown outcomes use a rolling hour and count affected runs per category. Evidence links open the same source records as Runs. Recipe evidence shows the current review state.

Prose inherits system sans. Machine text uses the self-hosted JetBrains Mono font. Overview refreshes while visible and preserves open evidence and keyboard focus.

The Overview endpoint is read-only and shares existing loopback request handling, response secret checks, configuration locking, and CSP. Configuration edits still use the per-launch token and write through the existing file-backed paths.

## Verification

Run `python3 -m unittest discover -s tests`. Offline console tests cover the synthetic run ledger, health history, and recipe store, the empty state, rail destinations, legacy routes, and typography assignments.
