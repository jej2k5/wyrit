---
name: use-wyrit
description: Use when a job needs more than a few tool calls, loops over a list, or combines tools from more than one server.
---

Use Wyrit when a job needs more than about three tool calls, works over a list such as all open issues, or combines tools from two or more servers. Use it for any change so Wyrit checks the write policy and records the run.

Go direct for a single quick lookup.

Look for an approved worklet first. If one fits, run it by name with `run_worklet`. Otherwise use `search` to find the tools, then write one `execute` script for the whole job.

If the job is likely to recur, suggest recording it with the `record-a-worklet` skill.

Never put a credential in a script.
