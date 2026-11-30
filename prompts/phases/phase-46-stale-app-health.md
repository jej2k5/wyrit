# Phase 46: Don't show health from a host that has stopped

Phase 45 counts app servers by the health that the host running inside the app reported. That host writes its report to a small file beside the run ledger (`app_tools.publish_app_inventory`), and `app_inventories()` trusts the file for as long as the app's config revision matches.

When the app session ends, `ConfiguredHost.close()` never updates the file. So the console, the Overview strip and `wyrit status` keep showing the last health the stopped host reported, for example "debate-relay: connected" with its tools, when nothing is running. The phase 45 review raised this as a medium finding marked fix.

Fix it and change nothing else.

- **Every report says who wrote it and when.** Record the host's process id and a heartbeat time. The running host refreshes the heartbeat on a short interval, by default every 15 seconds.
- **On a clean shutdown,** `ConfiguredHost.close()` rewrites the report with each server marked "not running". It keeps the server list and the skipped servers with their reasons.
- **A report counts as live** only while the heartbeat is recent (within about three intervals) and, on macOS and Linux, its process still exists. Anything else is "not running", which covers a crash or a killed process too.
- **Where it shows:**
  - The Servers page, the Overview strip and `wyrit status` / `wyrit doctor` show those servers as "not running (last seen <time>)".
  - They count them apart from the connected, connecting and down servers.
  - They never count them as connected.
- **Several hosts:** when two app sessions run at once, the reports must not wipe each other out. Merge by host, or keep one report per host, and a server counts as live if any live host reports it.

Every message is plain words.

Tests (offline, with a fake clock and fake process checks). Assert:
- A running host's report shows its health.
- After `close()`, status shows "not running" and no longer counts the server as connected.
- A report whose heartbeat is older than the window shows "not running" even without a clean shutdown.
- A report whose process no longer exists shows "not running".
- Two hosts don't overwrite each other, and the server stays live while either is running.
- Every existing test still passes.

Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
