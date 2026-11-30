---
name: make-a-worklet
description: Turn recorded Wyrit runs into a worklet proposal for operator review.
---
Use the draft from `stop_recording` or from Make a worklet on the Runs page. If you have the recording ID and need its draft, call `get_recording` with that ID. Read the recorded outcomes before reusing calls. If a write has an unknown outcome or the recording is incomplete, ask the operator to verify what happened before you consider repeating a write.

Choose inputs from the candidates. Keep values that change between uses and inline the rest. Write one script and an input schema. Leave failed attempts out. Never put a credential in source or an input default.

Test with `execute` on the recorded values and one other set. Bind inputs in a temporary wrapper for each test. For writes, use a test target where the operator has authorized the effects. Avoid replaying writes against the original target.

Then call `propose_worklet` with the recording ID, script, input schema and a description of what the worklet does and what it needs. Use `proposer_note` to explain any steps you left out or changed. Ask the operator to review the proposal in the console.
