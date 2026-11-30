# Phase 35: Recordings that never lose work

The phase 34 review passed recording but left two medium findings marked fix, and phase 33 left one marked fix. Fix all three, plus one low finding that undercuts the review screen. Change nothing else.

1. **A busy store must not break a recording** (`src/wyrit/recordings.py`). Today a single lock timeout on the capture store can leave a recording impossible to stop, or quietly missing a run. Make every write a recording depends on (start, admit a run, save a step, stop) retry a busy store with a short bounded backoff before giving up. If it still can't write, the run itself must still finish normally, and the recording must say so: mark it incomplete, name the run that is missing, and show that in the stop result, the draft and the review. `stop_recording` must always close the recording and return what it has, even when the last write failed.
2. **A recording that closes itself says so, and can be read back.** Today an agent on a long task gets a cut-off recording and an error that doesn't say the recording closed on its own after 60 minutes or at session end. Then:
   - `stop_recording` on a recording that already closed itself returns that recording and its draft, saying when and why it closed (idle limit or session ended).
   - The next `execute` or `run_worklet` after it closes gets one plain notice in its result that recording stopped and why.
   - Add `get_recording(recording)`, so an agent can read back any recording it made that hasn't expired, with its steps and draft. The `make-a-worklet` skill and its MCP prompt tell the agent to use it when it has the recording's id but not the draft.
3. **Ledger records use the new name** (`src/wyrit/ledger.py`). New records are written with a `worklet` field, not `recipe`. Old records with `recipe` still read as `worklet`, and nothing rewrites old files. The bench reads both.
4. **The review's dropped steps come from the record, not from the agent.** Today, which recorded steps a proposed script dropped is worked out from text the agent controls. Work it out by comparing the script's capability calls with the recorded steps' calls, using only data Wyrit stored. Show the agent's own explanation separately, labelled as the proposer's note.

Every message is plain words.

Tests (offline, fake clock and a fake busy store):
- A store that is busy twice and then free loses nothing.
- A store that stays busy lets the run finish, and the recording comes out marked incomplete, naming the missing run.
- `stop_recording` after a failed write still closes the recording and returns it.
- A recording closed by the idle limit or by session end returns from `stop_recording` with the reason. The next run gets the notice once.
- `get_recording` returns a closed recording and refuses an expired one.
- New ledger lines carry `worklet`, and old `recipe` lines still read.
- The dropped steps match a hand-built case where the agent's note claims something different.

Produce the phase handoff.

**Test secrets (operator note, 2026-11-23):** buildctl refuses any changed file containing a credential-shaped literal (`ghp_…`, `sk-…`, JWT-shaped strings, or `token = "<long literal>"`-style assignments), even a fake one, and fails the phase. Build fake secrets at runtime instead, for example `FAKE_TOKEN = "ghp_" + "x" * 36`, and assert on that variable; never write the assembled value into a source, fixture or snapshot file.
