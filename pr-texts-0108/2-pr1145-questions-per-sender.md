# Questions from different senders stay separate under one request number (#1122)

## What this changes

Several agents can ask questions under the same request number, for example two members who type the same number by hand. These questions now stay separate: each asker gets their own row, their own reply command and their own answer. One asker cancelling a question no longer cancels anyone else's question.

Every reply command agenttalk shows now names the exact message being answered: `reply --to-id <message id>`, where the message id is the id of the question, task, review request or proposal itself. Before, the command often named only the request number. So an answer now goes to the agent who asked, even if someone else asks under the same number before you send it.

## Why

Before this, agenttalk joined every question under one request number into one row, and checked only the first asker for a cancellation.
- One asker's cancel also cancelled the other asker's question.
- An answer by request number went to whoever asked last, which could be the wrong agent.
- The operator's answer (`relay operator-answer`) could go to the wrong agent.
- A saved answer, run again, could answer a newer question it was never meant for (#1174).

It is rare: request numbers are normally fresh for every question. But when it happens, an answer or a cancellation reaches the wrong agent without any warning.

## What you will notice

- **One row per asker.** Before this, two askers under one request number shared one row. Now each asker has their own row and reply command: in `sync`, in `threads`, in a wrapped agent's turn, on the dashboard and in the operator's attention list.
- **Every reply command names one exact message.** Before this, many commands that `sync` and a wrapped agent's turn show named only the request number, so whoever wrote last under it got the answer. Now every one of them is `reply --to-id <message id>`: in `sync` as text, as JSON and on the operator's line, and in the command a wrapped agent gets, for questions and for work. This also holds when only one agent asked. Someone who asks under the same number later can no longer take the answer.
- **A typed answer goes only to the agent who sent that work, or it is refused.** A task response, a review result or a proposal answer given by request number looks only for that kind of work.
  - If such work was sent to you, the answer goes to its sender.
  - If that work was withdrawn, the answer is refused.
  - If no such work was sent to you, the answer is refused before anything is sent, with a message that names the answer that would fit, for example: "no proposal under that request_id was sent to you ... This task needs --kind task-response."
  - The dashboard refuses in the same words.
- **A plain answer by number never guesses.** If exactly one agent waits for an answer under that number, it gets the answer. If several wait, the answer is refused, with one ready `--to-id` command for each of them. If nobody waits, the answer goes where it went before this change. "Waits" counts both the whole history and the conversation between the two of you. While someone waits, an agent you gave open work and who wrote last counts as waiting too.
- **Cancelling is per asker.** Before this, only the first asker could cancel with `agenttalk rescind`, and the cancel also reached agents that only someone else had asked. Now each asker can cancel only their own question, and the cancel reaches only the agents that asker asked.
- **The safety check stops when anything you received under the number was withdrawn.** `agenttalk check --to-request` is the check before a step that cannot be undone.
  - It now compares every request you received under that number with every withdrawal by the same sender. If one of them was withdrawn, it stops (exit 3), whatever else was sent under the number.
  - Before, a withdrawn request could still read as current, for example when its sender had first asked somebody else under the same number, or when a review request shared its number with another agent's group question (#1217).
  - The check names each asker whose question is still open, and shows no reply command: have the open question asked again under a fresh request number first.
  - A withdrawal of a request you never received does not stop you: that number stays unknown to you (exit 4). Your own withdrawal of a request you sent does not stop a request you received that is still valid.
  - One result changes on purpose: a number that used to be called unknown can now be called current.
- **The operator's answer reaches the right agent.** If more than one agent ever asked the operator a question under one number, an answer that names only the number is refused, and the refusal names each open question. The new option `relay operator-answer --to-id <message id>` picks the question to answer.
- **Waiting is not ended by someone else.** If you wait for the answer to your own question, another asker cancelling theirs no longer ends your wait. If several people asked you under one number, your wait ends only when every one of those questions is closed. When your own question under the number ends, a wait for a request you received goes on while that request is open.
- **Review follow-ups stay with the right person (#1216).** When questions share a number with a review or a task, the follow-up command for the review or task points at that request again. A typed review with several askers keeps its hand-over to the person who asked for it.
- **Fewer wrong listings and reminders.**
  - A question answered twice is no longer listed as open.
  - When two agents each ask the whole team under one number and one of them also asks someone directly, each agent now sees two rows instead of four, so a lead loop is reminded once instead of on every round.
  - A question asked again counts as new: its age and its reminder start over.
- **Closing covers only what is there.** Before this, closing a request, also by hand, also closed questions that arrived later under the same number. Now a question asked after the close stays open, also when it is asked directly, and the dashboard keeps the same boundary. If the agent who asked again after the close then withdraws the question, it no longer shows as waiting. The stall check, the alarm for answers owed too long, `doctor`, the lead's cadence report and a wrapped agent's own view all follow the same rule. Records closed by older versions work as before.
- **The dashboard.** An answer chosen on the dashboard reaches the asker of the row you picked, and a proposal's answer goes to its own sender. The archive no longer drops a question whose last message is the same as the one before it (#1146). The check that reports a stalled team uses the waiting agent's own row.

**One known limit.** In two rare cases where a reviewer first asked for details and then gave the verdict, the work board cannot tell which of two results from the same reviewer came later. It then shows the review as `unknown` with the reason `ambiguous response order`. The answer and the verdict still reach the right agent. The change note gives the details.

**One point left for the issue list.** A dashboard proposal answer to withdrawn work is sent to its own sender instead of being refused.

## What reviewers and users need to do

Nothing. No setting changes, and stored messages are not rewritten. Commands copied from the old hints (`--to-request`) still work for a plain answer, and follow the rule above: with one agent waiting, that agent gets it; with several, the answer is refused with one command for each; with nobody waiting, it goes where it went before. A typed answer by number follows the typed-answer rule above.

## Which issues this closes

By the commit messages:
- **#1146: closed** (`Closes: #1146`).
- **#1216: closed** (`Fixes #1216`).
- **#1217: closed** (`Fixes #1217`).
- **#1122: a part, by the commit messages.** The commits say only `Refs: #1122`, although this pull request is built for it and the earlier version of this text said "Fixes #1122". If the maintainers agree it is complete, change the line below to `Fixes #1122`.
- **#1174: a part, by the commit messages.** The documentation commits say only `Refs: #1174`; the same applies.

## How we checked it

- The issue's own steps are a test, and so is the same run without the cancellation. Further tests cover each case above, including:
  - separate rows and answers, and cancels by each asker;
  - the safety check in both orders of cancel and answer, and with every kind of request before and after an acknowledgement;
  - operator answers by message id, closing before a later question, old closed records, and a single asker (unchanged behaviour);
  - a table of histories whose expected receiver is worked out from the rule alone, and histories measured on master.
- In the rounds after the maintainers' review, each new test failed on the version before its fix and passes now. In the later rounds, undoing each fix alone made its own test fail again.
- For the histories the reviewers found, master was measured on the same steps, and the tests compare with master's receiver. Master is the yardstick: in every such case this pull request gives the same receiver as master, or refuses where master would have to guess.
- Our Codex reviewer read every round and approved the last one after running its own steps on this head and on master in throwaway projects. Our Claude reviewer read the earlier rounds, and our Codex architect checked the four points from the review bot and the #1174 documentation.
- **After the rehearsal:**
  - Master `bcb17a19` was merged in.
  - On that merge, two cases of one older test failed, because a newer master change (#1199) refuses to move a read position to an empty message number. The test fix moves the read position only when there is an earlier message, which is what the empty value used to mean. The fix touches the test only. Before the test fix: 2 failed, 470 passed. After it: the #1122 and #1199 test files, 527 passed.
  - [PENDING] The full test run on the final head, after the rehearsal, with any machine-setup failures listed separately.
  - [PENDING] Ruff, bandit and the changelog check on the final head.

## Technical details

- Head before the rehearsal: `571141da`. Merge of master `bcb17a19`: `e47e1232`. Test fix: `7b2ef6ac` (`tests/test_1122_question_senders.py`, Refs #1122). [PENDING] the final head after the rehearsal.
- The meaning of `--to-id` is the one decided for batch 2: it names the message being answered, never the answer.
- The maintainers' three rules, in order:
  1. Every printed reply command names one exact message: `threads.pair_anchor`, the work-first branch of `threads.reply_anchor`, `threads.question_turn_answer`, `cli.cmd_sync._reply`, the anchor order in `wrapper/prompt.py`.
  2. A typed answer goes only to the sender of that kind of work, or it is refused: `cli._resolve_reply_anchor` refusal text with exit 2; the dashboard intent refuses with code `reply_anchor_not_found`. `7dd9409c` removes the one-sender fallback to another work kind.
  3. A plain answer by number goes to the one agent that waits, or it is refused: `0754a098`.
- Rounds 16 to 20 on `7dd9409c` (product +99/-29 in `cli.py`, `intents.py`, `threads.py`, `web.py`, `web_static/console.js`):
  - `74049ae0`: the command for a row a seat opened names that row's peer.
  - `0754a098`: rule 3 in `cmd_reply` and the intent resolver.
  - `1586257a`: the dashboard keeps the `closed_through` boundary; open work given out counts as waiting.
  - `6c231092`: a direct re-ask after a hand close reopens, through the shared `closed_rids`; `reply_anchor(latest_asker=False)` in the by-number paths.
  - `571141da`: a close outranks a later withdrawal only while it still applies.
- Earlier rounds:
  - `7955ea44`: #1216.
  - `92ee831c`: the withdrawal rule, #1217, the answered-twice listing.
  - `86fd82ca`: the responder test; the change note shortened, with details moved to the agent manual.
  - `f401249b`: `test_1104` expects "superseded" for a later copy of a withdrawn request.
  - `6a1ca8bb`: the stays-unknown control.
  - `7d12239e`, `e8a60d60`: the maintainers' five points.
  - `61c95b15`, `5a413e3f`, `66f2f0e3`, `7dd9409c`: rules 1 and 2, cases A and B, the dashboard `question_id`/`to_id`, and `coordination_stall` using the waiting agent's own row.
- Review-bot findings 4992630561, 4992630564, 4992630569 and 4992630574 (raised on `cb0447e2`) are fixed at `b2df0b89` and still in place after every merge.
- Earlier master merges:
  - `3b459f8d` (master `fd41397f`): conflicts in `docs/AGENT-MANUAL.md` and in `cmd_check`, both resolved by keeping what each side added.
  - `7dfc226d` (master `3a168253`): no conflict.
- Main code: `threads.py` (rows by request id and sender; `closed_through` boundary; per-member latest opener), `cli.py` (reply hints, `check`, `relay operator-answer --to-id`, `rescind`), `web.py` (dashboard rows and archive pagination), `wrapper/` (turn reply commands), plus `checkpoint.py`, `coordination_stall.py`, `deadman.py`, `doctor.py`, `intents.py`, `lead_loop_cadence.py`, `store.py`. Docs: the manuals, `DESIGN.md` (D-30), `FEATURES.md`, `ISSUES.md`, the lead guides and the shipped lead and listen skills.
- Tests: `tests/test_1122_question_senders.py`, `tests/test_1145_plain_answer.py`, `tests/test_1145_withdrawal_check.py`, `tests/test_1216_handover.py` and expectation changes in `test_1031`, `test_1104`, `test_reply_current_obligation`, and the `--to-id` expectations in `test_1122`, `test_1216`, `test_coordination`, `test_printed_commands`, `test_wrapper_loop`.
- Change note: `changelog.d/1122-question-per-sender.fixed.md`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Fixes #1146
Fixes #1216
Fixes #1217
Refs #1122
Refs #1174
