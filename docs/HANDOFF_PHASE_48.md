# Phase 48 handoff

The console now has a shared status line, tabs, theme menu, and skip link. The status line reads reported health, the live write policy, Needs you, and the latest run. Refreshes keep focus, open disclosures, checked boxes, typed text, and scroll position. The MCPxy write confirmation resets when its form rebuilds or its inputs change.

Overview starts with Needs you. Worklet and credential actions open the matching review or Test control. Overview and Servers share a Live activity panel that moves below the cards at narrower widths. Servers shows write allowances on each card, groups app servers, and puts Disable, Enable, and Remove under More. Remove opens a confirmation dialog.

`wyrit demo` uses temporary app settings directories and supplies a fictional Claude Code server. The demo console bypasses app settings discovery, including project settings. The offline test plants a server in the inherited home and checks that it never appears.

## Verification

- `python3 -m unittest discover -s tests` passed with 244 tests and 42 skips.
- The Node rendering tests cover status precedence, effective write counts, zero health counts, Needs you links, refresh state, and a failed theme store. The test suite also checks token contrast and the absence of inline styles.
- The opt-in Chrome tour could not start in this environment. Chrome failed to create its profile socket. Desktop and phone rendering still need a visual check.

## Design follow-up

- Phase 49 replaces the current server write controls with the confirmation dialog and ten-second Undo. The current controls still save each selection immediately.
- Credential removal, revision copy controls, and wording changes on the other pages are outside Phase 48.
- Live activity uses the run completion time for each call. Older ledger entries with no read or write classification display the recorded outcome.
