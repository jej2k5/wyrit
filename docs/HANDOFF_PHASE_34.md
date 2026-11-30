# Phase 34 handoff

## Try it with Claude Code

1. Check out the branch containing Phase 34. From its root run `uv tool install --reinstall .`.
2. Run `wyrit setup --yes --no-open`. Set `worklets_path` in the Wyrit config and connect a server that exposes a read capability. Start `wyrit console` and launch a new Claude Code session.
3. Ask the agent to record a two-run task. For example, ask it to look up two items with separate `execute` calls to the same read capability, then stop recording.
4. Ask the agent to make a worklet from that recording. Have it test two input sets and submit a proposal with the recording ID.
5. Open **Worklets** in the console. Check the proposed source, inputs, recorded calls and their outcomes. Enter your operator label and approve the proposal. Ask the agent to run it by name.
6. On **Runs**, select the two recorded runs and choose **Make a worklet**. Compare the draft with the one returned by `stop_recording`.

Run the offline suite with `python -m unittest discover -s tests`. See [Worklets](WORKLETS.md) for capture retention and review details.
