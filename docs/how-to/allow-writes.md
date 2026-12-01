# Allow writes on a tool or server

Use this when an agent needs to make a change through a server configured in Wyrit.

## Before you start

Check the target server and tool. Turning writes on lets the agent call the allowed tools to change data downstream. For example, `tickets.close-ticket` can close a ticket. Try the controls with fictional data using `wyrit demo`.

## Steps

1. Open **Servers**.
2. Select **Change** on the server's write block.
3. Choose **Allow writes** under **Writes for close-ticket** to allow one tool. For the whole server, choose **Allow writes** under **Server default**. The default covers future tools that inherit it. Per-tool overrides still apply.
4. Select **Save write settings**.
5. Review the confirmation and select the allow button. For one newly allowed tool, it reads **Allow writes on 1 tool**. If changing the server default enables no current tools, the button names the server and says that it covers future tools.

To allow one tool in `wyrit.toml`, add this table to the existing config:

```toml
[servers.harbor-tickets.capabilities.close-ticket]
deny_writes = false
```

To allow writes by default, put `deny_writes = false` in the existing `[servers.harbor-tickets]` table. Select **Reload** after editing the file.

## Check it worked

Check the server's write block. The policy applies on the agent's next request.

## Undo

Select **Undo** within 10 seconds of saving in the console. Later, use **Change** to restore the old setting. For TOML edits, restore the prior `deny_writes` values and select **Reload**. Handle any changes already made in the downstream system.

## Related guides

- [Read a run and check each call](read-a-run.md)
