# Phase 35 handoff

- Recording writes retry twice after a busy error, with 20 ms and 50 ms pauses. A run still returns its own result if capture fails. Stop, the draft, and worklet review list any missing run IDs. Drafts leave out writes while a run is missing or still pending.
- The recording closes at the 60-minute limit or when its session ends. `stop_recording` returns an automatically closed recording with its close time and reason. The next run result for the same session reports the reason once. Call `get_recording` with the ID to retrieve retained steps and the draft after reconnecting.
- New ledger entries use `worklet`. The ledger and bench readers accept the old field without editing historical lines.
- Review compares capability call counts parsed from the proposed source with calls in successful recorded steps. Repeated calls to the same capability are matched in recorded order. The proposer’s note appears separately.

Recovery stores missing run IDs and closure metadata in a private file beside the capture database. The capture database must still be readable to return saved steps during a write lock. Recovery stores no source or call payloads.

Run the offline checks with `python3 -m unittest discover -s tests`.
