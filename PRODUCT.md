# Wyrit console: product

## What it is

The Wyrit console is the control room for one person's Wyrit install. Wyrit lets AI agents (Claude Code, Codex, Claude Desktop, Cursor) run one script against many MCP tools in a sandbox. Credentials, write permission and the record of every run stay on the host. The console is where that person checks that all is well and changes what agents are allowed to do.

It runs locally at `wyrit console`. `wyrit demo` runs the same console on fictional data.

## Who uses it

- **The operator.** Usually a developer who installed Wyrit for themselves, with one or two agent apps. They glance at it between other work, and they open it on purpose when something needs them: a worklet to approve, a write that was blocked, a server that is down.
- **A first-time user.** Someone who just ran `npx github:jej2k5/wyrit`. They may not know MCP terms, and they need the console to explain itself.

There is one operator per install. There are no teams, roles or sign-in.

## What they come to do

1. **See whether everything is fine,** in one glance, from any page.
2. **Control writes.** See which servers and tools agents can change things with, and change that deliberately.
3. **Act on what needs them:** approve or reject a worklet, test a credential, look at a blocked write or a failed run.
4. **Look back at runs:** what ran, what each call did, and what was denied.
5. **Set up:** add servers, store credentials, pair MCPxy, set limits.

## Principles

- **Writes are blocked unless allowed, and the console shows it.** Write state is the most visible fact about every server. Turning writes on is never a single accidental click.
- **Plain words.** No internal names, raw settings keys or jargon in labels, headings or messages. Say what a thing does: "Time limit per run (seconds)", not `run_deadline`.
- **Honest about where things come from.** Say "from Claude Code", "set in Codex", "not used yet" or "not running", and never guess.
- **Every status is true.** No label without its count, and no alarm when nothing is wrong. "All clear" appears only when it is.
- **Nothing real in the demo.** `wyrit demo` never reads the operator's own app settings, servers or credentials.
- **It works for everyone.** Keyboard, screen reader, phone width, and both light and dark themes.

## Out of scope

Multi-user access, remote hosting of the console, editing an app's own MCP settings, and analytics beyond the run record.
