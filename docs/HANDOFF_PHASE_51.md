# Phase 51 handoff

The console uses a labelled **Console page** menu below 680px. The status pill comes first on a phone, cards stack, and tables show a label for each value. Touch controls, run checkboxes, and run-record links have 44px targets. The Pause buttons keep their labels and expose their pressed state. Empty pages tell the operator what to do next. Live regions report saves, errors, and Undo.

On Runs, the activity summary uses plain labels for unknown call outcomes and time limits. Capture buttons name the server and what they capture. The filters wrap inside the panel. Run rows show five fields. Open a row to read its source. Recording steps and MCPxy report links show eight-character run IDs. Long Live activity tool chips stay on one line and show the full name on hover and to screen readers.

The bundled font caches for one day. Pages and API replies keep `no-store`. The guide, quickstart, README, demo scenarios, and changelog cover the updated console. Demo write changes apply to the temporary demo configuration and its fictional servers. The release versions in `pyproject.toml` and `package.json` remain 0.2.1.

## Operator console check

Run `wyrit demo` and repeat this walk at 1440px and 390px. Start a fresh demo before the second walk if you approve the worklet in the first.

1. Open **Overview**. Read the status pill and the connection, write, attention, and last run facts. At 390px, use **Console page** to move between pages. Check that the page has no sideways scroll.
2. Open **Servers** and find **Writes blocked** on `harbor-tickets`. Open **From your apps** to see the fictional calendar server. On Harbor, choose **Change**, allow writes for the server default, and choose **Save write settings**. The confirmation names `close-ticket` and says the change applies on the agents' next request. Choose **Allow writes on 1 tool**, then **Undo** within 10 seconds. Check that **Writes blocked** returns.
3. Open **Worklets** and expand `harbor-ticket-triage` in **Review queue**. Read the recorded steps and confirm the blocked write was dropped. Enter a name and approve it if you want to check that it moves to the library.
4. Open **Runs** and pause the feed. Filter by **Failed** and `tickets.fetch-archive`, then open the result. Read its calls, source, and run record. Open **Capture settings** to check the labelled controls and **Open recording** to review the draft.
5. At 1440px, check that the last filter stays inside its panel and the long tool chip in **Live activity** ends in an ellipsis when space runs out. At 390px, check the labels beside table values and tap a run checkbox and a run-record link.

## Verification

`python3 -m unittest discover -s tests` ran 246 tests with 42 skips. The WebKit console, demo, and docs checks ran 34 tests with one skip for loopback binding.

The browser harness used WebKit with the same HTTP handlers as `wyrit demo`. It walked the main tour at both widths and checked all pages for overflow, touch targets, and heading order. This runner denies loopback binding, so the browser used intercepted requests and the live CLI walk remains an operator check. Physical devices and a screen reader were outside this run. The demo GIFs are ready to be recorded from the updated scenarios.
