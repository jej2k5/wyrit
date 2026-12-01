# Phase 50 handoff

The console now uses a shared label table for run outcomes, call outcomes, worklet states, server health and connection types. Worklet revisions show eight characters and can be copied. Every tab uses the banner palette, wordmark and theme buttons. The favicon is a regular SVG file served by the console.

- Credentials keeps Test on each row. Writable stores also show Add and Rotate. Remove opens the existing confirmation dialog from More.
- Worklets shows Approve and Reject without expanding source. If a required tool is unavailable, the row says why approval is blocked. The console remembers the reviewer's name when browser storage is available.
- Runs puts the feed first. Each selection checkbox sits beside its disclosure, which names the run time, outcome and ID. Recording controls are grouped, and activity, limits, connection history and capture settings are folded below the feed. The outcome filter distinguishes failed runs from failed calls. Existing links with unqualified outcome filters still work.
- MCPxy explains optional pairing and names the fields in plain words. Reload stays disabled with a visible reason until the pairing is saved.
- Disconnected servers show the write policy from settings when available. Allowing writes for future tools requires confirmation even before any tools are discovered. Undo also requires confirmation when it restores write access. Remove sits below a divider in the server menu. Hide and Show name the tool and server.

## Verification

Run `python3 -m unittest discover -s tests`. The suite reported 245 tests with 42 skips and no failures. It covers the console API, offline rendering, the three demo tours, write confirmation, theme keyboard controls, palette contrast and the regular favicon asset.

Chrome exited before opening a page because it could not create a profile socket in this environment. The browser layout check at 1440px remains unverified.
