# Phase 36: Documentation and demos

Wyrit now installs in one line, but its docs grew phase by phase and nobody can watch it work without connecting real servers. Give it a demo anyone can run, and docs a new person can follow from install to their first approved worklet.

## The demo

- **`wyrit demo`**: start the console on fictional data, with no network, no credentials and nothing written outside a temporary folder that is removed on exit. It prints the console's address and opens the browser unless `--no-open`; `--port` picks the port. It shows:
  - two or three made-up downstream servers (for example a ticket tracker and a small CRM) whose capabilities answer from fixed data, one of them allowed to write;
  - a run history with successes, a denied write and a failure with its outcome code;
  - a worklet waiting for review that came from a recording, one approved worklet with run statistics, and one that went stale;
  - one finished recording with its steps and draft;
  - a credential store with a fictional reference, so the Credentials page has something to show.
  Use only the existing code paths with fake servers and seeded state, never a separate fake console, so the demo shows the real product.
- **Runs on the standard library alone.** The recorder that films the demo uses a Python without Wyrit's dependencies, so the demo must start with only the standard library and Wyrit's own source. Add `scripts/demo.py`, which puts `src/` on the path and starts the demo, so `python -S scripts/demo.py --port N --no-open` works from a plain checkout. If a console path imports a third-party package at module level, move that import to where it's needed rather than faking the package. It prints one line holding the console's full address (`http://127.0.0.1:<port>/...`, with any token), which the recorder reads.
- **Scenarios to film it:** write recorder scenarios under `docs/demo/` in this format: `{"title": ..., "steps": [{"name", "open"|"click"|"type", "expect", "hold"}]}`. `open` is a path relative to the console's address. `click` is a visible label. `type` is `{"target": "css:<selector>", "text": ...}`. `expect` is text that must appear afterwards.
  - `scenario.json`, the tour: Overview, Runs filtered to the failure, Worklets review of the recorded worklet showing its steps and dropped steps, Credentials.
  - `worklet-review.json`: open the waiting worklet, read its script and recording, approve it, and see it move to the library.
  - `recording.json`: open the finished recording and its draft.
  Each `expect` must be text the demo really shows. A test loads each scenario and checks that every `open` path exists and every `expect` string is present in the demo's rendered page or API data for that page.

## The documentation

Rewrite the user-facing docs as one path a new person can follow. Keep `SECURITY_MODEL.md`, `EXECUTION_SEMANTICS.md`, `REFERENCE_ARCHITECTURE.md`, `DESIGN_PRINCIPLES.md`, `EMBEDDING.md` and `RELEASING.md` as they are, apart from fixing links and the Worklets name. Don't touch the handoffs, `research/` or `ROADMAP.md`.

- **`README.md`:** what Wyrit is in two sentences, the one-line install, `wyrit demo` to see it with no setup, and links to the guides below. Keep it short.
- **`docs/QUICKSTART.md`:** install, `wyrit setup`, add your first real MCP server, run a task from Claude Code through Wyrit, and see it in the console. Every command is exact and copyable.
- **`docs/CONSOLE.md`** (new): a page-by-page tour (Overview, Runs, Servers, Capabilities and policy, Credentials, Worklets, MCPxy) with what each page is for and what you can do on it. Mark where a recording of that page goes as `![<what it shows>](media/<name>.gif)`, using these names: `console-tour.gif`, `worklet-review.gif`, `recording.gif`. The operator adds the files after the demo is filmed. Don't add image files.
- **`docs/WORKLETS.md`:** what a worklet is, proposing one, recording a series of runs (start, stop, read back, the draft), the two skills and how `wyrit setup` installs them, review and approval, stale and retired worklets, with a worked example.
- **`docs/CREDENTIALS.md`** (new): choosing a store per platform, adding and rotating, testing, and moving a server off an environment variable. Base it on the phase 22 to 26 handoffs.
- **`docs/REFERENCE.md`** (new): every `wyrit` subcommand and flag, every config key with its default, every MCP tool and prompt, and every outcome code with what it means. Generate the command and config sections from the real parsers and config model where you can, and add a test that fails when a subcommand, flag, config key or MCP tool is missing from it.
- **Voice:** plain words. Short sentences. Say what happens, then what to do. No em dashes. No marketing words (seamless, robust, powerful, leverage, effortless, production-ready).
- **Links:** every relative link in the README and `docs/` resolves to a file or heading that exists. Add a test for that.

Tests (offline):
- `python -S scripts/demo.py --no-open` starts with only the standard library, serves the console, prints its address and shuts down cleanly on a signal. A test runs it in a subprocess on a free port.
- The demo's seeded state shows each item listed above through the console's own API.
- Every scenario checks out as described.
- The reference test passes, and the link test passes.
- No em dash or listed marketing word is added to the files this phase changes.

Produce the phase handoff, including the exact commands to try `wyrit demo` and to film each scenario with `python -m buildctl_drafts.recorder --demo <demo json> --scenario docs/demo/<name>.json --out <dir>`.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
