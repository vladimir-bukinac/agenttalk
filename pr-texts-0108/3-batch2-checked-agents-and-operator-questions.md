# A checked agent no longer stops after a refused send or when its allowance runs out, and each operator question keeps its own answer (#1257, #1258, #1256 part)

## What this changes

Some agents run with answer checking: the wrapper (the program that runs an agent and hands it its messages) makes sure that a question the agent must answer gets exactly one answer. This package fixes two ways such an agent stopped completely, and part of a problem with operator questions.

1. **A refused reply or send no longer stops the agent (#1257).** A small mistake, such as a mistyped request number, now costs one turn instead of stopping the agent.
2. **Running out of usage allowance makes the agent wait, not stop (#1258).** The question stays open, and it is answered once when the allowance is back.
3. **Each operator question keeps its own answer, also on the dashboard (#1256, parts 1a and dashboard).** An operator question is a question an agent asks the person who runs the team. Answering a later question no longer hides an earlier one. A dashboard draft stays with the question it was written for.

## Why

- **#1257.** Before this, one refused command made the agent silent until someone started it again.
- **#1258.** Before this, an agent that ran out of allowance on a question stopped. After two restarts the question was marked as failed without being tried again, and the person who asked got no answer.
- **#1256.** The dashboard could show the operator one question and send the answer to another. Answering a later question could make an earlier one disappear from the list.

## What you will notice

**A refused reply or send (#1257)**
- Before this, a mistyped request number, an unknown recipient, an empty text or a `--meta` value that is not `key=value` made the wrapper of a checked agent stop with "captured operation retry is not durably reserved". Now that turn counts as an ordinary failed turn. It is recorded, and the agent gets its usual second turn, where it is told which command was refused and why, in a fixed sentence for each kind of mistake.
- The agent never sees the command's own error message, because that message can repeat what the agent typed, such as part of its answer.
- If the second turn fails too, the existing limit gives the question up in the open instead of answering it.
- The reason is given only when the agent's program reports the command and its result. A Codex turn that starts a new conversation does. Two cases do not yet: a Codex turn that continued an earlier conversation and failed, and every Claude turn. In those cases the agent is not told the reason, and the turn keeps the existing handling (#1267).
- Only a real reply or send that agenttalk refused for one of those mistakes before saving anything takes this path. The wrapper reads that from the command's real exit status and the start of its own output, so text inside the output cannot imitate it.
- Everything else keeps its existing handling:
  - a turn that failed for another reason, such as an outage at the model provider;
  - a reply or send that failed for a reason agenttalk does not recognise as such a mistake, such as a full disk;
  - an answer that was saved, damaged or possibly already sent.
- Agents without answer checking keep their current behaviour. If the saved record of a refusal is damaged, it is left out and the agent gets its next turn without the reason.

**Out of allowance (#1258)**
- Before this, when such an agent ran out of allowance on a question it had to answer (Codex's own sentence that its usage limit is reached, or Claude's five-hour limit), its wrapper stopped. Now the question stays open and unread, and the wrapper uses the wait that agents without answer checking already have:
  - the lead is told that the agent is waiting;
  - for Codex, the wrapper tries again after 15, 30 and then 60 minutes, and never sooner, also not after a restart;
  - for Claude, it tries again at the reset time Claude stated, and once after every restart. That is the only way out when Claude gave no usable reset time.
- When the allowance is back, the question is answered once.
- **Paid turns.** Each question has two paid turns, meaning turns that count against its limit. A turn that met the limit does not count as one of them when nothing came of it: the answer is not in the message log, no answer was saved for sending, and no send was seen. Such a turn is set back and used again. This needs the file that keeps the paid-turn counts. While another program, such as a virus scanner or a backup, holds that file, the turn stays counted and that wrapper start stops with an error, as before this change. The question can then use both paid turns, and when both are used it fails without an answer, as before.
- An answer the turn had written but not sent yet is kept and sent later.
- One thing can repeat: work the agent did in a turn before it met the limit, such as another message it sent, can happen again after the wait. Messages without answer checking accept the same today.
- A stop request during the wait still stands the agent down without another turn. A question that is answered or withdrawn during the wait ends without another turn.
- If both paid turns were really used, the question gives up in the open as before.
- A reply that was already saved for sending but is damaged, or whose text is gone, keeps its current handling at the limit too: the wrapper stops before anything else is sent, and the question stays open and unread.
- **A held helper file.** Another program can also hold the small helper file in which the wrapper keeps a saved wait. That file only serves the waiting; it never decides whether a question gets its turn. If it cannot be written when a turn starts, the turn starts anyway, as before this change. If it cannot be written after a turn that met the limit, the wrapper keeps that wait in memory and goes on. The cost: while the file is held, a saved wait can be cut short by one early try, and a restart before the file is free can bring one more early try. Nothing is lost, and no paid turn is used unless the file with the paid-turn counts is held as well.
- Claude reporting that it is overloaded keeps its current handling (#1260).
- The README no longer says that a waiting message blocks a valid `release` or `end` queued behind it. The wrapper stands down without another turn and leaves the waiting message unread for its next start.

**Operator questions (#1256, parts 1a and dashboard)**
- Before this, answering a later operator question could hide an earlier one. Now each question waits for its own answer, and accepted operator answers name the question they answer.
- A proposal or review request marked as needing the operator still gets its card and takes its answer, as before.
- When a task, proposal or review request marked this way went to several people, it counts as answered for each person only after an answer to that person's own copy. Until then it waits, as before. A request someone sent to themselves waits too.
- When an older answer cannot be matched safely, use `relay operator-answer --to-id` with the question's message ID.
- **The dashboard.** Each operator question has its own card and draft. If the question changes before an answer is sent, the dashboard refuses the answer and keeps the draft available to copy or discard. A draft whose question card is gone stays on screen so you can copy its text. A missing card does not prove that the question is closed, so discarding the text asks once more: "This question may still be open. Discard the text?"
- Answers queued before the upgrade without a question ID are not sent; their text is shown so you can answer again.

## What reviewers and users need to do

Nothing. The rest of #1256 (a reply by request number that could settle the wrong one of two open questions) comes in the batch 4 pull request.

## Which issues this closes

- **#1257: closed by this package** (`Fixes #1257`).
- **#1258: closed by this package** (`Fixes #1258`).
- **#1256: a part.** The commits say `Refs #1256 (part 1a)` and `Refs #1256 (dashboard part)`. The reply-by-number part follows in batch 4.

## How we checked it

- The repairs came with new tests that failed on the version before and pass now. In the later rounds, each repair was briefly undone to see its tests fail again.
- For the held files of #1258, one test builds the complete table: the helper file held, the count file held, both or neither; before, during or after the turn; on the first or the last paid turn; with or without a saved wait; on Codex and on Claude. It compares each of the 160 rows with the same history on main `1219e6cc`, and no row is worse than main. The test uses real locked files on Windows.
- Our reviewers read the rounds. The last read agreed with the table and with the eight rows below.
- In eight rows, the new code makes one more try with the provider than main, with the same outcome. On main the question is already lost while its wait is set up, so main makes no try there. The reviewers accepted this on the stated measures (paid turns, answers, a stop that gets through), and the extra try is recorded here.

## Technical details

- Head: `6edabc56`, built on main `1219e6cc`.
- Commits:
  - #1257: `b94632a8` (Fixes #1257), `1f6a494e`, `38395300`, `95f6413f`, `0d2506b0`.
  - #1258: `a2e5d91a` (Fixes #1258), `39d297aa`, `6eeeed2e`, `d359d1a6` (the 160-row table: none worse than main `1219e6cc`).
  - Both: `db6c07d6`, the change notes.
  - #1256: `31f2b2c3`, `564e53c9`, `ebf58609`, `6a8decd5` (the maintainers' commits for part 1a and the dashboard), then `d39a10ab`, `dce900ed`, `2a17f533`, `54a337db`.
  - `6edabc56` (#1256 and #1258): a final task answer counts only for the copy it answers, and the #1258 note says when a paid turn stays counted.
- Main code: `wrapper/loop.py` (the saved wait, `unsaved_waits`), `wrapper/run.py` and `wrapper/obligations.py` (the refusal path and `REFUSED_WRITE_REASONS`), `threads.py` (`_operator_question_answered`), `web_static/console.js` (`answerDiscardButton`), plus `attention.py`, `cli.py`, `intents.py`, `lead_loop_cadence.py`, `store.py`, `web.py`, and the README limits.
- Tests: `tests/test_1257_refused_send_checked_seat.py`, `tests/test_1258_allowance_stop_waits.py`, `tests/test_1258_held_file_table.py` with `tests/data_1258_held_file_table_main.json`, `tests/test_1256_operator_questions.py`, `tests/test_1256_dashboard_questions.py`.
- Change notes: `changelog.d/1257-refused-send-checked-seat.fixed.md`, `1258-allowance-stop-waits.fixed.md`, `1256-operator-questions.changed.md`, `1256-dashboard-questions.fixed.md`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Fixes #1257
Fixes #1258
Refs #1256
