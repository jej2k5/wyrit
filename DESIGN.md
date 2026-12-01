# Wyrit console: design

The direction is **Control room**, chosen by the operator on 2026-11-27 and confirmed on 2026-12-01 from three Servers mockups. The reference drawing is `docs/design/control-room-servers.html`. It shows the Servers page in the dark theme with fictional data. Where this file and the drawing differ, this file wins.

Mode: Operate. The console is a tool people use to get something done. Its character comes from precision, a status you can trust, and write state you can't miss, not from decoration.

## Layout

- **Status line,** always visible at the top of every page (a `header` landmark), in this order:
  - "Wyrit"
  - The overall state pill
  - Four facts: servers connected, how many can write, waiting for you, last run
  - A quiet "Live · updates every 5 s"
  - The theme menu, on the right
- **Tabs** under the status line replace the sidebar: Overview, Servers, Credentials, Tools and writes, Worklets, Runs, MCPxy pairing. The current tab has `aria-current="page"` and an accent underline.
- **Content** sits in one column with a maximum width of 82rem. Overview and Servers add a **Live activity** panel on the right at 1200px and wider; below that width it moves under the content.
- **A skip link** ("Skip to content") is the first thing you can focus. It jumps to `main`.

## Overall state (the pill)

Use the first rule that applies:

| Condition | Pill | Colour |
|---|---|---|
| The console can't reach Wyrit | "Lost contact with Wyrit" | error |
| Any server (in wyrit.toml or from an app) is down | "N server(s) down" | error |
| Anything is waiting for you | "N thing(s) need you" | warn |
| First load not finished | "Checking…" | muted |
| Otherwise | "All clear" | ok |

The four facts:
- **Servers connected:** wyrit.toml servers plus app servers, using the health their hosts reported.
- **"N of M can write":** M is the number of connected servers. N is how many of them have at least one tool whose effective write policy allows writes.
- **Waiting for you:** the number of items in Needs you.
- **Last run:** a relative time, with the exact time on hover and in the accessible name. Before any run, "No runs yet".

## Write state

Every server shows its write state as a block with a lock icon and plain words:
- **Writes blocked:** "Read-only for every agent". Uses ok colours.
- **Writes allowed on N tools:** names the tools when there are three or fewer. Uses warn colours.
- **Writes allowed:** all writes on. Uses warn colours.

A read-only tool says "Read-only tool" and offers no write control.

**Change** opens a dialog for that server. It lists its tools, each tool's current setting, and the choice. Rules:
- **Turning any write on** needs a second, explicit step. The confirm names the server and every tool it unlocks, and says the change applies to the agents' next request. The confirm button reads "Allow writes on N tool(s)" and uses the warn style.
- **Turning writes off** needs no confirm.
- **After any save,** a status message appears with **Undo** for 10 seconds.
- **Nothing saves** while the dialog is open.

## Destructive actions

Remove (a server, a credential) lives under a **More** menu on its row, never next to Edit or Disable. The confirm is a `<dialog>`, not `confirm()`. It names what depends on the item ("harbor-tickets will lose its Authorization header") and has a destructive-styled button that names the action ("Remove harbor-reference").

## Every function stays

Every function in today's console stays reachable, nothing is lost in the redesign:
- Reload file
- Disable and enable
- Test
- Mark read-only, one tool or the selected tools
- Expose and hide
- Limits
- Recording controls
- Make a worklet
- Approve, reject, retire and restore
- Pause feed
- Run filters
- The MCPxy live check
- Theme

## Colour

Colours are tokens on `:root` in `console.css`, set in OKLCH, with a full set for each theme. The `system`, `dark` and `light` themes all work, and `system` follows the OS. Dark is the reference look.

| Token | Dark | Light | Use |
|---|---|---|---|
| `--base` | oklch(.13 .006 70) | oklch(.985 .004 75) | page |
| `--panel` | oklch(.17 .006 70) | oklch(.96 .004 75) | status line, cards, panels |
| `--raised` | oklch(.22 .006 70) | oklch(.93 .004 75) | buttons, hover rows |
| `--line` | oklch(.30 .006 70) | oklch(.85 .004 75) | dividers only |
| `--control-border` | oklch(.52 .006 70) | oklch(.60 .006 75) | inputs, buttons, selects |
| `--ink` | oklch(.94 .006 80) | oklch(.22 .008 75) | text |
| `--muted` | oklch(.74 .006 80) | oklch(.47 .008 75) | secondary text |
| `--accent` | oklch(.78 .11 200) | oklch(.47 .11 205) | links, current tab, primary button |
| `--ok`, `--warn`, `--error`, `--denied` | current dark values | current light values | status words and icons |

Each status colour also has a quiet background and border tint for pills and write blocks.

Contrast floors (enforced by tests):
- Text 4.5:1, including 11–13px labels, on every surface it sits on (`--base`, `--panel`, `--raised`).
- Control borders 3:1 against their background.
- Status never relies on colour alone: always a glyph or icon plus a word.

## Type

- **Body:** system-ui, 14px/1.5.
- **Headings:** system-ui. Page title 28px, section 16–18px.
- **Monospace:** JetBrains Mono from the bundled `jetbrains-mono-latin.woff2`, with no web font requests, for server and tool names, IDs, numbers, times and code.
- **No all-caps labels,** except the quiet "LIVE" marker.

## Components

- **Server card:** status dot, name in mono, connection type in plain words, a line of facts, and the write-state block with **Change** on the right.
- **App servers:** one folded group, "From your apps · N servers", that opens to their rows. Each row says where it comes from and "Change it in <app>".
- **Live activity row:** time, `server.tool`, then "read · ok", "write · blocked", "write · ok" or "failed".
- **Pills and counts:** a status with zero items is not shown. A count is never shown without its label.
- **Tables:** column headings in sentence case, never all caps. Below 680px a table becomes stacked rows, each value labelled.
- **Buttons and targets:** at least 40px high on desktop and 44px on touch. Every repeated control names its row in its accessible name ("Edit harbor-tickets").

## Words

Use these labels in the interface. The underlying setting names stay in `wyrit.toml` and the docs.

| Instead of | Say |
|---|---|
| Downstream servers, Namespace | Servers, Name |
| Transport: Stdio / Streamable HTTP | How it connects: Local program / Web address |
| Exposure | Tools agents see |
| Capabilities and policy | Tools and writes |
| Inherit · deny | Same as server (blocked) |
| run_deadline, call_timeout, max_calls, max_output_bytes | Time limit per run (seconds), Time limit per call (seconds), Most tool calls per run, Largest result (KB) |
| SUCCESS, FAILED, DENIED, UNKNOWN | Succeeded, Failed, Blocked, Outcome unknown |
| P50 / P95 | Typical / slowest |
| Ledger sources | Run record |
| Upstream slug, HTTPS base URL, Proxy credential name | Upstream name, MCPxy address, Credential for MCPxy |
| Operator label | Your name for the record |

A full 64-character revision hash is never shown. Show the first 8 characters, with a copy button.

## Behaviour

- **The 5-second refresh** never takes away the operator's place. Before a re-render, keep:
  - focus, matched by a stable key such as `data-key="server:harbor-tickets:edit"`
  - open `<details>`
  - checked boxes
  - typed text
  - scroll position
- **Needs you items** are full sentences, each with one action that opens the place to act. For example: "Review worklet" goes to `/worklets#worklet-<name>`, and "Test credential" goes to Credentials with that reference focused.
- **Motion:** none, apart from instant state changes. Respect `prefers-reduced-motion`.

## Technical limits

- **The console's Content-Security-Policy** allows only nonce'd `<style>` and `<script>`. That means no `style="…"` attributes in HTML, no inline event handlers, and no external fonts or stylesheets. All styling lives in classes in `console.css`. Scripts may set CSSOM properties for values that change at run time.
- **No new runtime dependencies** or build step. Plain HTML, CSS and JavaScript, as today.
- **localStorage** reads and writes are wrapped in try/catch. The page works without them.
