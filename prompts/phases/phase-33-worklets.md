# Phase 33: Recipes become Worklets

The operator renamed Recipes to **Worklets** (decided 2026-11-29). A worklet is the same thing a recipe was: a parameterized script an operator approves once and agents run by name, which stops running when it goes stale or is edited until it's approved again. Only the name changes. Behavior, security and storage format stay the same.

Rename it everywhere a person or an agent sees it, and in the code, so the two never drift:

- **What agents see:** the MCP tools become `run_worklet` and `propose_worklet`, and every tool and execute description says worklet. Outcome codes that name a recipe (for example `RECIPE_UNDECLARED`) become the worklet form (`WORKLET_UNDECLARED`) with the same meaning; update the runtime messages to match.
- **The console:** the page is **Worklets** at `/worklets` (the old `/recipes` address redirects there). Every heading, label, button, filter ("Worklets awaiting review"), Needs-you item, empty state and run field says worklet or worklets.
- **The `wyrit` command, the embedding API and the Python code:** module, class, function, field and test names use worklet (`recipes.py` becomes `worklets.py`, `recipe_scan.cjs` becomes `worklet_scan.cjs`, `test_recipes.py` becomes `test_worklets.py`, and so on). Update `pyproject.toml`'s package data. Rename `examples/recipes/` to `examples/worklets/`. The bench (`bench/`) reports the approach as worklets.
- **Config:** the key becomes `worklets_path`, in both example configs. A config that still uses `recipes_path` keeps working: read it as `worklets_path`, and say once, in plain words, that the key has a new name. A config with both keys is an error that names them.
- **What's already stored:** an existing store or run ledger written under the old name (recipe files, approval records, ledger entries with a `recipe` field) must still load and show as worklets, with approvals intact. Don't rewrite old files on read.
- **Docs:** README, `docs/QUICKSTART.md` and `docs/EMBEDDING.md` say worklets. Leave the old phase handoffs and prompts alone; they are history.

Every message is plain words. When you're done, the only places "recipe" may appear are the old-name compatibility code and its tests, and the history files above.

Tests (offline): the existing recipe tests pass under the new names; the MCP server lists `run_worklet` and `propose_worklet` and no recipe tools; `/recipes` redirects to `/worklets`; a config with `recipes_path` loads with the notice, and one with both keys is refused; a store and ledger written in the old format load and show approvals and run counts unchanged; and a search test fails if "recipe" appears in `src/`, `bench/`, `examples/`, the README or the two docs outside the compatibility code. Produce the phase handoff, listing every renamed tool, code, config key, page and file.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
