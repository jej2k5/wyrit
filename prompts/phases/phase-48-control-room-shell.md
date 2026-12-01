# Phase 48: Control room, part 1: the frame, Overview and Servers

The operator chose to rebuild the console's look as a control room (2026-12-01). Phases 48 to 51 do that, in order. This phase builds the frame every page shares, and rebuilds Overview and Servers on it.

## Read first

- `PRODUCT.md` and `DESIGN.md` at the repository root. They are the brief. Where this prompt and `DESIGN.md` disagree, `DESIGN.md` wins.
- `docs/design/control-room-servers.html`, the reference drawing of the Servers page in the dark theme. Its inline styles are only for the drawing. The console's Content-Security-Policy blocks `style="…"` attributes, so everything goes into classes in `console.css`.
- The impeccable skill. Use its guidance for layout, colour, type and accessibility. Its `impeccable context` command may not run in the sandbox; if it fails, read `PRODUCT.md` and `DESIGN.md` directly and carry on. Don't depend on its downloaded program.

You can't change `PRODUCT.md`, `DESIGN.md` or anything in `docs/design/`. They are pinned.

## Build

1. **Tokens and themes.** Replace the tokens in `console.css` with the table in `DESIGN.md`, for both themes. Add `--control-border` and use it for every input, select and button border. Keep `--line` for dividers only. `system`, `dark` and `light` all work. The theme menu moves into the status line. Wrap every localStorage read and write in try/catch.
2. **The frame.** Build the status line, the tabs and the skip link from `DESIGN.md` on every page, replacing the sidebar. Use the tab labels from `DESIGN.md`. The URLs stay the same.
3. **The overall state.** Put the pill and the four facts in the status line, computed with the exact rules in `DESIGN.md`. If the API doesn't already return what a fact needs, add it to the existing state or overview endpoint, and keep the old fields.
4. **Keep the operator's place.** Write one helper that every page's re-render goes through. Before replacing nodes, record:
   - the focused element, by a stable `data-key`
   - open `<details>`
   - checked boxes
   - typed text in inputs
   - scroll position

   Restore all of them after. Use it on every page, not only the two rebuilt here.
5. **Overview.**
   - **Needs you** comes first. Each item is a full sentence with one action that opens the place to act. A worklet waiting for review goes to `/worklets#worklet-<name>` and says "Review worklet". A credential that has never been tested goes to Credentials and says "Test credential".
   - Then the server cards, then **Live activity**.
   - The headline cards stay, smaller, and only with counts that mean something.
6. **Servers.** Rebuild it to match the drawing:
   - Server cards with the write-state block.
   - App servers folded into "From your apps · N servers".
   - The health summary shows only statuses that have servers in them, always with the number.
   - "Nothing is down" when nothing is.
   - Remove and Disable move into a **More** menu per card.
   - **Change** on the write block opens the existing per-tool write controls for that server for now. Phase 49 replaces them with the confirm and undo dialog.
   - Reload file, Add server, Edit, Test, Mark read-only and the selected-tools action all stay.
7. **The demo shows only fictional data.** `wyrit demo` must never read the operator's real Claude Code, Codex, Claude Desktop or Cursor settings. Run it with its own temporary home folder, `CODEX_HOME` and `CLAUDE_CONFIG_DIR`, and give it a fictional app server or two so the "From your apps" group has something to show.

Every message is plain words. Don't touch the other pages' content beyond the shared frame. Phases 50 and 51 do that.

## Tests

Offline. Use the existing Node rendering tests for the browser code. Assert:

- **Contrast,** computed from the tokens in `console.css` for both themes: every text token pair in `DESIGN.md` reaches 4.5:1 on `--base`, `--panel` and `--raised`, and `--control-border` reaches 3:1 against `--base` and `--panel`.
- **The pill:** each rule in the `DESIGN.md` table, including "All clear" only when nothing is down and nothing is waiting.
- **"N of M can write":** counted from the effective write policy.
- **Hidden zero counts:** a health status with no servers is not rendered, and no status label appears without its count.
- **Needs you links:** a worklet item links to `/worklets#worklet-<name>` and a credential item to Credentials.
- **The refresh helper:** after a re-render, focus is back on the element with the same `data-key`, and open `<details>`, checked boxes and typed text are kept.
- **No inline styles:** no `style=` attribute appears in `index.html` or in markup built by `console.js`.
- **A broken localStorage** doesn't stop the console from rendering.
- **The demo** shows no server read from the real home folder. Plant a fake `~/.claude.json` with a server and check it never appears.
- **Existing tests:** every one still passes. Update the demo scenario files in `docs/demo/` and their test if a label or selector they use changed, but keep the same tour.

Produce the phase handoff. List anything in `DESIGN.md` you couldn't do and why.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
