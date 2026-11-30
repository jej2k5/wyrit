# Worklets

A worklet is a reviewed JavaScript script with a named input schema. An agent runs an approved worklet with `run_worklet`. Calls go through Wyrit's sandbox, capability allowlist, budgets and write policy.

## Record a worklet

Call `start_recording(name, goal)` in your MCP session. Use `execute` or `run_worklet` for each part of the task. Then call `stop_recording`. A session can have one recording at a time. It closes after 60 minutes or when the session ends.

The Runs page can also start and stop a recording for a connected session. To use earlier runs, select them and choose **Make a worklet**. The draft uses retained call arguments. For a run made outside a recording, enable payload capture for the capability's server before running it if you need the arguments. Older runs may show source and call outcomes with missing arguments.

The draft lists candidate inputs and the capabilities it calls. It leaves failed attempts and redacted values out of the script. Check the recorded outcomes before repeating writes. The private capture store holds the recording for up to seven days. Source retention settings can shorten availability.

## Submit and review

Edit the draft to add inputs and test the script. Keep the recorded step comments for steps that the script uses. Call `propose_worklet` with the recording ID in `recording` or submit the draft from the Runs page. Open **Worklets** to review the source, input schema, capabilities and recorded steps. The worklet needs operator approval before an agent can run it by name.

## Agent skills

`record-a-worklet` teaches the agent when to record. `make-a-worklet` covers choosing inputs, testing, and proposing the script. Both are available as MCP prompts with underscores in their names. `wyrit setup` offers to install them for Claude Code. Use `wyrit setup --print` to see the paths or `wyrit status` to see installed files.
