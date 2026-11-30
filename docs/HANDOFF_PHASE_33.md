# Phase 33 handoff

## Renamed interfaces

| Previous | Current |
| --- | --- |
| MCP `run_recipe`, `propose_recipe` | `run_worklet`, `propose_worklet` |
| MCP search result kind `recipe` | `worklet` |
| `RECIPE_UNDECLARED` | `WORKLET_UNDECLARED` |
| Console Recipes page, `/recipes` | Worklets page, `/worklets` |
| Console `/api/recipes`, response key `recipes` | `/api/worklets`, response key `worklets` |
| Console `approve_recipe`, `reject_recipe`, `retire_recipe`, `restore_recipe`, `revoke_recipe`, `delete_recipe` | `approve_worklet`, `reject_worklet`, `retire_worklet`, `restore_worklet`, `revoke_worklet`, `delete_worklet` |
| Runs filter and displayed run field `recipe` | `worklet` |
| Overview Needs you kind `recipe` and count `recipes_waiting` | `worklet` and `worklets_waiting` |
| TOML and `HostConfig` field `recipes_path` | `worklets_path` |
| Embedding `Host(recipes=...)` and `run_recipe` | `Host(worklets=...)` and `run_worklet` |
| Benchmark approach `wyrit-recipe` and fixture key `recipe` | `wyrit-worklet` and `worklet` |

Update MCP clients, embedding code and benchmark inputs to use the current names. The MCP execute catalog names runnable worklets. The console uses Worklets in its navigation, review queue, library, filters and run details. The `wyrit` command exposes the renamed console and MCP tools through its existing entry points.

## Files moved

| Previous | Current |
| --- | --- |
| `src/wyrit/recipes.py` | `src/wyrit/worklets.py` |
| `src/wyrit/recipe_scan.cjs` | `src/wyrit/worklet_scan.cjs` |
| `tests/test_recipes.py` | `tests/test_worklets.py` |
| `examples/recipes/ticket-count-and-sum.json` | `examples/worklets/ticket-count-and-sum.json` |

The store class is `Worklets`. The configured host uses `worklets`, `worklets_enabled`, `propose_worklet` and `change_worklet`. The runtime and embedding code use `worklet` and `worklet_name` for run binding, authorization and metadata. The catalog helpers are `_worklet_description` and `_worklet_class`. The console uses `worklet_state`, `renderWorklets` and `workletLabel`. The benchmark uses `approve_fixture_worklet` and its regenerated `bench/tasks/fan-out.sha256.json` manifest.

`pyproject.toml` packages the renamed scanner. `wyrit.example.toml` and `src/wyrit/wyrit.example.toml` use the new key. The README, Quickstart and Embedding guides use Worklets.

## Compatibility

The old page link redirects to `/worklets`. A TOML file with `recipes_path` loads and reports the new name once per process under the default warning settings. A file with both keys is refused. Keep the existing directory path when changing the key.

Worklet JSON files, approval digests, review records and backup filenames keep their format. The disk ledger retains its legacy `recipe` field. Ledger readers and the console expose it as `worklet` and map historical `RECIPE_UNDECLARED` reasons to `WORKLET_UNDECLARED`. Reads leave the store and ledger bytes intact.
