# Phase 50: Control room, part 3: plain words and the remaining pages

Phases 48 and 49 rebuilt the frame, Overview, Servers and Tools and writes. This phase rebuilds Credentials, Worklets, Runs and MCPxy pairing on the frame, and puts plain words everywhere.

Read `PRODUCT.md`, `DESIGN.md` and the impeccable skill first. `DESIGN.md` wins over this prompt. You can't change `PRODUCT.md`, `DESIGN.md` or `docs/design/`.

## Build

1. **One label table.** Add a single map in `console.js` from every machine value the console shows to its label in `DESIGN.md` (Words): outcomes, run and call states, worklet states, health, transport. Use it everywhere. Nothing shows a raw enum in capitals. "runnable" shows as "Approved" consistently, and the same state never has two spellings.
2. **Words everywhere.** Apply the `DESIGN.md` word table to every label, heading, column, button, placeholder and message on every page.
   - Use one verb per job: Reload, not Reload file / Refresh page / Refresh discovery.
   - Every number with a unit says it.
   - Don't show full revision hashes. Show the first 8 characters with a copy button.
3. **Credentials.**
   - Table headings in sentence case.
   - Test, Add and Rotate per reference; Remove under **More**, using phase 49's dialog.
   - A read-only store shows no Add, Rotate or Remove.
4. **Worklets.**
   - The review panel shows Approve and Reject in the open, not hidden inside a collapsed section.
   - "Operator label" becomes "Your name for the record", remembered between visits with guarded localStorage.
   - A disabled Approve says why (for example "A tool this worklet needs is not available").
   - A stale worklet says what changed and what to do.
   - The status strip shows only statuses that have worklets.
5. **Runs.**
   - Run rows get column headings: time, outcome, worklet or tool, duration, run ID.
   - The row checkbox moves out of the `<summary>`, before the row. Each summary's accessible name is short: time, outcome and run ID.
   - The source preview inside a summary is `aria-hidden`.
   - Times are relative, with the exact time in the accessible name and on hover.
   - Durations are rounded sensibly: "0.8 ms", "1.2 s".
   - The recording controls sit together, labelled.
   - Group the page so the feed comes first. Capability activity, limits, server history and capture settings go below it as folded sections.
   - The Outcome filter separates run outcomes from call outcomes.
6. **MCPxy pairing.**
   - One sentence at the top says what MCPxy is and that pairing is optional.
   - Fields get the plain names from `DESIGN.md`, each with a short hint.
   - Disable "Refresh" until a pairing exists, and say why.
7. **Repeated controls** name their row in the accessible name on every page ("Edit harbor-tickets", "Test harbor-reference", "Run record r5").

Every message is plain words.

## Tests

Offline, Node rendering tests and console API tests. Assert:

- No outcome, state or health value renders in capitals or as its raw enum. Each maps through the label table.
- No full 64-character hash is rendered.
- A read-only credential store shows no Add, Rotate or Remove.
- The Worklets review shows Approve and Reject without opening anything, and a disabled Approve has a visible reason.
- A run row's checkbox is not inside its `<summary>`, and the summary's accessible name is short.
- Repeated buttons have unique accessible names.
- A labelled render check of every page against the `DESIGN.md` word table: none of the old labels in the "Instead of" column appear in rendered text.
- No `style=` attribute is added.
- Every existing test still passes. Update demo scenario files and their test where labels or selectors changed, keeping the same tours.

Produce the phase handoff.

## Also in this phase: the banner look, theme icons and phase 48's leftovers

The operator asked (2026-12-01) for the README banner's look in the console and for icons instead of the theme dropdown. `DESIGN.md` now has a **Brand** section and a **Theme switch** rule. Apply both on every page, including the ones phases 48 and 49 built:

- **Brand:** the `{w}` mark and "wyrit" wordmark in the status line, plus `assets/favicon.svg`. The banner's exact dark colours, the dark-theme dot grid, panel and card radii, tracked panel labels, tool chips, outlined call chips in Live activity and Runs, the banner's stroke icons (the shield in place of the lock), the sandbox-style source panels, and the empty Overview with "Find. Compose. Run. Reuse."
- **Theme switch:** three icon buttons (System, Light, Dark) as `DESIGN.md` describes, in place of the dropdown.
- **Phase 48 review fix:** a server that is down, connecting, pending or disabled must not show "Writes blocked" from an empty tool list. Its write block shows its configured policy from `wyrit.toml` (for example "Writes allowed (from settings) · not connected") or "Write state unknown until it connects". It never shows ok colours it hasn't earned.
- **Small fixes:**
  - Times in Live activity never wrap. Use relative times ("2 min ago") or a 24-hour "09:17" with the full time in the accessible name.
  - "Last run" uses one font.
  - The status line drops "waiting for you" when the pill already says how many things need you.

Tests, added to the list below:
- The dark tokens equal the banner's values in `DESIGN.md`, and the contrast checks still pass.
- The theme switch is three buttons with accessible names. Exactly one is marked current, arrow keys move between them, and a broken localStorage still works.
- A disabled or down server whose settings allow writes never renders "Writes blocked".
- No call-result or time cell wraps at 1440px. Check that the rendered text has no line break inside a time.

## Phase 49 review fixes

- **Server-wide allow:** when the operator allows writes as the server default and no discovered tool is unlocked yet, the confirm must not say "Allow writes on 0 tools". Say "Allow writes on every tool harbor-tickets has, including tools it adds later", in the warn style.
- **Undo that turns writes back on** goes through the same confirm step as any other change that allows writes. Undoing an allow (turning writes off again) needs no confirm.
- **Remove inside More** sits apart from Disable/Enable: a divider, then Remove in the destructive style, as the last item.
- **Hide/Show:** the button's accessible name matches what it does ("Hide <tool> from <server>" while the tool is shown).

Tests: a server-default allow with no unlocked tools never renders "0 tools"; Undo of a block requires the confirm before anything is saved; Remove is the last item in More and is separated from Disable; the Hide/Show accessible name matches its visible action.

Produce the phase handoff covering these too.

**Favicon (operator note, 2026-12-01):** `pyproject.toml` now packages `assets/*.svg`. Write `src/wyrit/console/assets/favicon.svg` as a regular file. No symlinks and no `.txt` copies: buildctl refuses symlinks and fails the phase.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
