# Worklets

A worklet is a JavaScript script with a name, an input schema, and a declared set of capabilities. Agents use `run_worklet` after an operator approves it. Wyrit checks the arguments and applies the same sandbox, budgets, and write policy as for other runs.

## Enable worklets

Add `worklets_path = "worklets"` at the top of the TOML file, before its first table. The path is relative to the TOML file. Reload the console and start a new MCP session.

## Propose a worklet

Use `propose_worklet` with a short name, description, JSON input schema, and JavaScript source. Use direct calls with literal IDs, such as `tools.call("hello.greet", {name: args.name})`. The input object is available as `args`. You can also open a successful run with retained source and select **Save as worklet**.

## Record a series of runs

1. Call `start_recording` with a name and goal in your MCP session.
2. Use `execute` or `run_worklet` for each step of the task in the same session.
3. Call `stop_recording` for the recorded steps and draft. Copy the recording ID to read it again with `get_recording`.
4. Read the draft's candidate inputs, capabilities, and dropped steps. Edit the draft and test reads with sample values. Check the downstream system before repeating any write with an unknown outcome.
5. Call `propose_worklet` with the recording ID in `recording`. You can also submit the draft from the Runs page.

A session can have one open recording. It closes after 60 minutes or when the session ends. The capture store retains recordings for up to seven days. Source retention settings can shorten step availability. To read a finished recording in the console, choose it on **Runs** and select **Open recording**.

## Use the agent skills

`record-a-worklet` guides the agent through starting, stopping, and inspecting a recording. `make-a-worklet` guides it through choosing inputs, testing, and proposing the script. The MCP prompts use the names `record_a_worklet` and `make_a_worklet`.

`wyrit setup` offers to install both skills when it detects Claude Code. Use `wyrit setup --print` to see the destinations and `wyrit status` to check installed files.

## Review and approve

Open **Worklets** in the console and expand the pending entry. Read the source, schema, and capability list. For a recording, compare the recorded steps with the source and inspect dropped steps. Enter your operator label and select **Approve** when the worklet is ready. The approved entry moves to the library, where you can see its run count and success rate.

If a required capability disappears or its classification or input schema changes, the worklet becomes stale and cannot run. Review it against the current capability before approving it again. Select **Retire** to disable an approved worklet. Select **Restore to review** on a retired entry to return it to the queue.

## Worked example

Use the `hello.greet` server from the [quickstart](QUICKSTART.md). Enable worklets and start a fresh Claude Code session. Ask Claude to call these Wyrit tools in order.

| Tool | Arguments |
| --- | --- |
| `start_recording` | `{"name":"Greeting","goal":"Greet a person by name"}` |
| `execute` | `{"source":"return await tools.call('hello.greet', {name: 'Ada'});"}` |
| `stop_recording` | `{}` |

The draft uses Ada as a candidate input. Open it on **Runs**, replace the script and input schema with the examples below, and submit it as `greet-person` with the description “Greet a person by name.”

```javascript
// Recorded step 1
return await tools.call("hello.greet", {name: args.name});
```

```json
{"type":"object","properties":{"name":{"type":"string"}},"required":["name"],"additionalProperties":false}
```

Approve `greet-person` in **Worklets**. Ask Claude to call `run_worklet` with `{"name":"greet-person","arguments":{"name":"Grace"}}`. Look for `Hello, Grace!` in the result and a new run in the library.
