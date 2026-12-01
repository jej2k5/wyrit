# Use the MCP servers already in your app

Use this when you want Wyrit to call a server your app already uses.

## Before you start

Register Wyrit with the app. Wyrit imports supported stdio and HTTPS Streamable HTTP servers. The app keeps its connection settings.

## Steps

1. Start a Wyrit session in the app. Wyrit reads that app's settings and checks for changes on later requests.
2. Run `wyrit console`.
3. Open **Servers**.
4. Expand **From your apps**. **Not used yet** means an app session has yet to load the current settings. **Not running** means the reported sessions have stopped or expired.
5. Choose **Mark read-only** beside a tool you have verified only reads. A tool marked destructive stays classified as a write.
6. To omit a server from Wyrit, add its name to `exclude` in `[app_tools]` in `wyrit.toml`. For example:

   ```toml
   [app_tools]
   exclude = ["cedar-crm"]
   ```

## Check it worked

![The Servers page with From your apps open, showing an app server that is not used yet](images/servers-app-servers.png)

Make another Wyrit request from the app. Select **Reload** in the console if you edited the file. Check that the tool is read-only or that the excluded server is gone from the app server list.

## Undo

Remove the name from `exclude` to import it again. To undo a read-only override, remove its `classification = "read"` setting under `app_tools.policy`. See the [configuration reference](../REFERENCE.md).

## Related guides

- [Install Wyrit and connect your app](install-and-connect.md)
- [Add an HTTPS server](add-a-server.md)
