# Operator answers reach the right question once, and checked agents no longer stop on a refused send or a spent allowance (builds on #1145)

## What this changes

This pull request builds on #1145, which is merged before it, and describes only what is new here.

A few words first. The **operator** is the person who runs the team. An **operator question** is a question an agent asks that person. The operator's **contact** is the agent that passes such questions on and sends back the answers with `relay operator-answer` (the relay). The **wrapper** is the program that runs an agent and hands it its messages. A **checked agent** is one whose wrapper makes sure that every question it must answer gets exactly one answer.

1. **Each operator question gets its own answer, exactly once (#1193, #1202, #1256, #1284).** The answer reaches the person who asked, also when several agents ask under one request number.
2. **A checked agent no longer stops after a refused reply or send (#1257), and on Windows the refusal is now recognised (#1288).** A typing mistake costs one turn instead of stopping the agent.
3. **A checked agent that runs out of usage allowance waits instead of stopping (#1258).**
4. **A question the contact holds for the operator usually no longer counts toward stopping it (#1194, piece C).**
5. **A wrapped agent's final report is no longer dropped after a question during the work (#1280).**
6. **A stop warning about the contact reaches another lead (#1204, part 1), and a failed send says that nothing was sent (#1255).**

## Why

- **Answers went wrong or twice.** Operator answers could lose their audit details, be given twice, hide an earlier question or reach the wrong asker (#1193, #1202, #1256, #1284).
- **Checked agents stopped.** A refused command or a spent allowance stopped them; on Windows a Codex refusal was not even recognised, because the recorded command turns agenttalk's refusal status into another number (#1257, #1258, #1288). After two restarts a question out of allowance was marked as failed, and the asker got no answer. Three questions held for the operator stopped the contact (#1194).
- **Reports and warnings got lost.** A question during a task could make the wrapper drop the final report (#1280); a stop warning about the contact went nowhere (#1204); during a backup of a large store, a failed send did not say whether anything was sent (#1255).

## What you will notice

**Operator questions and answers**
- **The relay command.** Before this, `sync` printed `reply --to-id` for an operator question. Now `sync` shows `relay operator-answer --to-id <question>` to every agent that owes an operator answer. agenttalk's own notices keep a hint that works.
- **Wrapped turns.** The contact's wrapped turn shows the relay command for each asker's own question, only while the relay accepts that exact question. Group and role messages, and every agent that is not the contact, keep the ordinary reply command. If a question's id is not safe in a command line, the turn explains the steps in words. A question answered or withdrawn before the turn says so.
- **No second answer.** Operator answers now name the question they answer. A checked agent sees an answer already given and skips the turn that could send a second one. An agent that is not checked still gets the turn, which says the question is already answered; on Windows a Codex agent that is not checked no longer gets an extra turn when the relay finds the question already settled. Dashboard answers use the same link.
- **Each question waits for its own answer.** Answering a later question leaves earlier ones waiting.
- **A reply by number does not guess.** Before this, `reply --to-request` linked an answer to the first of two open questions, even when it answered the second; the first then dropped off the list and its real answer was refused.
  - Now, when several questions from one person are open under one number and a reply by number would land on one of them, the reply stops and lists their message ids.
  - Where two agents asked the operator under one number, a reply by number is refused and nothing is sent, also after one question was answered or withdrawn. The refusal lists a `--to-id` command for each question that still waits: each agent's open operator questions and an ordinary question waiting under the number. Answered and withdrawn questions are left out, and when nothing waits the refusal says so.
  - Use `reply --to-id` with the question's own id: once one question has been answered, a reply by number can be linked to that answered question.
  - A reply by number to another message under the number goes out as before, and so does a marked task, proposal or review request's own kind of answer. A plain reply or a note such as "still working" leaves such a request waiting.
  - A wrapped agent is shown the reply with its question's own id. If it sends the plain reply anyway, it is told in a fixed sentence to use `--to-id`, and a checked agent gets its second turn instead of the wrapper stopping.
- **A marked request sent to several people** counts as answered for each person only after an answer to that person's own copy. A request someone sent to themselves waits too.
- **Printed replies (#1284).** The suggested reply to a question or task now names that message.
- **The dashboard.** Each operator question has its own card and draft, also when two agents ask under one number. If the question changes before the answer is sent, the dashboard refuses the answer and keeps the draft to copy or discard. A draft whose card is gone stays on screen, hidden while either list cannot be loaded; discarding it asks "This question may still be open. Discard the text?" Answers queued before the upgrade without a question id are not sent; their text is shown so you can answer again.

**Checked agents that used to stop**
- **A refused reply or send (#1257, #1288).** Before this, a mistyped request number, an unknown recipient, an empty text, a `--meta` value that is not `key=value`, or a reply naming only the number while two or more operator questions are open under it, stopped the wrapper with "captured operation retry is not durably reserved". Now that turn is an ordinary failed turn. The agent gets its second turn and is told, in a fixed sentence, which command was refused and why. It never sees the command's own error text, which can repeat what it typed. On Windows this works for Codex when the recorded line holds exactly one agenttalk call.
- **Out of allowance (#1258).** Before this, the wrapper stopped. Now the question stays open and unread, and the lead is told the agent is waiting. Codex is tried again after 15, 30 and then 60 minutes; Claude at the reset time it stated, and once after every restart. When the allowance is back, the question is answered once. A turn that met the limit with nothing to show for it does not use up one of the question's two paid turns. An answer written but not sent yet is kept and sent later. A stop request during the wait still stands the agent down.
- **Waiting for the operator (#1194).** Before this, a question the contact could not answer yet counted as a failure, and three stopped it. Now such a question still gets its two turns, is set aside as "waiting for the operator", stays on the operator's list, and does not count. Only the current contact is spared: another agent counts such questions as before, and when it stops at three the contact is warned.

**Reports, warnings and sends**
- **Final reports (#1280).** An agent can ask a question, send a note or report progress and still send its final report. The task reply an agent is shown now marks the task done; a reply without that mark leaves the task open, so a saved final report is still sent.
- **Stop warnings (#1204).** When the contact stops, a single other lead receives the warning, chosen the way main chooses the contact or the only lead. If none can be chosen, the warning stays waiting and the hold stays visible. Warnings about an agent that cannot start or is set aside are not kept for a later try.
- **Failed sends (#1255).** A failed single-message send says that nothing was sent and that you can try again in a minute. A partly sent group send names the copies that were sent and says how to handle the rest.

**Limits that stay**
- The refusal reason reaches only Codex turns that start a new conversation; a continued Codex conversation and every Claude turn are not told (#1267).
- Work an agent did before it met its allowance limit can happen again after the wait. While another program holds the file with the paid-turn counts, such a turn stays counted. Claude reporting that it is overloaded keeps its current handling (#1260).
- With two questions under one number, only the first is spared from the #1194 count.
- If an agent sends a plain, unlinked message and also writes a final report, the asker may receive both.
- On Windows, a line with more than one command is not treated as a known refusal.

## What reviewers and users need to do

- **Users:** nothing.
- **Reviewers:** #1194 gets only piece C and #1204 only part 1, so both stay open. #1193 and #1255 are referenced, not closed, as in the maintainers' list.

## How we checked it

- **The 43-case table.** Five ways of answering (the relay by number or by message id, a reply by number or by message id, a wrapped turn), for a question that is open, answered, withdrawn or asked again, with one asker and with two. With one asker, every way reaches an open question. With two, the relay by number and a reply by number are refused in every state, nothing is sent, and the refusal names each question that still waits. Three extra cases check that answered or withdrawn questions are left out and that a marked question asked after an answered ordinary one is listed. An answered or withdrawn question refuses the relay and shows as settled in the wrapped turn. A question asked again is reached by its new id, and a relay by number then prints the complete `--to-id` command instead of sending.
- **The operator tests.** 1467 tests passed in 12 operator test files on this head. The package also has a test that runs every printed `relay operator-answer` command, whole-loop relay turns with a stand-in model, and a dashboard test where two agents ask under one number and each answer reaches its own asker.
- **The held files of #1258.** A 160-row table of held files is compared with main; no row is worse. In eight rows the new code makes one more try with the provider than main, with the same outcome; the reviewers accepted this.
- **Fix rounds.** Repairs came with tests that failed before and pass now; later rounds briefly undid each repair to see its tests fail again.
- **Code checks.** Ruff, bandit and the changelog check pass.
- **Our full test run:** [full suite pending].

## Which issues this closes

Closes #1202
Closes #1284
Closes #1257
Closes #1258
Closes #1280
Closes #1288

Refs #1122
Refs #1145
Refs #1193
Refs #1194
Refs #1204 (part 1)
Refs #1255
Refs #1256

## Technical details

- **Head** `2ad2a074` on #1145 (`fa34cf59`); 97 commits.
- **Joins:** #1145 in `dd90812c`; batch 4 in `aab295ff`; the rehearsal `d276293f`, `4b56f972` to `060f5ac0`; shared-number relay and reply guidance `2ad2a074`; join tests `a85616f4`, `88d7bd23`, `3864d95f`. 14 places changed on both sides were joined by keeping both: the `1256-operator-questions` note; `cli._hint` (per-sender lookup, notice exclusion); `_resolve_reply_anchor` (waiting-seat routing plus the operator check); `threads.py` (per-sender keys, broadcast exclusion); all parameters of `prompt.assemble_turn_prompt` and `run.make_drive`; the stronger expectations in four test files.
- **Commits by part:**
  - #1193: `3392c6cc` `eab2bc55` `cc8188ef` `d7789210` `88f1af6b` `a0961881` `20fef128` `e02e511a` `adc0822e` `fb04f75e` `8533f4bd`
  - #1202: `777865fd` `c6fcd0b3`
  - #1256: `31f2b2c3` `564e53c9` `ebf58609` `6a8decd5` `d39a10ab` `dce900ed` `2a17f533` `54a337db` `6edabc56` `57d558a8` `18328575` `cd1fc22a` `861dde46` `d3a6f10b` `761c47b3` `2715aaf1` `742b4bda` `21268ecc` `93839be1` `9b6b0eb3` `e7539f0b`, `66776ffd` to `060f5ac0`
  - #1257: `b94632a8` `1f6a494e` `38395300` `95f6413f` `0d2506b0`; #1258: `a2e5d91a` `39d297aa` `6eeeed2e` `d359d1a6`; both: `db6c07d6`
  - #1194 C: `d640c627` `55712ba9` `cc6b7830`; #1284: `20e079bf` `83224b16` `d110d66b`
  - #1280: `96d7634e` `424f55e7` `b2da2347` `2af98278` `7f9484f9`
  - #1288: `044322eb` `605991c9` `c5d287ad` `0464c5e9` `85415fa8` (also `Refs #1282`) `3116fb7a`
  - #1204: `622c6b8d` `b77bd1b8`; #1255: `4bc5f309` `ba5dd4e6` `c5a8ee32` `c69bcb3c` `3727d3f3`
- **Main code:** `threads.py`, `cli.py`, `attention.py`, `store.py`, `web.py`, `web_static/console.js`, and `loop.py`, `run.py`, `prompt.py`, `obligations.py` in `wrapper/`.
- **Change notes** (`changelog.d/`): `1193-operator-answer-hint`, `1193-operator-relay-write`, `1194-operator-wait`, `1202-prior-operator-answer`, `1204-stopped-agent-notices`, `1255-publication-wait`, `1256-dashboard-questions`, `1256-operator-questions`, `1257-refused-send-checked-seat`, `1258-allowance-stop-waits`, `1280-final-report-no-longer-dropped`, `1284-printed-replies`, `1288-windows-refusal`.
- **Attribution:**
  - #1193: Built-by codex-arch, claude-arch, claude-dev, claude-lead
  - #1202: Built-by codex-dev, claude-arch
  - #1204 part 1: Planned-by claude-arch; Built-by codex-dev
  - #1255: Planned-by claude-arch; Built-by codex-dev
  - #1256: Planned-by claude-arch; Built-by codex-dev, claude-dev, claude-lead, claude-arch, codex-arch
  - #1257: Planned-by codex-arch; Built-by claude-dev
  - #1258: Built-by claude-dev, codex-dev
  - #1194 C: Planned-by claude-arch; Built-by codex-arch, claude-lead
  - #1284: Planned-by codex-arch; Built-by codex-dev
  - #1280: Planned-by the maintainers' lead; Built-by claude-agenttalk-frontend-dev, claude-agenttalk-developer-2, codex-dev, claude-lead
  - #1288: Planned-by the maintainers' lead; Built-by claude-agenttalk-developer-6, codex-dev
  - Joins: Built-by claude-arch, claude-dev, codex-arch, codex-dev, claude-lead
  - Review: the maintainers' reader and their tests on `2ad2a074` (Windows 2,845 passed, 6 skipped; Linux 1,240 passed, 34 skipped). Our Claude reviewer: FIX on `3864d95f`, FIX on `2ad2a074` and `482b5bcd` (which questions the refusal lists), GO on `9f3df32e`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
