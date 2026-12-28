# #252, round 2: the turn starts as today; its instructions say the request was withdrawn

This is the maintainers' shape. I plan it; a Codex developer builds it. Source read: candidate 0.112.0 (011b6ea9). The wrapper skips, moves and writes nothing.

**Telling the agent.**
- A new `withdrawn_by(store, seat, record)` sits beside `operator_question_state` (wrapper/prompt.py:316). It returns the requester's name only when all of these hold:
  - the record is the seat's own task, question, review request or proposal;
  - it has a request id and is not a broadcast;
  - a cancellation from that requester for that request waits among the seat's own unread messages: `store.messages_for(seat, since_id=record["id"])` (store.py:7363 opens only files after the head), judged by the existing `threads._find_superseding_rescind`.
- On anything else, or on any error, it returns None and the turn is exactly as today.
- `assemble_turn_prompt` (prompt.py:381) gets `withdrawn_by=`, passed at run.py:3686 beside `operator_question=`. When set, the instructions begin with:

  > == THIS REQUEST WAS WITHDRAWN == It was withdrawn by <name> before your turn. Do not start the work. Run `agenttalk check --for <seat> --to-request <id>`. If it prints superseded, end the turn without an answer. If it prints anything else, do the work as below.

  The ordinary instructions follow unchanged, so a request still wanted is answered as today.

**Point 1: no missing-answer notice.**
- **Where the notice is decided:** `missing_answer.notify` (missing_answer.py:77-105), after a clean committed turn (loop.py:2862). It sends nothing when `still_owed()` is False. `still_owed` asks `threads.derive_threads`, where a withdrawn thread is closed-superseded, not owed-inbound (missing_answer.py:70-72). So no notice, and no new record.
- **The trap I found:** `check` exits 3 for a withdrawn request. The wrapper counts that as a refused bus command (`check_safety_result`, run.py:1277-1280), which is never settled (run.py:1512-1528). The Codex turn would fail, be retried up to the limit, and end in a give-up notice: a false alarm.
- **The plan's fix:** one narrow exception where tool results are read (run.py:3406-3423). The check is not a failure only when all of these hold:
  - this turn carried the part;
  - the command is one single `check` naming this request id;
  - it exited 3;
  - its first output line is exactly `superseded  <id>` (cli.py:3456; the lines after it carry the canceller's reason, so they are not matched).

  This follows the existing settled-relay exception (`_RELAY_SETTLED`, run.py:1455). Any other check result keeps today's handling. Claude seats are not affected, because the wrapper does not see their commands (#1267).

**Point 2:** only the seat's unread messages after the head are read, never the whole history. `missing_answer.withdrawn`, which reads the whole history, is not used.

**Tests**, in a new file `tests/test_252_withdrawn_part.py`, with the real `make_drive` and a stand-in that runs the real CLI.
- **Red on base:**
  - the turn instructions carry the part, with the name and the exact check command;
  - the stand-in runs check, sees superseded and ends the turn. The turn is clean, the cursor moves on, there is no second try, no missing-answer note to the requester and no give-up notice.
- **Green, no part:**
  - no cancellation;
  - a cancellation from someone else, or for another request;
  - a broadcast;
  - the head not addressed to the seat;
  - `messages_for` raising.
- **Green, still wanted:** when check prints current, the stand-in does the work and its answer lands. A check that exits 3 for another request, or prints unreadable, still fails the turn as today.
- **Mutation check:** drop the exception, and the clean-turn test turns red. Drop the part, and the instruction test turns red.

**Size:**
- program about 18-24 lines: helper 10-12, prompt part 5-6, passing 1-2, exception 4-5;
- **cap 25 added / 5 removed**;
- tests 120-180 lines, plus a change note.

If the exception does not fit, stop and say so. Without it, every confirmed withdrawal on a Codex seat ends in retries and a false alarm.
