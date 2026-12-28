# Challenge brief: withdrawn requests that a wrapped agent still works on

## Outcome
- FACT: a requester can withdraw a request (`agenttalk rescind`). When a wrapped agent's queue already holds it, the agent still works on it at its next turn. The withdrawal is seen one turn later, and the late answer is refused.
- FACT: wanted: no turn spent on a request clearly withdrawn before the turn started, and no agent ever left without its next turn. An agent that gets nothing is worse than one doing withdrawn work.

## Trigger
- FACT: field report on 0.94.0. One team's lead hit it twice in one day; both times the work was kept.
- FACT: reproduced again on 0.108.0 on 23 December.
- FACT: four repair rounds were stopped on 24 December. Each closed one gap and showed the next. The last could leave an agent with no turn when a checking setting changed around the withdrawal and the turn ended in a usage limit or crash.
- ASSUMPTION: the everyday case is a request queued while the agent is stopped or busy, then withdrawn before its turn.

## Size
- ESTIMATE: 22-35 program lines, 150-220 test lines.
- FACT: earlier rounds planned 40-85 program lines per part.
- ESTIMATE: one to two working days with two reviews.
- FACT: frequency is not measured beyond the two known cases.

## Constraints
- FACT: being wrong costs unevenly. Wasted work is tolerated today; a silent agent is not.
- FACT: a late answer is already refused. The cost today is agent time plus any side effect on the way (a commit, a push).
- FACT: an optional checking setting keeps per-request state in a shared ledger. The failed round touched it.
- FACT: reading a whole store's history at turn start took about 4 seconds at 22,000 messages.
- ASSUMPTION: agents run `agenttalk check --to-request` before irreversible steps.
- FACT: nothing else waits for this.

## Pointers
- Issue #252 and comments, latest 2026-12-24T14:00: in-252new/issue.md and comments.md.
- Round 4 plan: codex-arch/plan-252-r4.md.
- Unmerged work: `11c421d4`, fork branches `fix/252-rebuilt` and `fix/252-rescinded-before-turn`.
- Source 0.112.0 (011b6ea9):
  - `wrapper/loop.py` (admission near 2000; turn start near 2722; after-failure rule near 2893);
  - `wrapper/missing_answer.py`;
  - `threads.py` (`_find_superseding_rescind`);
  - `wrapper/obligations.py` (`admit_or_finalize`).
