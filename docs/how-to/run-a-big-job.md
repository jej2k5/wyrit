# Run a job that needs several tool calls

Use this for a multi-step task, a job that works through a list, or one that needs data from several servers.

## Before you start

Connect your app and check that Wyrit sees the servers you need. Setup offers the `use-wyrit` skill for Claude Code and Codex. Check the installed skill paths with `wyrit status`.

## Steps

1. Give the agent a task with a clear result. For example, ask for a read-only summary of open tickets from `harbor-tickets` and accounts from `cedar-crm`. These server names are fictional.
2. Ask the agent to use `use-wyrit` where installed.
3. Have the agent look for an approved worklet and use `run_worklet` by name if one fits.
4. If no worklet fits, have the agent find tools with `search`.
5. Have it combine the calls in one JavaScript script for `execute` and return a summary. Keep credentials in the host.
6. Run `wyrit console`.
7. Open **Runs**.
8. Expand the row for the job.

## Check it worked

![The Runs page with recent runs, their outcomes and run IDs](images/runs.png)

Compare the result with the requested task. Check each call, since a script can finish with a mix of call outcomes.

## Related guides

- [Read a run and check each call](read-a-run.md)
- [Record and approve a worklet](record-and-approve-a-worklet.md)
