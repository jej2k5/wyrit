# Phase 37: A demo worth filming

Filming phase 36's demo on 2026-11-30 found these problems. Fix them and nothing else.

1. **The demo needs a home folder.** buildctl's recorder runs the demo command with no `HOME` set. `wyrit`'s argument parser works out the default config path (under the home folder) for every subcommand while it builds the parser, before it reaches `demo`. That raises, and the user sees "Wyrit could not complete the command. Check file and executable access." Work out the default config path only when a subcommand that uses it runs. Then `wyrit demo` and `python -S scripts/demo.py` work with `HOME` unset. Any other command run with no home folder and no `--config` says, in plain words, to pass `--config`.
2. **A tour step waits for something that never appears.** In `docs/demo/scenario.json`, "Inspect the failure code" clicks the text `fetch-archive` and expects `TOOL_ERROR`. Clicking that text doesn't open the run, and the code never shows. Make a run row open when any part of it is clicked, and show the failed call's outcome code and message in the opened row. Keep the scenario step as written.
3. **The recording view is raw JSON.** "Open recording" on the Runs page shows the recording and draft as one JSON dump. Show them for people:
   - the name, goal, when it started and stopped, and whether it is complete;
   - a table of steps (run, each call with its outcome, kept or dropped in the draft);
   - the candidate inputs (name, values seen, steps that use them);
   - the draft script in a code block.

   Keep the full JSON behind a "Show raw data" toggle.
4. **Draft scripts are hard to read.** The draft writes arguments as `JSON.parse("{...}")`. Write them as plain JavaScript object literals with the same values, quoted safely. A test parses the draft and checks the values are unchanged.
5. **Raw values on screen.** Times show as ISO strings with microseconds (`2026-11-30T01:56:58.484846+00:00`) in the worklet review and the recording view. Show local date and time to the minute, with the exact value as a tooltip. A recorded step's run outcome and its calls must not contradict each other: a run whose write was denied must not read as plain `SUCCESS`. Show the run outcome Wyrit recorded, and the denied call beside it.

Then check the three scenarios in `docs/demo/`: every step's `expect` appears after that step on the real demo, through the same check phase 36 added. Extend the check so a `click` target has to be something that responds to a click.

Every message is plain words.

Tests (offline):
- `scripts/demo.py` starts with `HOME` unset, and `wyrit status` with `HOME` unset and no `--config` gives the plain message.
- Clicking a run row opens it and shows the call's code.
- The recording view renders the steps table, candidate inputs and draft script for the demo's recording.
- A draft's argument literals parse to the recorded values, including strings with quotes, newlines and non-ASCII text.
- Times render to the minute, with a tooltip.

Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
