# Add an HTTPS server

Use this when you want to configure an MCP server directly in Wyrit.

## Before you start

Get the HTTPS Streamable HTTP endpoint and store the credential it needs. The fictional Harbor address shows the format. Use your own endpoint for a live connection.

## Steps

### In the console

1. Open **Servers**.
2. Select **Add server**.
3. Enter `harbor-tickets` in **Name**.
4. Enter `tickets` in **Tool name prefix**.
5. Choose **Web address** under **How it connects**.
6. Enter the endpoint in **Web address**.
7. Select **Add header**.
8. Enter `Authorization` in **Header name**.
9. Choose **Credential store** under **Reference source**.
10. Enter `harbor-reference` in **Variable or credential name**.
11. Enter `Bearer ` with its trailing space in **Prefix (optional)** if the server uses bearer authentication.
12. Select **Test connection** and look for `Connection succeeded.` followed by the tool count.
13. Select **Save server** after the test passes.

![The Add server form on the Servers page](images/add-server.png)

### In wyrit.toml

1. Add the server and header tables. This example uses the default credential store.

   ```toml
   [servers.harbor-tickets]
   namespace = "tickets"
   transport = "http"
   url = "https://harbor-tickets.invalid/mcp"
   expose = "all"

   [servers.harbor-tickets.headers]
   Authorization = { secret = "harbor-reference", prefix = "Bearer " }
   ```

2. Select **Reload** in the console.
3. Start a fresh app session.

## Check it worked

Look for **Connected** on the server card. Open **Tools and writes** to check for the expected tools under **Tools agents see**.

## Undo

Open the server's **More** menu and select **Remove**. Read the confirmation before removing it.

## Related guides

- [Store and rotate a credential](store-a-credential.md)
- [Allow writes on a tool or server](allow-writes.md)
