"""#1015: a wrapped seat's final done draft for a task is never published, and the operator gets a stray-draft notice.

The seat answers its task with ``status=accepted`` through the CLI in the task's own turn, keeps working, and writes
its done report into the draft named after the TASK message during a later turn (one driven by the lead's follow-up).
At the end of that later turn the wrapper publishes only the draft declared for the message the turn was driven by
(``loop._deliver_reply_draft``), so the task's draft is never published; the stray-draft scan run right after
(``loop._report_stray_reply_drafts``, excluding only the current turn's id) then reports it to the operator-facing
agent with ``needs_operator=true``. Fixture store and an injected drive, as tests/test_reply_draft_delivery.py does."""

from __future__ import annotations

from agenttalk import reply_transport
from agenttalk.store import Store
from agenttalk.wrapper import loop

DONE = "DONE: all of X is finished and checked."


def _task_done_in_a_later_turn(tmp_path):
    """Two wrapper turns: the task (answered ``accepted`` via the CLI), then the lead's follow-up, during which the
    seat writes its done report into the task's draft. Returns (store, task message)."""
    s = Store(tmp_path)
    s.init(["lead", "builder"])
    s.set_role("lead", "lead")
    task = s.send(sender="lead", recipient="builder", kind="task", body="do X", meta={"request_id": "tk-1015"})

    def drive(record):
        if record["kind"] == "task":
            s.send(
                sender="builder",
                recipient="lead",
                kind="task-response",
                body="accepted, working on it",
                meta={"in_reply_to": record["id"], "request_id": "tk-1015", "status": "accepted"},
            )
            s.send(
                sender="lead",
                recipient="builder",
                kind="message",
                body="how is it going?",
                meta={"request_id": "tk-1015"},
            )
        else:
            reply_transport.reply_draft_path(s, "builder", task.id).write_text(DONE, encoding="utf-8")
        return True

    turns = loop.run_loop(s, "builder", drive, clock=lambda: 0.0, sleep=lambda d: None, max_turns=2)
    assert turns == 2
    return s, task


def _from_builder(s):
    return [m for m in s.messages_for("lead") if m.sender == "builder"]


def test_the_done_draft_for_the_task_is_published_as_the_task_response(tmp_path) -> None:
    """Fails on master: only the ``accepted`` reply is published; the done report stays in the task's draft file."""
    s, task = _task_done_in_a_later_turn(tmp_path)
    responses = [
        (m.body, (m.meta or {}).get("status"))
        for m in _from_builder(s)
        if m.kind == "task-response" and (m.meta or {}).get("request_id") == "tk-1015"
    ]
    assert (DONE, "done") in responses, responses


def test_the_operator_gets_no_stray_draft_notice_for_the_task_draft(tmp_path) -> None:
    """Fails on master: the stray-draft scan reports the task's draft to the operator-facing agent."""
    s, task = _task_done_in_a_later_turn(tmp_path)
    notices = [m.body for m in _from_builder(s) if (m.meta or {}).get("stray_reply_draft") == "true"]
    assert notices == [], notices
