# Operator answers reach the right question once, stop warnings reach a lead, and a failed send says nothing was sent (#1193, #1202, #1204 part 1, #1255, with batch 2)

## What this changes

An operator question is a question an agent asks the person who runs the team. The operator's contact is the agent that passes such questions on and sends back the answers (the relay). This package makes those answers reach the right question exactly once, and it makes two warnings clearer.

1. **The operator's contact is shown the right command (#1193).** `sync` and the contact's wrapped turns (turns run by the wrapper, the program that runs an agent and hands it its messages) now show the relay command, `relay operator-answer`, with the exact question it answers. Before, they showed an ordinary reply command, which skips the answer's audit details.
2. **An operator answer given before the contact's turn is not answered a second time (#1202).**
3. **A stop warning reaches another lead (#1204, part 1).** When the operator's contact itself stops, the warning used to go nowhere.
4. **A failed send says that nothing was sent (#1255).**
5. **Batch 2 is included:** checked agents no longer stop after a refused send or when their allowance runs out (#1257, #1258), and each operator question keeps its own answer on the command line and the dashboard (#1256, parts 1a and dashboard).
6. [PENDING] Still to be merged into this package before it is opened:
   - the rest of #1256 (a reply by request number never settles the wrong one of two open operator questions);
   - #1194 piece C (a checked agent is not stopped merely because it waits for the operator);
   - batch 2's last rounds;
   - #1284 (a printed reply names its own message);
   - and after it, the maintainers' own change for #1280.

## Why

- **#1193.** The skills teach the operator's contact to answer with `relay operator-answer`, but `sync` printed `reply --to-id`. An answer sent the wrong way loses its audit details.
- **#1202.** For an agent whose answers are checked, a question already answered elsewhere still got a paid turn, and the asker could get a second answer.
- **#1204.** When the operator's contact trips its own safety stop, nobody was told.
- **#1255.** During a backup of a very large store, a send could fail without saying whether anything was sent, so you could not tell whether to try again.

## What you will notice

**Operator questions and their answers (#1193, #1202)**
- **The relay command.** Before this, `sync` printed `reply --to-id` for an operator question. Now operator questions show the relay command in `sync` and, for the operator's contact, in wrapped turns.
  - A wrapped turn shows it only to the operator's contact, and only while the relay accepts that exact question. Group and role messages and every other agent keep the ordinary reply command.
  - The command names the question the turn is about. So when one request has two open questions, the answer goes to the right one and the other stays open.
  - If that question's id is not safe to put in a command line, the turn explains the steps in words and shows no command.
  - A question that was answered or withdrawn before the turn says so in the turn.
- **Retries.** Codex agents whose answers are not checked retry a failed operator relay. When the single `relay operator-answer` command printed in the turn reports that the question was already answered or withdrawn, the turn finishes. Checked agents go on answering through their fixed reply.
- **No second answer.** Before this, an operator answer given before the contact got its turn could be answered again. Now operator answers name the question they answer.
  - For an agent whose answers are checked, this lets the check see an answer that was already given and skip the turn that could send a second one.
  - An agent whose answers are not checked still gets the turn, which now says the question is already answered.
  - The relay still checks that the question is waiting and stamps the answer. Dashboard answers use the same question link, and the asking lead still receives the operator's answer as an incoming message.

**Stop warnings (#1204, part 1)**
- Before this, when the operator's contact stopped, the warning went nowhere. Now a single other lead receives it, picked the same way main picks the contact or the only lead.
- If no available lead can be chosen, a stop warning stays waiting, and the hold stays visible.
- Warnings about an agent that cannot start, or that is set aside to wait, are not kept for a later try.

**A failed send (#1255)**
- Before this, a send that failed while another program used the message store did not say whether anything was sent. Now a failed single-message send says that nothing was sent and that you can try again in a minute.
- A group send that was only partly sent names the recipients whose copies were sent, and says how to handle the rest.

**From batch 2 (#1257, #1258, #1256 parts)**
- The changes are described in batch 2's pull request:
  - a refused reply or send costs a checked agent one turn instead of stopping it;
  - an agent out of allowance waits and then answers once;
  - each operator question waits for its own answer, also on the dashboard.

**[PENDING] Still to come in this package**
- **#1256, the rest.** When several operator questions from one person are open under one request number and a reply by number would land on one of them, the reply stops and lists their message IDs. Use `reply --to-id` with the question's own ID, even after another question has been answered: once only one of them is still open, a reply by number is not stopped and can still be linked to the wrong question. A reply by number to another message under that number, such as an ordinary question or the reply to a reviewer's request for more information, goes out as before. A wrapped agent is shown the reply command with its question's own message ID from the start. If it sends the plain reply anyway, it is told in a fixed sentence to use `--to-id`, and an agent whose answers are checked gets its second turn instead of the wrapper stopping.
- **#1194 piece C.** Before this, an agent whose answers are checked counted an operator question it could not answer as a failure, and three such failures stopped it. Now such a question still gets its normal turns, is set aside, says "waiting for the operator", and does not add to the count that stops the agent. Ordinary failures keep their accounting. When the operator list, the operator's contact or the closed threads changed, or cannot be read, at the moment of counting, the failure counts as before.
- **#1284.** The suggested reply to a question or task now names that message. So it reaches the right person when several people share a request number. With this, a turn for the second of two people's operator questions no longer prints a reply by number whose answer would go to the first person.
- **#1280 (the maintainers' own change).** A question an agent sends in the middle of a task, under the task's request number, made the wrapper drop the agent's final report for that task.

## What reviewers and users need to do

- **Users:** nothing.
- **Reviewers:** please decide two points:
  - **#1193 and #1255.** Their commits say only "Refs". If the maintainers agree that they are complete, change those lines to "Fixes".
  - **The order with batch 2.** This package already contains batch 2's earlier rounds (#1257, #1258, #1256 parts). If batch 2's pull request is merged first, those commits are already on main when this one is merged.

## Which issues this closes

By the commit messages:
- **#1202: closed** (`Fixes #1202`).
- **#1257: closed** (from batch 2, `Fixes #1257`).
- **#1258: closed** (from batch 2, `Fixes #1258`).
- **#1193: a part, by the commit messages** (`Refs #1193` only).
- **#1255: a part, by the commit messages** (`Refs #1255` only).
- **#1204: part 1** (`Refs #1204 (part 1)`).
- **#1256: a part.** Parts 1a and the dashboard are here; the reply-by-number part is [PENDING]. All of its commits say `Refs #1256`.
- [PENDING] **#1194: a part** (piece C, `Refs #1194`).
- [PENDING] **#1284: closed once merged** (`Fixes #1284`).
- [PENDING] **#1280:** the maintainers' own change; its closing line comes with it.

## How we checked it

- The relay turns are tested through the whole wrapper loop, with a stand-in for the model. Before the repair: 13 failed, 8 passed. After it, that test file: 21 passed. Six undo checks each made their tests fail again.
- One test runs every printed `relay operator-answer` command.
- The batch 2 checks are described in its own pull request.
- [PENDING] The full test run on the final head, after the pending pieces are merged.
- [PENDING] Ruff, bandit and the changelog check on the final head.

## Technical details

- Head now: `e87c2653`, on main `bcb17a19`.
- Merges into this package:
  - `1ae99133`: batch 2 into C1b.
  - `352f2f32`: batch 2's round at `2a17f533`.
  - `d6459db4`: side/1255-nothing-was-sent at `c69bcb3c`.
  - `e87c2653`: #1204 part 1 at `b77bd1b8`.
- Commits:
  - #1193: `3392c6cc`, `eab2bc55`, `cc8188ef`, `d7789210`, `88f1af6b`, `a0961881`, `20fef128`, `e02e511a`, `adc0822e`, `fb04f75e`, `8533f4bd`.
  - #1202: `777865fd`; `c6fcd0b3` covers both #1193 and #1202 (checked replies and group questions keep their own paths).
  - #1204: `622c6b8d`, `b77bd1b8`.
  - #1255: `4bc5f309`, `ba5dd4e6`, `c5a8ee32`, `c69bcb3c`.
- [PENDING] pieces:
  - #1256: side/1256-reply-anchor (`57d558a8`, `18328575`, `cd1fc22a`, `861dde46`, `d3a6f10b`) plus its round (`761c47b3`, `2715aaf1`).
  - #1194 piece C: side/1194c-operator-wait (`d640c627`, `55712ba9`) plus a fix round.
  - batch 2's head `6edabc56`.
  - #1284: side/1284-reply-names-message `d110d66b` (`20e079bf` Fixes #1284, `83224b16`, `d110d66b`).
  - the maintainers' #1280.
- Change notes now in the package:
  - `changelog.d/1193-operator-answer-hint.fixed.md`, `1193-operator-relay-write.fixed.md`, `1202-prior-operator-answer.fixed.md`, `1204-stopped-agent-notices.fixed.md`, `1255-publication-wait.fixed.md`;
  - batch 2's `1256-*`, `1257-*` and `1258-*` notes.
- [PENDING] change notes: `1194-operator-wait.fixed.md`, `1284-printed-replies.fixed.md`, and the updated `1256-operator-questions.changed.md`.

[PENDING] The lines for #1284 and #1194 below hold only once those pieces are merged; the line for #1280 is added with the maintainers' change.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Fixes #1202
Fixes #1257
Fixes #1258
Fixes #1284
Refs #1193
Refs #1194
Refs #1204
Refs #1255
Refs #1256
