# Phase 49: Control room, part 2: changing writes deliberately

Phase 48 built the control-room frame, Overview and Servers. This phase fixes the review's one blocker. Today one dropdown change turns on writes, saved instantly, with no confirm and no undo. Writes being blocked unless allowed is Wyrit's core promise.

Read `PRODUCT.md`, `DESIGN.md` (Write state, Destructive actions, Words) and the impeccable skill first. `DESIGN.md` wins over this prompt. You can't change `PRODUCT.md`, `DESIGN.md` or `docs/design/`.

## Build

1. **The write dialog.** **Change** on a server's write block, on Servers and on Tools and writes, opens a `<dialog>` for that server, exactly as `DESIGN.md` describes:
   - It lists each tool with its current setting.
   - Read-only tools show "Read-only tool" and offer no choice.
   - Nothing saves until the operator confirms.
2. **Turning writes on needs a second step.** The confirm names the server and every tool being unlocked, and says it applies to the agents' next request. Its button reads "Allow writes on N tool(s)" and uses the warn style. Turning writes off saves without that step.
3. **Undo.** After any save, a status message says what changed and offers **Undo** for 10 seconds. Undo restores the exact previous settings.
4. **Tools and writes page** (today "Capabilities and policy"):
   - Rebuild it on the frame with one section per server, each with its write block and **Change**.
   - Then the tools agents see, with **Hide** / **Show** buttons. These need `aria-pressed` or a label that doesn't also flip.
   - Then limits, with the plain names and units from `DESIGN.md`. Use one form per scope, not three identical forms.
   - Remove every per-tool write dropdown that saved on change.
5. **Destructive actions.** Remove for a server and for a credential uses a `<dialog>`, never `confirm()`. The dialog names what depends on the item, for example which servers use a credential (the data is already in its `uses`). The button names the action ("Remove harbor-reference") and uses a destructive style. Remove sits under **More**, never beside Edit or Disable.
6. **Focus.** Opening a dialog moves focus into it. Escape and Cancel close it without saving. Closing returns focus to the control that opened it, even after a refresh, using phase 48's helper and `data-key`.

The server side must keep the same rules: a write is allowed only by an explicit policy. Changing the write policy through the console API still validates as today. Nothing in this phase makes writes easier to turn on.

Every message is plain words.

## Tests

Offline. Use Node rendering tests for the browser code and the console API tests for the server. Assert:

- Choosing to allow a write and saving without the confirm step changes nothing on disk.
- The confirm lists the server and every tool being unlocked.
- Confirming writes exactly that change to `wyrit.toml`.
- Turning writes off saves without the extra step.
- Undo within 10 seconds restores the previous settings exactly. After 10 seconds the Undo control is gone.
- A read-only tool offers no write control.
- Remove never calls `confirm()`, names its dependants, and Cancel removes nothing.
- Focus moves into each dialog and returns to the control that opened it.
- No `style=` attribute is added.
- Every existing test still passes. Update demo scenario files and their test only where a label or selector changed.

Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
