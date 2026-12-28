# #252 anew: skip a withdrawn request only when nothing is in doubt

Plan only; the architect does not build it. Read from the 0.112.0 candidate (011b6ea9), read only.

## What is in the candidate already

There is no before-turn skip: `superseded_for_responder` and the #252 branches are not merged.

What the candidate does have:
- A late answer to a withdrawn request is refused (#1227).
- After a failed turn, `missing_answer.withdrawn()` drops a withdrawn request (loop.py:2893-2901 and 3669). That rule runs only when `commit_gate is None`, but `agenttalk wrap` always builds a gate (cli.py:17766). As I read it, that branch is reached only in tests. I have not run it to confirm.

## The rule

Before the turn starts, the wrapper drops the head message without a turn only when all five things are true:

1. **First sight:** the head has no attempt record (`store.attempt_record` is empty). It has never been started, retried or interrupted.
2. **No checking set up:** this wrapper has no checking policy (`AGENTTALK_COMMIT_GATE_POLICY` unset, so the admission answer's generation is `"inactive"`, obligations.py:3689-3694). The setting then cannot change during the run.
3. **Nothing waits for a check:** the store has no check ledger file (`state/owed-action/ledger.json` absent). With no ledger, no question of any agent can hold a place.
4. **The withdrawal is in the agent's own queue:** a requester's cancellation of this exact request sits behind the head in the agent's unread queue (`store.messages_for(agent, since_id=cursor)`). It is judged by the existing rule `threads._find_superseding_rescind`, not by a second copy of it. The queue is already read on every poll, so there is no full-history read.
5. **The skip is saved:** the guarded commit `_commit(record)` that ends every finished turn succeeds.

If any of the five fails, is unreadable or raises, the request starts exactly as today. There is no wait, no new health field, no new store format and no ledger write.

**Why no agent goes silent:** a skip moves the cursor by the same guarded step as a finished turn, and only when no ledger exists that could hold a place. Everything else is the released behaviour, which never skips. Each outcome is either "the next message gets its turn" or "this message gets its turn".

## What it gives up on purpose

- **Checking:** any store where checking was ever used (ledger present), and any wrapper with a policy set. These run the withdrawn work as today.
- **Second tries:** a request that was already tried once (a retry or a restart after a crash).
- **Hidden withdrawals:** a cancellation hidden by an unreadable file is not waited for. The request starts.
- **Late withdrawals:** a cancellation that comes after the turn started is unchanged; the late answer is refused.
- **Other run modes:** one-shot runs (`only_request_id`) and scoped waits.

## What a person sees

**Before:** stop an agent, send it a task, withdraw the task, start the agent. The agent does the withdrawn work, the cancellation comes one turn later, and the answer is refused. The work is wasted.

**After:** in that case the agent takes no turn. The wrapper log says one line, "skipped withdrawn request <id>", the cancellation is read as today, and the next message gets its turn. The requester's thread shows closed-superseded, as today. In every case listed above, nothing changes.

## Tests

The tests go in `tests/test_252_skip_when_certain.py`. They drive the real `run_loop` with a stand-in that counts its turns, and a gate built as `wrap` builds it.

1. **Red on base:** a queued task, question and review request, each withdrawn before start, take no turn. The next message is driven in the same run, and the cursor passes both.
2. **Red on base:** one member's copy of a withdrawn group task is skipped too. This rests on an ASSUMPTION that each member's queue holds its own cancellation. If not, that member starts as today.
3. **The maintainers' table from round 4 (11c421d4), kept:** checking on, off, off then on, on then off; withdrawn before, during and after the turn; each with a usage limit and a crash.
   - Every cell must end with either the request run or skipped, and the next question answered. No cell may leave the next message without a turn.
   - Only the "off, no ledger, before" cells change (red on base).
4. **Must stay green.** The turn runs as today with:
   - a policy set;
   - a ledger present;
   - an attempt record present;
   - a cancellation from someone else, or for another request;
   - an unreadable newer file;
   - a failed commit.

   A failed commit must not leave the agent stuck: the turn runs.
5. **Mutation check:** drop condition 2, 3 or 1, and a table or must-stay-green cell turns red.

## Size

- **Program:** about 22-30 lines added. That is a 10-12 line helper `withdrawn_in_queue` in missing_answer.py and a 10-14 line skip block in loop.py, after admission and before any gate write. The builder confirms the exact place.
- **Cap: 35 added / 5 removed in program code.**
- **Also:** a change note, and one manual sentence saying a withdrawn request is skipped only before its first turn and only without checking.
- **Tests:** 150-220 lines.
- **Optional next step, not in this plan:** covering stores that use checking would need a read-only "does the ledger hold anything for this agent" check, about 10 more lines. That is exactly where the last round went wrong.

## Not covered

- withdrawals during or after a turn;
- retries and restarts;
- stores that use checking;
- one-shot mode;
- a cancellation behind an unreadable file;
- a request withdrawn and re-sent under the same ID (the maintainers meant #1104 to refuse such an ID; I did not check that it does).

## Learned from rounds 1-4, not repeated

| Earlier rounds did | This plan |
|---|---|
| Read the whole history at the start of each turn (seconds on a 22,000-message store) | Reads only the agent's unread queue |
| Waited on unreadable files | No wait |
| Wrote to or depended on the check ledger (the silent agent) | Refuses to skip whenever a ledger exists |
| Matched group threads by the first member | Matches only the agent's own queued copy |
| Planned the size at 40-80 and 45-85 lines | Under 35 |
