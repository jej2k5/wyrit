# Phase 28 handoff

The console's MCPxy page saves an ordinary Streamable HTTP server named
`mcpxy-pairing` in the Wyrit TOML. Enter the HTTPS base URL, upstream slug,
configured credential-store alias, and name of the secret containing the proxy
token. Wyrit builds the `/mcp/<upstream>` endpoint and sends the credential in a
Bearer Authorization header resolved by the host. The page shows discovered
tools and their effective Wyrit read or write classification.

Use a test upstream backed by read-only credentials and keep the MCPxy write
deny policy enabled. Select an advertised read and an advertised write, supply
schema-valid JSON arguments, and confirm that the write can safely be dispatched
once. Wyrit checks discovery, records the read, checks for a dispatched
`DENIED / WRITE_POLICY` response, and verifies guest isolation. The write
allowance exists in a private host for the selected capability during this
check. Wyrit closes that host after the probe. A skipped or failed probe does not count as a pass.
Inspect an unconfirmed write in the ledger and downstream before retrying.

The console stores all reports in `<config filename>.mcpxy.jsonl` next to the
TOML, with timestamps, endpoints, upstream slugs, structured step outcomes, and
Wyrit run IDs. The report omits arguments, result payloads, and credential
values. The MCPxy page shows the latest report. Overview prompts when the
current pairing has no passing report.

Use the Runs page to find the listed run IDs and each call's tool and dispatch
time. Match those calls in MCPxy's traffic log using the upstream, tool,
timestamp, and dedicated proxy credential identity. Confirm that MCPxy blocked
the write and verify the test upstream state. Record the MCPxy version and
the matching log entries with header values omitted.

Offline coverage uses the phase 20 fake over the existing MCP HTTP transport.
The protocol-level test exercises dispatch and recording with a simulated guest
exchange. The native integration test runs the same scenarios when the
platform permits the sandbox. A real MCPxy instance and its traffic log were
unavailable for this handoff.
