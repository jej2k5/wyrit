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

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
