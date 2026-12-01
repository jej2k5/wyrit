# Phase 45 handoff

Servers, Overview, `wyrit status`, and `wyrit doctor` include health reported by app hosts. Servers show **Not used yet** until the current app settings have been loaded. Restart an app session after upgrading if its previous Wyrit version wrote the last health report.

Startup failures show a reason. Stdio exit reasons include the exit code and a short stderr excerpt when it can be shown safely. Doctor adds one check to try for each failing server.

The Servers page can mark one app tool or a selection read-only. Wyrit saves the setting in `wyrit.toml` and applies it on the app's next request. Destructive tools and other unmarked writes stay denied. Removed servers leave their settings visible as unused.

## Operator console check

1. Open the Wyrit console. On **Servers**, check the counters and the source listed for `rea`, `debate-relay`, and `buildctl-discover`. Before opening a session with the current Claude Code settings, check for **Not used yet**.
2. Start a Claude Code session that uses Wyrit. Open **Overview** and compare the connected and exposed capability counts with **Servers**. Run `wyrit status` and compare the named rows with the console.
3. If `rea` keeps connecting, wait five seconds. If it times out, compare its reason on **Servers** with `wyrit doctor`. Check the reason for `buildctl-discover` if it is still down.
4. On **Servers**, mark `debate_inbox` read-only. Select `debate_status` and `debate_transcript` and choose **Mark the selected tools read-only**. Ask Claude Code to use those read tools through Wyrit. Check that write tools still show **write denied**.
5. Check that `wyrit.toml` contains the three classifications under `app_tools.policy."debate-relay".tools`. Check that the Claude Code settings file is unchanged.

The live Claude Code check is pending. Offline tests use temporary app settings and fake stdio servers.
