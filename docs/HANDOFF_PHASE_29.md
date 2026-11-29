# Phase 29 handoff

Open the loopback console with `python -m wyrit.console --config wyrit.toml`. Overview totals and Needs-you links open Runs with filters in the URL. Recent-run links and MCPxy report IDs open a run ID search.

The Runs feed searches the full ledger when filters are applied. The unfiltered feed starts with the latest 50 entries and appends new entries while live. Filters combine at the run level. A run can match an outcome through either its run status or an individual call. The write-denied filter matches calls denied by write policy. Server matching uses a recorded server name when available and otherwise uses a capability namespace that maps to one server in configuration and health history. Older rows with an ambiguous or missing server mapping are still searchable by capability or run ID.

Opening a run shows retained source, per-call outcomes and reasons, and a link to the ledger record. Capture settings, capability activity, limit hits, write denials, and server history remain on Runs. The activity window applies to those summaries. Source and payload retention use the existing capture policies. A run or call with an unknown outcome remains unknown in the console.

Run the offline suite with `python -m unittest discover -s tests`. The console tests use a synthetic ledger, including matches older than the initial feed, independent and combined filters, live cursor advancement, and Overview link targets. The optional browser test uses in-memory console HTTP responses. With Playwright and WebKit installed, enable it with:

```sh
WYRIT_BROWSER_TEST=webkit python -m unittest discover -s tests -p test_console.py -k test_console_empty_pages
```

The browser test passed in WebKit. It checks each page's empty state, dark theme, layout at 1024 pixels, focus, and accessible control names. It also submits a filter, opens retained run details by keyboard, and checks the console's error message when a request fails.
