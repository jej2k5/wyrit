# Phase 37 handoff

`wyrit demo` and `python -S scripts/demo.py` skip config lookup. Commands that need a config tell the operator to pass `--config` when there is no default config folder.

On Runs, click the archive failure row to read `TOOL_ERROR` and its message. Open Harbor ticket triage to see its goal, start and stop times, steps, candidate inputs, and draft. The denied ticket write appears as a failed run beside the denied call. `Show raw data` opens the full JSON. Hover over a time in the recording or worklet review to see its original value.

Drafts use JavaScript literals for captured arguments. The round-trip test covers quotes, newlines, non-ASCII text, and nested `__proto__` keys.

Run the offline suite from the checkout root. With Node.js installed, the suite reads all three scenario files, runs the shipped console JavaScript against the demo's HTTP handlers, and checks visible text after every step. Click steps must use a control that reacts and reveal the expected text. The suite also starts `scripts/demo.py` with the home and config environment variables cleared and the socket bind mocked.

```sh
python -m unittest discover -s tests
```

Run the three scenario files with Playwright and local Chrome. The check uses the demo's HTTP handlers and verifies that each click makes its expected text visible.

```sh
WYRIT_BROWSER_TEST=chrome python -m unittest discover -s tests -p test_demo.py
```

All 11 scenario steps passed in the offline check. This workspace denied IPv4 loopback binding for the live startup smoke test. Chrome could not create its profile socket, so layout and pointer behavior still need a browser run on a host where Chrome can start.
