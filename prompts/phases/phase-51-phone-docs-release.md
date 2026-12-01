# Phase 51: Control room, part 4: phones, docs, demo and release notes

Phases 48 to 50 rebuilt every console page as a control room. This phase makes it work on a phone, finishes the accessibility work, and brings the docs, the demo and the release notes up to date.

Read `PRODUCT.md`, `DESIGN.md` and the impeccable skill first. `DESIGN.md` wins over this prompt. You can't change `PRODUCT.md`, `DESIGN.md` or `docs/design/`.

## Build

1. **Phone width (390px):**
   - No sideways page scroll.
   - The tabs become a labelled menu.
   - The status line wraps, with the pill first.
   - Cards stack.
   - Below 680px every table becomes stacked rows with each value labelled.
   - Remove `overflow-wrap: anywhere` from body text, so words never break mid-word. Keep it only for long IDs and code.
   - Touch targets are at least 44px, including run checkboxes and run-record links.
2. **Accessibility pass** across every page:
   - Check the heading order and landmarks.
   - Live regions announce saves, errors and Undo, and nothing else.
   - The Pause button keeps one label and uses `aria-pressed`.
   - Every empty state has a sentence that says what to do next.
   - Fix anything else the impeccable skill's audit checklist turns up.
3. **Cache the bundled font.** Serve it with a cache header. Keep `no-store` on the page and the API.
4. **Docs:**
   - Rewrite `docs/CONSOLE.md` for the new pages, labels and flows: the status line, write changes with confirm and Undo, More menus, From your apps, and plain-words limits.
   - Update the console parts of `README.md` and `docs/QUICKSTART.md` to match.
5. **The demo:**
   - Update `docs/demo/scenario.json`, `docs/demo/worklet-review.json` and `docs/demo/recording.json`, and their test, so the tours show the new console.
   - The main tour shows: the status line, Servers with write blocks, the write-change confirm and Undo, a worklet review, and Runs.
   - The demo must run on fictional data only, as phase 48 set up.
6. **Release notes.** Add `CHANGELOG.md` at the repository root, newest first, in plain words:
   - **0.3.0 (unreleased):** the control-room console from phases 48 to 51.
   - **0.2.1:** the phase 47 cleanup.
   - **0.2.0:** phases 43 to 46.
   - **0.1.0:** the first tagged release.

   Take the facts from `docs/ROADMAP.md` and the phase handoffs. Don't overclaim. Link `CHANGELOG.md` from `README.md` and from `docs/RELEASING.md`. Add a step to `docs/RELEASING.md`: move "unreleased" to the version and date when tagging.

Every message is plain words.

## Tests

Offline. Assert:

- At 390px wide, rendered with the existing Node or browser harness: no element is wider than the viewport on any page, tables render as stacked rows, and touch targets are at least 44px.
- Body text doesn't use `overflow-wrap: anywhere`.
- The font response has a cache header, and page and API responses keep `no-store`.
- The demo scenarios pass against the new console, with their selectors and expected text.
- `CHANGELOG.md` exists, and its newest entry is 0.3.0 (unreleased). The versions in `pyproject.toml` and `package.json` still match each other.
- No `style=` attribute is added.
- Every existing test still passes.

Produce the phase handoff, with the operator's console check: open `wyrit demo` at desktop width and at phone width, and walk through the status line, a write change with Undo, a worklet review and Runs.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
