# Phase 21: Console shell and Overview

Rebuild the console's frame as a management console, keeping every phase 12 and 13 function. This phase changes structure and type, not security: the loopback-only server, per-launch token, strict CSP, self-hosted JetBrains Mono, file as the source of truth and every existing endpoint stay as they are.

**Navigation (left rail, grouped):** Overview first and the page the console opens on; "Connect": Servers, Credentials, MCPxy; "Control": Capabilities and policy, Recipes; "Watch": Runs. Each rail item can carry a count (servers, items needing the operator). Credentials and MCPxy are placeholders in this phase that say what they will hold; later phases fill them. The current Monitoring page becomes Runs, unchanged in content.

**Type:** body text, labels and headings in the system sans stack; JetBrains Mono only for machine text (capability IDs, server URLs, run IDs, code, numbers in tables, TOML keys). Keep the existing oklch palette, accent and dark theme.

**Overview:** a row of four headline numbers (servers connected of total, runs today with success rate, writes denied today, recipes waiting for review); a "Needs you" list where each item has one sentence, its evidence, and one action that links to the page that resolves it (a server down, a recipe waiting for review, writes denied, failures or UNKNOWN outcomes in the last hour); a servers table (name, transport and target, health, tools count); and the last five runs (time, outcome glyph and word, capability sequence, duration). Every number comes from the same ledger and health records the Runs page reads. With nothing to do, "Needs you" says so plainly.

Tests (offline): from a synthetic ledger, health history and recipe store, the headline numbers and the Needs-you items match a hand computation; the empty state renders; every page reachable before is still reachable from the rail; machine text renders in the mono class and prose does not. Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
