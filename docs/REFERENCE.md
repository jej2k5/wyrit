# Wyrit reference

## Commands

- `wyrit setup` creates a starter config and offers to register Wyrit and its skills. Use `--print` to preview client changes and `--no-open` to skip the console. `--yes` accepts registration changes.
- `wyrit console` serves the local management console. Use `--no-open` to leave browser launch to the operator.
- `wyrit demo` serves the console with temporary fictional state. `--no-open` skips browser launch.
- `wyrit mcp` serves Wyrit's tools over standard input and output. MCP clients normally launch it.
- `wyrit status` prints install, client, config, and console state. `wyrit doctor` also probes local dependencies and sandbox support.
- `wyrit update` updates from the recorded install source and refreshes installed skills. `--ref` selects a source ref.
- `wyrit credentials stores` lists stores. `set` adds or updates a writable entry. `list` lists entries where supported. `test` takes a server name and checks its connection. `rm` removes a named entry. `--force` permits removal of a referenced entry. `--store` selects an alias.
- `wyrit uninstall` removes client registrations, installed Wyrit skills, and the Wyrit tool. If an app cleanup fails, Wyrit reports what may remain, gives a way to remove it, continues with the other cleanup, and exits with a nonzero status. Uninstall keeps the config and credentials by default. With `--purge`, Wyrit checks that it can read the configured desktop credentials, lists their names, and asks for confirmation before changing anything. Declining cancels the uninstall. `--yes` skips the prompts and still lists the names. Purge removes the config, install record, and listed credentials. External stores keep their entries.

Use `--config` to select a TOML file. The default is `$XDG_CONFIG_HOME/wyrit/wyrit.toml` or `~/.config/wyrit/wyrit.toml` on Unix, and `%APPDATA%/wyrit/wyrit.toml` or the user's `AppData/Roaming` equivalent on Windows. `--port` defaults to 4790 and accepts 1 through 65535. `-h` and `--help` show parser help.

## MCP clients

Setup detects Claude Code, Claude Desktop, Cursor, and Codex. For Codex, detection uses the `codex` command on PATH or `$CODEX_HOME/config.toml`. The default Codex home is `~/.codex`. Registration and removal require the `codex` command.

Use `wyrit setup --print` to see the registration command and skill paths. To register with Codex manually, substitute the absolute paths to your installed Wyrit launcher and config file.

```sh
codex mcp add wyrit -- /absolute/path/to/wyrit mcp --config /absolute/path/to/wyrit.toml --tools-from codex
```

Setup adds `--tools-from` to an earlier registration with the same launcher and config. If setup finds a different Wyrit entry in Codex, run `codex mcp remove wyrit` and rerun setup. Setup can install `record-a-worklet`, `make-a-worklet`, and `use-wyrit` for Claude Code and Codex. Update refreshes the skills installed by Wyrit. Uninstall offers to remove those skills and the Wyrit registration.

## App servers

`wyrit mcp --tools-from APP` selects `claude-code`, `codex`, `claude-desktop`, or `cursor`. Without the flag, Wyrit recognizes the MCP client names `claude-code` and `codex-mcp-client`. If a recognized app disagrees with the flag, the flag wins and Wyrit records the difference in status and Runs.

Claude Code contributes user servers, local servers for the working directory, and approved servers from that directory’s `.mcp.json`. Codex contributes enabled entries from `$CODEX_HOME/config.toml`. Claude Desktop and Cursor contribute servers from their user MCP settings.

Wyrit reads app settings at startup and checks for changes when handling MCP messages. It supports stdio and Streamable HTTP with headers over HTTPS. It skips app-managed sign-in, app bundles, unsupported transports, its own registration, and invalid entries. App credentials stay in the app config and the trusted host uses them at runtime. Shell-style variable references such as `${VAR}` resolve from the Wyrit process environment.

A server in `wyrit.toml` wins when names match. Writes are denied for imported servers. Set `enabled = false` in `[app_tools]` to turn off imports, or list server names in `exclude` to leave them out. `wyrit status` and `wyrit doctor` show each imported server's source and last reported health. Wyrit shows **Not used yet** until an app session loads the current app settings.

Wyrit keeps reports from stopped hosts and hosts with expired heartbeats for 24 hours from their last heartbeat. Older reports without a heartbeat use the file modification time. Host shutdown and report reads remove expired history. Wyrit keeps each app's newest report so it can show when that app's servers were last seen.

Use the Servers page to mark an app tool read-only or add a setting to `wyrit.toml`:

```toml
[app_tools.policy."debate-relay".tools.debate_inbox]
classification = "read"
```

A tool with `readOnlyHint: true` and no destructive hint is read-only by default. App tools marked destructive stay classified as writes. Wyrit keeps saved tool policy when an app server is removed.

Wyrit treats all imported HTTP header values as secrets, including values from Codex's `bearer_token_env_var` and `env_http_headers`. For imported stdio servers, Wyrit protects values that match a credential pattern under any key. Add exact environment variable names to `[app_tools].secret_keys` to protect additional values.

Wyrit splits environment keys at underscores, hyphens, dots, spaces, and transitions from lowercase to uppercase. It compares the resulting parts without regard to case. A part matches if it equals `TOKEN`, `KEY`, `SECRET`, `PASSWORD`, `PASSWD`, `PASS`, `AUTH`, `CREDENTIAL`, `CREDENTIALS`, `PAT`, `PWD`, or `PGPASS`. A part also matches if it ends in `TOKEN`, `KEY`, `SECRET`, `PASSWORD`, `CREDENTIAL`, or `CREDENTIALS`. The part `MONKEY` is exempt from the suffix rule.

The name rule protects values under `GITHUB_PAT`, `apiKey`, `APIKEY`, `CLIENTSECRET`, and `PGPASS`. It treats `PYTHONPATH`, `ALLOWED_PATHS`, `AUTHOR`, `KEYBOARD_LAYOUT`, and `MONKEY` as plain configuration names.

`NAME`, `TOOL`, and `HEADER` stand for names that you choose or tool names advertised by the server. Use transport and store options only with their corresponding types. Relative ledger, worklet, and credential file paths are based on the TOML file. The default ledger is `$XDG_STATE_HOME/wyrit/runs.jsonl` or `~/.local/state/wyrit/runs.jsonl`. Deadline and timeout values are seconds. Output limits are bytes.

<!-- Generated reference start -->

## Command flags

| Command | Arguments | Flags |
| --- | --- | --- |
| `wyrit` | None | `-h, --help` |
| `wyrit console` | None | `-h, --help, --config, --port, --no-open` |
| `wyrit credentials` | None | `-h, --help, --config` |
| `wyrit credentials list` | None | `-h, --help, --config, --store` |
| `wyrit credentials rm` | NAME | `-h, --help, --config, --store, --force` |
| `wyrit credentials set` | NAME | `-h, --help, --config, --store` |
| `wyrit credentials stores` | None | `-h, --help, --config` |
| `wyrit credentials test` | NAME | `-h, --help, --config` |
| `wyrit demo` | None | `-h, --help, --port, --no-open` |
| `wyrit doctor` | None | `-h, --help, --config, --port` |
| `wyrit mcp` | None | `-h, --help, --config, --tools-from` |
| `wyrit setup` | None | `-h, --help, --config, --port, --no-open, --yes, --print` |
| `wyrit status` | None | `-h, --help, --config, --port` |
| `wyrit uninstall` | None | `-h, --help, --config, --yes, --purge` |
| `wyrit update` | None | `-h, --help, --config, --ref` |

## Configuration keys

| Key | Default |
| --- | --- |
| `app_tools` | {} |
| `credentials` | {} |
| `ledger_path` | Wyrit state directory / runs.jsonl |
| `limits` | {} |
| `recipes_path` | Unset. Deprecated alias for worklets_path |
| `servers` | {} |
| `worklets_path` | Worklets disabled |
| `app_tools.enabled` | true |
| `app_tools.exclude` | [] |
| `app_tools.policy` | {} |
| `app_tools.secret_keys` | [] |
| `servers.NAME.args` | [] |
| `servers.NAME.capabilities` | {} |
| `servers.NAME.command` | Required for stdio |
| `servers.NAME.deny_writes` | true |
| `servers.NAME.enabled` | true |
| `servers.NAME.exclude` | [] |
| `servers.NAME.expose` | Required |
| `servers.NAME.headers` | {} |
| `servers.NAME.limits` | {} |
| `servers.NAME.namespace` | Required |
| `servers.NAME.transport` | Required |
| `servers.NAME.url` | Required for HTTP |
| `servers.NAME.capabilities.TOOL.classification` | Read when readOnlyHint is true and destructiveHint is false or absent. Otherwise write |
| `servers.NAME.capabilities.TOOL.deny_writes` | Inherit server policy |
| `servers.NAME.headers.HEADER.env` | Required for environment references |
| `servers.NAME.headers.HEADER.field` | Store default or entire value |
| `servers.NAME.headers.HEADER.prefix` | "" |
| `servers.NAME.headers.HEADER.secret` | Required for store references |
| `servers.NAME.headers.HEADER.store` | credentials.default |
| `credentials.default` | auto |
| `credentials.stores` | {} |
| `credentials.stores.NAME.address` | Required for Vault |
| `credentials.stores.NAME.ca_bundle` | Unset |
| `credentials.stores.NAME.cache_seconds` | 300 |
| `credentials.stores.NAME.field` | Required for Vault. 1Password uses password |
| `credentials.stores.NAME.items` | {} |
| `credentials.stores.NAME.mount` | secret |
| `credentials.stores.NAME.namespace` | Unset |
| `credentials.stores.NAME.path` | File store uses /run/secrets. Vault uses an empty path |
| `credentials.stores.NAME.prefix` | "" |
| `credentials.stores.NAME.project` | Required for GCP |
| `credentials.stores.NAME.region` | Required for AWS |
| `credentials.stores.NAME.role_id` | Required for Vault AppRole |
| `credentials.stores.NAME.secret_id_file` | Required for Vault AppRole |
| `credentials.stores.NAME.service_account_token_file` | Unset. 1Password uses desktop integration |
| `credentials.stores.NAME.token_file` | Required for Vault unless using AppRole |
| `credentials.stores.NAME.type` | Required |
| `credentials.stores.NAME.vault` | Required for 1Password |
| `credentials.stores.NAME.vault_url` | Required for Azure |
| `credentials.stores.NAME.version` | latest |
| `limits.call_timeout` | 5.0 |
| `limits.max_calls` | 32 |
| `limits.max_output_bytes` | 16384 |
| `limits.run_deadline` | 10.0 |
| `servers.NAME.limits.call_timeout` | Inherit global limit |
| `servers.NAME.limits.max_calls` | Inherit global limit |
| `servers.NAME.limits.max_output_bytes` | Inherit global limit |
| `servers.NAME.limits.run_deadline` | Inherit global limit |

<!-- Generated reference end -->

## MCP tools and prompts

| Tool | Arguments and result |
| --- | --- |
| `search` | `query`. Finds relevant capabilities and approved worklets. |
| `execute` | `source`. Runs an async JavaScript function body and returns its run result. |
| `start_recording` | `name`, `goal`. Opens a recording in the current MCP session. |
| `stop_recording` | No arguments. Closes the recording and returns its steps and draft. |
| `get_recording` | `recording` ID. Reads retained steps and a draft. |
| `propose_worklet` | `name`, `description`, `input_schema`, `source`. Optional `recording` ID and `proposer_note`. Saves a pending worklet. |
| `run_worklet` | `name`, `arguments`. Runs an approved worklet with validated inputs. |

The two worklet tools require `worklets_path`. The following prompts contain the corresponding agent skills.

| Prompt | Use |
| --- | --- |
| `record_a_worklet` | Start, stop, and read a recording. |
| `make_a_worklet` | Choose inputs, test, and submit a worklet. |
| `use_wyrit` | Choose when to use Wyrit for a job and how to start. |

## Outcomes and codes

A run and its individual actions have separate outcomes. A failed run can contain successful actions. Check the downstream system before retrying an action with an unknown outcome.

| Outcome or code | Meaning |
| --- | --- |
| `SUCCESS` | The run returned a JSON value. |
| `FAILED` | The run or call failed. Read its reason and the individual call outcomes. |
| `TIMED_OUT` | The run exceeded its deadline. |
| `CANCELLED` | The run was cancelled. |
| `DISPATCHED` | The action is in flight. It has no terminal result yet. |
| `SUCCEEDED` | The call completed successfully. |
| `DENIED` | The call was refused by authorization or policy. |
| `UNKNOWN` | The host cannot determine whether the action completed. |
| `NOT_AUTHORIZED` | The run lacks permission or the downstream refused the call. |
| `WRITE_POLICY` | Wyrit or the downstream blocked a write. |
| `WORKLET_UNDECLARED` | The script requested a capability outside the approved declaration. |
| `INVALID_ARGUMENTS` | Arguments failed the call protocol or the tool's input schema. |
| `INVALID_RESULT` | The reply was malformed, unsupported, sensitive, or failed validation. |
| `RESULT_TOO_LARGE` | The reply exceeded the capability result limit. The action may have succeeded. |
| `OUTCOME_UNKNOWN` | The host lacks a definitive downstream result. |
| `CALL_TIMEOUT` | The call exceeded its timeout. A dispatched action may still complete. |
| `DISPATCH_UNAVAILABLE` | The connection or dispatcher was unavailable before sending. |
| `TOOL_ERROR` | The tool reported an error. |
| `EXECUTION_FAILED` | JavaScript execution or serialization failed. |
| `OUTPUT_TOO_LARGE` | The final return value exceeded the output limit. |
| `CONNECTION_DROP` | The session ended during dispatch and the outcome is unknown. |
| `TOOL_POLICY` | MCPxy refused the tool before forwarding. |
| `METHOD_POLICY` | MCPxy refused the method before forwarding. |
| `SIZE_LIMIT` | MCPxy refused the request size. |
| `PLAN_CAP` | MCPxy refused the request because the plan cap was reached. |
| `REDACTION_REQUIRED` | MCPxy refused because required redaction was missing. |
| `POLICY_UNAVAILABLE` | MCPxy could not resolve the policy and refused the request. |
| `CREDENTIAL_MAPPING` | MCPxy could not map the proxy credential. |
| `UPSTREAM_NOT_AUTHORIZED` | MCPxy refused access to the requested upstream. |
