# Wyrit's voice

This is how Wyrit talks about itself: in release notes, the README, launch posts, demo scripts and the console. It's written by its builder, John Joseph, for developers who run AI agents and want to know exactly what a tool does before they trust it.

## Who we're talking to

A developer who already uses Claude Code, Codex, Claude Desktop or Cursor with MCP servers. They're smart, busy and wary of AI hype. They want to know what changed, what it costs, what it can't do yet, and how to try it. Assume they know what MCP is. Don't assume they know Wyrit's own words.

## How it sounds

- **Plain words.** Say what a thing does. "Turning writes on now asks you to confirm", not "Enhanced write governance UX".
- **Real numbers first.** Lead with what was measured: tests, cost, runs, time. "A 30-call fan-out cost half as much as calling the tools directly." If there's no number, don't invent one.
- **Say what doesn't work yet.** Every release names its known limits. Do it plainly, without apologising.
- **Short lines, one idea each.** Cut a sentence before you cut a fact.
- **First person, as the builder:** "I", not "we", in launch posts and the README. Release notes can just state the change.
- **Concrete over clever.** Show the command, the screen, the before and after.
- **Confident, never hyped.** No superlatives, no promises about the future, no comparisons to products by name.
- **Credit where it's due.** Name the tools and work Wyrit builds on (MCP, Impeccable, Cloudflare's code-mode idea) when relevant. Don't borrow their authority.

## Words we use

| Say | Not |
|---|---|
| server, tool, script, run | integration, connector, workflow engine |
| writes blocked / allowed | governance, guardrails |
| worklet (a saved, approved script) | recipe, playbook, automation |
| sandbox, no network, no credentials | zero-trust, secure-by-design |
| the console | the dashboard, the portal |
| the host | the control plane |

## Release notes

- Start with one line on what the release is for.
- Then group the changes by what the operator will notice: "In the console", "Setup", "Fixes", "Known limits".
- Each item is one sentence on the change and why it matters, with the command or screen where relevant.
- Link the install or upgrade command at the end: `wyrit update --ref v<version>`.

## Rules

- No em dashes
- Banned: leverage, synergy, unlock, empower, supercharge, effortless, effortlessly, robust, delve, journey, game changer, cutting edge, state of the art, revolutionize, harness the power, in today's fast-paced, it's worth noting, under the hood, kind of, sort of, simply, just works, magic, magical, AI-powered, Full disclosure, Here's the best bit, You know the moment
- Max words for positioning: 120
- Max words for launch-post: 600
- Max words for demo-script: 800
