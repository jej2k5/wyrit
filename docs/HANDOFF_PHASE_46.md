# Phase 46 handoff

App inventory is stored beside the run ledger in one report per host. Each report records the process ID and a heartbeat. The host refreshes the heartbeat every 15 seconds. On close, it marks its servers as not running and preserves the server names and skipped-server reasons.

The reader checks the current config revision and accepts a heartbeat up to 45 seconds old. On macOS and Linux it also checks whether the process exists. Older reports without a heartbeat appear as not running and use the file modification time as last seen.

The Servers page, Overview, and `wyrit status` and `wyrit doctor` show the last-seen time for stopped servers. The health totals count them separately. When live reports overlap, a connected report takes priority. If all reports for a server have stopped, the reader shows the most recent last-seen time.

Run `python3 -m unittest discover -s tests`. The liveness tests use a fake clock and process checks. They cover heartbeat refresh, shutdown, expiry, a missing process, and overlapping hosts.

Reports are retained for last-seen history. The number of files beside the run ledger grows with the number of sessions.
