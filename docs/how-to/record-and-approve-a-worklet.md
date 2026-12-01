# Record and approve a worklet

Use this when a job keeps coming up and you want an agent to run the same reviewed script by name.

## Before you start

Connect your app. Install the `record-a-worklet` and `make-a-worklet` skills where supported. Add `worklets_path = "worklets"` before the first table in `wyrit.toml`. Reload the console and start a new app session.

## Steps

1. Ask the agent to use `record-a-worklet` to start a recording with a name and goal.
2. Run the job through Wyrit in the same app session.
3. Ask the agent to stop the recording and keep its ID.
4. Ask the agent to use `make-a-worklet` with that ID to choose inputs, test reads, and propose the script. The MCP prompts are `record_a_worklet` and `make_a_worklet`.
5. Open **Worklets**.
6. Expand the proposal in **Review queue**.
7. Compare **Source**, **Input schema**, and **Tools** with **Recorded steps**. Check which steps the draft dropped.
8. Enter **Your name for the record**.
9. Select **Approve**.
10. Ask the agent to call `run_worklet` with the approved name and arguments.

![A worklet waiting for review, with its source, recorded steps, tools, and Approve](images/worklet-review.png)

## Check it worked

Find the worklet in the library and check its run history. Compare the result with the job you recorded.

## Undo

Use **Retire** to stop agents from running it. Choose **Restore to review** to review it again later.

## Related guides

- [Run a job that needs several tool calls](run-a-big-job.md)
- [Worklets reference and worked example](../WORKLETS.md)
