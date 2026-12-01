# Store and rotate a credential

Use this when an HTTPS server needs a credential in a request header.

## Before you start

Choose a store the host can access. Use the desktop store with a supported credential manager, the file store for secrets mounted in a container, or the systemd store for service credentials. See [Credentials](../CREDENTIALS.md#choose-a-store) for more stores and setup.

## Steps

1. Run `wyrit credentials stores` to check the stores.
2. Open **Credentials** in the console.
3. Select **Add** on an available writable store. For a read-only store, provision the entry at its source.
4. Enter `harbor-reference` in **Credential name**.
5. Enter the value in **Credential value**.
6. Select **Add credential**.
7. Reference the credential by name in the server's header settings. The host resolves it when opening the HTTPS session and sends it in the header. The script sandbox never receives the credential.
8. Select **Test** on the credential row.

![The Credentials page with the harbor-reference credential and its Test button](images/credentials.png)

## Check it worked

Read the test result. Wyrit checks discovery on servers using the reference or checks presence if it is unused. To replace the value, select **Rotate**, enter the replacement, then select **Rotate credential**. For a read-only store, update its source and use **Reload** on the store. Restart separate MCP hosts to refresh connections, then test again.

## Undo

Restore a previous value if it is still valid and safe to use. To remove an unused entry from a writable store, select **More**, then **Remove**.

## Related guides

- [Add an HTTPS server](add-a-server.md)
