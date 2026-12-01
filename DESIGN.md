# Wyrit console: design

The direction is **Control room**, chosen by the operator on 2026-11-27 and confirmed on 2026-12-01 from three Servers mockups. The reference drawing is `docs/design/control-room-servers.html`. It shows the Servers page in the dark theme with fictional data. Where this file and the drawing differ, this file wins.

Mode: Operate. The console is a tool people use to get something done. Its character comes from precision, a status you can trust, and write state you can't miss, not from decoration.

## Layout

- **Status line,** always visible at the top of every page (a `header` landmark), in this order:
  - "Wyrit"
  - The overall state pill
  - Four facts: servers connected, how many can write, waiting for you, last run
  - A quiet "Live · updates every 5 s"
  - The theme switch (three icons), on the right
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

Every server shows its write state as a block with the banner's shield icon and plain words:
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
| `--base` | #11100e | oklch(.985 .004 75) | page |
| `--panel` | #191815 | oklch(.96 .004 75) | status line, cards, panels |
| `--raised` | #211f1c | oklch(.93 .004 75) | buttons, hover rows |
| `--line` | #3a3732 | oklch(.85 .004 75) | dividers only |
| `--control-border` | oklch(.52 .006 70) | oklch(.60 .006 75) | inputs, buttons, selects |
| `--ink` | #f1eee8 | oklch(.22 .008 75) | text |
| `--muted` | #b9b3a8 | oklch(.47 .008 75) | secondary text |
| `--accent` | #4cb8c9 | oklch(.47 .11 205) | links, current tab, primary button |
| `--ok`, `--warn`, `--error`, `--denied` | #5fc27a, #e3b341, #ef7a68, #c58af0 | current light values | status words and icons |

Each status colour also has a quiet background and border tint for pills and write blocks.

Contrast floors (enforced by tests):
- Text 4.5:1, including 11–13px labels, on every surface it sits on (`--base`, `--panel`, `--raised`).
- Control borders 3:1 against their background.
- Status never relies on colour alone: always a glyph or icon plus a word.

## Type

- **Body:** system-ui, 14px/1.5.
- **Headings:** system-ui. Page title 28px, section 16–18px.
- **Monospace:** JetBrains Mono from the bundled `jetbrains-mono-latin.woff2`, with no web font requests, for server and tool names, IDs, numbers, times and code.
- **No all-caps labels,** except the quiet "LIVE" marker and the tracked panel labels in Brand.

## Brand (from the README banner)

The console carries the same look as the README banner (`.github/banner.html`), so the repo page and the running product feel like one thing.

- **Mark and wordmark:** the status line starts with the banner's mark, a teal rounded square (radius 22% of its size) with `{w}` in bold JetBrains Mono in the page colour, then "wyrit" in heavy (800) system sans with tight letter spacing. 28px mark in the status line. The same mark is the favicon (an inline SVG data URI is not allowed by the CSP, so ship it as `assets/favicon.svg`).
- **Dark palette:** the dark theme uses the banner's colours exactly:
  `--base #11100e`, `--panel #191815`, `--raised #211f1c`, `--line #3a3732`, `--ink #f1eee8`, `--muted #b9b3a8` (the banner's `--ink-2`), `--accent #4cb8c9`, `--accent-strong #2f8f9e` (borders of accent things), `--ok #5fc27a`, `--warn #e3b341`, `--error #ef7a68`, `--denied #c58af0`. The banner's `--ink-3 #8a8479` is for decoration only (dividers, the dot grid), never for text: it fails 4.5:1. `--control-border` stays a separate token that reaches 3:1. The light theme keeps its own set from the Colour table.
- **Dot grid:** the page background (`--base`, dark theme only) carries the banner's faint dot grid: `radial-gradient` dots at 7% ink, 26px apart. Panels and cards sit on it, opaque. No grid in the light theme or behind text that isn't on a panel.
- **Panels and cards:** 1.5px `--line` borders; 12px radius for panels and server cards (status line, Live activity, dialogs), 8px for rows and inner cards; `--raised` fill for cards inside panels, as in the banner's chips.
- **Section labels:** the banner's small tracked labels ("YOUR AGENT", "DISPOSABLE SANDBOX") are allowed for panel labels only: 12px, weight 600, letter spacing .14em, uppercase, in `--muted`, never in a table heading. This replaces the "no all-caps" rule for panel labels.
- **Tool and call chips:** tool names show as the banner's chips: mono 13px, teal text on a 12% teal tint, 5px radius. Call results in Live activity and Runs show as outlined chips like the banner's server calls: mono 12.5px, text and a 45% border in `--ok` (read · ok), `--warn` (write · ok, since something changed), `--denied` (write · blocked) or `--error` (failed).
- **Icons:** the banner's stroke icons (2.1 stroke, round caps), inline SVG, `aria-hidden` next to their words: key for Credentials (in `--warn`), shield for Tools and writes and the write-state block (matching the block: `--ok` when blocked, `--warn` when allowed), ledger for Runs (in `--ok`), and the agent app icons (terminal for Claude Code, screen for Claude Desktop, play for Cursor, braces-in-circle for Codex) beside "from <app>". This replaces the lock icon in the write-state block.
- **The sandbox look:** the run source viewer and worklet source use the banner's sandbox panel: a 1.5px dashed `--accent-strong` border, 10px radius, `--base` fill, mono 14.5px, with the banner's code colours (comments `--muted`, keywords `--accent`, strings `--warn`).
- **Empty Overview:** before any run, Overview shows the banner's line "Find. Compose. Run. Reuse." with "Reuse." in teal, one sentence on what Wyrit does, and the install-style chip `$ wyrit setup` in the banner's install style.
- **Theme switch:** three icon buttons side by side in the status line, replacing the dropdown: System (monitor), Light (sun), Dark (moon), drawn in the banner's stroke style. Built as a labelled radio group ("Theme"): the current one is filled with `--raised` and marked checked, arrow keys move between them, each has an accessible name and hover title ("Use light theme"). Targets at least 32px in the status line, 44px on touch. The choice is remembered with guarded localStorage, as before.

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
