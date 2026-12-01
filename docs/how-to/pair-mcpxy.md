# Pair MCPxy and run a live check

Use this optional setup to check a test upstream behind MCPxy.

## Before you start

Have your MCPxy instance's HTTPS address, a test upstream, and a saved MCPxy credential. Use read-only credentials and keep writes blocked in MCPxy. Choose a write that is safe to send once to the test upstream. It may take effect if MCPxy allows it.

## Steps

1. Run `wyrit console`.
2. Open **MCPxy pairing**.
3. Enter the URL in **MCPxy address**.
4. Enter the test upstream in **Upstream name**.
5. Select the **Credential store**.
6. Enter the saved name in **Credential for MCPxy**.
7. Select **Save pairing**.
8. Choose a **Tool** under **Check a read**.
9. Enter its **Arguments (JSON object)**.
10. Choose a safe test **Tool** under **Check that writes are blocked**.
11. Enter its **Arguments (JSON object)**.
12. Check **I have verified that the selected write can safely be dispatched once.**
13. Select **Run live check**.

![The MCPxy pairing page](images/mcpxy.png)

## Check it worked

Read **Latest live check** for the discovery, read, write, and sandbox results. Open the linked runs. If Wyrit could not confirm that MCPxy blocked the write, check the test upstream before repeating it.

## Undo

Open **Servers** and find the `mcpxy-pairing` server. Select **More**, then **Remove**. Read the confirmation before removing the pairing.

## Related guides

- [Store and rotate a credential](store-a-credential.md)
- [Read a run and check each call](read-a-run.md)
- [Console pairing reference](../CONSOLE.md#mcpxy-pairing)
