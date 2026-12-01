# Read a run and check each call

Use this when you want to verify what happened or decide whether to retry a call.

## Before you start

Open the console for the config that ran the job. Have the run ID or an approximate time and server name. You can also use `wyrit demo` to look at fictional runs.

## Steps

1. Open **Runs**.
2. Filter by run ID, or narrow the list by period, server, or tool.
3. Select **Apply filters**.
4. Expand the matching run.
5. Read each call's outcome. **Succeeded** means the call returned successfully. **Failed** means Wyrit recorded a failure. **Blocked** means a policy denied the call. **Outcome unknown** means Wyrit could not establish the result after dispatch.
6. Open **Run record** for more detail. Source, arguments, and results depend on capture settings and retention.
7. For **Outcome unknown**, check the downstream system before retrying. For example, look up the Harbor ticket to see whether it was closed. If you still cannot tell whether a write took effect, hold the retry until you can verify it.

![An expanded failed run: its source, each call and its outcome](images/run-details.png)

## Check it worked

Match the source or call list to the job you requested. Use the call outcomes and any downstream evidence to decide what still needs doing.

## Related guides

- [Run a job that needs several tool calls](run-a-big-job.md)
- [Allow writes on a tool or server](allow-writes.md)
- [Execution semantics](../EXECUTION_SEMANTICS.md)
