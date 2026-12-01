# Phase 49 handoff

On Servers and Tools and writes, **Change** opens the write settings for a configured server. Select settings and choose **Save write settings**. If any tools gain write access, the second step names the server and lists those tools. It explains that the change applies to the agents’ next request. Changing the server default to allow writes also warns that tools discovered later can inherit it. Blocking writes needs one save.

Each save uses one revision-checked update to `wyrit.toml`. **Undo** is available for 10 seconds. It restores the previous write settings, including whether a tool inherited the server default. If the file has changed since the save, Undo reports the revision conflict. App servers keep their existing tool controls under **Tools for**.

Tools and writes shows write state by server, then tool visibility and limits. The largest result is displayed in KB using 1,024 bytes per KB. There is one limits form for all servers and one per configured server.

Server and credential removal are under **More**. The removal dialogs list the tools agents lose or the server headers that reference the credential. A credential still in use must be unlinked before removal. Cancel and Escape close the dialog without applying its action. Focus returns to the opener by its stable key when the row is still present.

## Verification

The offline Node checks cover confirmation, Cancel, Escape, focus restoration after a refresh, read-only tools, and Undo expiry. The console API checks cover validation, atomic policy changes, and exact restoration of the previous settings in the test file. The existing CSP check rejects inline style attributes. `python3 -m unittest discover -s tests` ran 245 tests with 42 skips. Live browser verification was blocked. The environment denied the demo’s local port bind, and the installed Chrome exited during startup.
