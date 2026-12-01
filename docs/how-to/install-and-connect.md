# Install Wyrit and connect your app

Use this when you want your app to run scripts through Wyrit.

## Before you start

Put Node.js, npm, and Git on PATH. Have Claude Code, Codex, Claude Desktop, or Cursor installed. Put `codex` on PATH for Codex registration. Setup detects Claude Desktop and Cursor from existing MCP config files. On Linux, follow the [sandbox verification guide](../LINUX.md) before running scripts.

## Steps

1. Run `npx github:jej2k5/wyrit`.
2. Follow the installer's PATH instructions if shown.
3. Run `wyrit setup` if you skipped setup during install.
4. Accept registration for each detected app you want to connect.
5. Accept skill installation if offered.
6. Restart the app.
7. Run `wyrit status`.

## Check it worked

Look for `Wyrit is registered with Codex.` or the same line with your app's name. In the app, ask the agent to find a read tool through Wyrit. Then run `wyrit console`. The status line at the top shows how many servers are connected, how many can write, and what needs you.

![The console Overview, with the status line at the top](images/status-line.png)

## Undo

Follow the uninstall guide to remove Wyrit and its registration.

## Related guides

- [Use the MCP servers already in your app](use-your-app-servers.md)
- [Update or uninstall Wyrit](update-and-uninstall.md)
