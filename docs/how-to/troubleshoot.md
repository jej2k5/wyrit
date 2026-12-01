# Troubleshoot a Wyrit install

Use this when Wyrit is missing from an app, a server is down, a write is blocked, or the console will not open.

## Before you start

Open a terminal. If you use a separate config, pass `--config` with its path to the commands below.

## Steps

1. Run `wyrit doctor`.
2. Read the `FAIL` lines for the affected component.
3. If a server stays **Connecting**, check whether it answers MCP initialization. For a server in `wyrit.toml`, open **Servers**, choose **Edit**, and use **Test connection**.
4. If a server shows **Down**, read the reason on the card. Check PATH if the command was not found. For HTTPS, check the URL and test the credential. For an app server, fix the connection in the app that owns it.
5. For a blocked write, read the call's reason under **Runs**. Follow the write settings guide if Wyrit blocked an intended change. If the server denied it, check the server's policy.
6. If the app does not show Wyrit, run `wyrit setup` and restart the app.
7. If the console does not open in a browser, run `wyrit console` and open the loopback address printed in the terminal. If port 4790 is occupied, try `wyrit console --port 4791`.

## Check it worked

Rerun `wyrit doctor`. If you changed the console port, pass the same `--port` to doctor. Check startup messages in the launching terminal and MCP launch errors in the app's logs. Use the server reason in **Servers** for downstream connection errors. By default, the run ledger is `$XDG_STATE_HOME/wyrit/runs.jsonl` or `~/.local/state/wyrit/runs.jsonl`. Retained capture lives beside it in `runs.jsonl.capture.sqlite3`. See [Reference](../REFERENCE.md) for `ledger_path`.

## Related guides

- [Use the MCP servers already in your app](use-your-app-servers.md)
- [Allow writes on a tool or server](allow-writes.md)
- [Read a run and check each call](read-a-run.md)
