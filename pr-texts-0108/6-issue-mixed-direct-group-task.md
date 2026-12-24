# One answer can finish a request for its sender when one number carries both direct work and a group task

## What happens

An agent can send one person direct work and then a task to a whole group, under the same request number. When one group member answers, agenttalk can report the whole request as finished for the sender, although the other members have not answered yet.

## Why it matters

The sender believes the work is done and may act on it, while one member's answer is still missing. Nothing on the screen shows that someone still owes an answer.

## How to repeat it

In a throwaway store with three agents, alice, bob and carol:

1. Carol sends Bob a direct task under request number `rq-mixed`.
2. Carol sends a task to Bob and Alice as a group, under the same number `rq-mixed`, so each gets their own copy.
3. Bob answers with a task response (status done), linked to his group copy.
4. Alice has not answered.

What carol sees on main (ca4806f8):
- her list of requests shows one row for `rq-mixed`, and it is closed;
- the group task does not appear at all;
- the result lookup reports a result for `rq-mixed`.

The same happens when Bob's answer is linked to the direct task instead of his group copy.

With our #1234 work (not yet in main), the group task does appear as its own row and stays open until Alice answers. But the direct row still closes after Bob's single answer, and the result lookup still reports the request as finished.

## Expected

The request counts as finished for carol only when every person who owes an answer has given one:
- Bob, for the direct task;
- Bob and Alice, for the group task.

An answer linked to one of the two counts only for that one.

## Cause, as far as we can tell

The result lookup keeps one result per request number and sender, so one answer from Bob stands for both pieces of work. Fixing this means the lookup has to tell the two pieces of work apart under one number. That is a design change, larger than the #1234 fix.

## Technical details

- Seen on main ca4806f8c866f2b4db52b5c1909d45c48f24e2ae, and on our #1234 heads 63a65af3 and 3eb55b70.
- Functions: `threads.derive_threads` (the rows) and `threads.terminal_responses` (the result lookup).
- The #1234 branch keeps a strict expected-failure test for it: `tests/test_1234_reused_request.py::test_one_answer_does_not_close_a_group_task_after_direct_work`.
- Probe used: build the history above with `Store.send`, then read `derive_threads(..., agent="carol")` and `terminal_responses(..., "carol")` after Bob's answer and again after Alice's.
