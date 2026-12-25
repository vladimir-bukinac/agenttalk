"""#1328 part B follow-up: a message that opens something of its own (a question asked back, a task, a review
request, a proposal) is not an answer, so a repeated turn is not told it already answered."""

import json

import pytest

from agenttalk.store import OPENER_KINDS, Store
from agenttalk.wrapper import loop, prompt, run, session
from test_1257_refused_send_checked_seat import _store


def _turn(cli, failed):
    if cli == "codex":
        return [json.dumps({"type": "turn.started"}),
                json.dumps({"type": "turn.failed", "error": {"message": "failure"}} if failed
                           else {"type": "turn.completed"})]
    events = [{"type": "stream_event", "event": {"type": "message_start"}}]
    if not failed:
        events.append({"type": "stream_event", "event": {"type": "message_stop"}})
    events.append({"type": "result", "is_error": failed, "result": "failure" if failed else "done"})
    return [json.dumps(event) for event in events]


def test_operator_question_asked_back_still_says_relay_without_answered_note(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_operator_facing("lead")
    question = store.send(sender="worker", recipient="lead", kind="question", body="need a decision",
                          meta={"request_id": "q-op", "needs_operator": "true"})
    store.send(sender="lead", recipient="worker", kind="question", body="which one?",
               meta={"request_id": "q-op", "in_reply_to": question.id})
    prompts = []

    def spawn(_argv, stdin):
        prompts.append(stdin)
        return _turn("codex", failed=False)

    drive = run.make_drive(store, "lead", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=spawn, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    loop.run_loop(store, "lead", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=2, max_turns=1)
    assert len(prompts) == 1
    assert "Relay the operator's answer" in prompts[0]
    assert "You already answered this message" not in prompts[0]


@pytest.mark.parametrize("cli", ["codex", "claude"])
@pytest.mark.parametrize("back", sorted(OPENER_KINDS))
def test_retry_after_asking_back_gets_no_answered_note(tmp_path, cli, back):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind="question", body="work", meta={"request_id": "r"})
    prompts = []

    def spawn(_argv, stdin):
        prompts.append(stdin)
        if len(prompts) == 1:
            store.send(sender="beta", recipient="alpha", kind=back, body="asked back",
                       meta={"request_id": "r-back", "in_reply_to": inbound.id})
        return _turn(cli, failed=len(prompts) == 1)

    state = session.SessionState(cli=cli, claude_session_id="s" if cli == "claude" else "")
    drive = run.make_drive(store, "beta", cli, state, [cli], spawn=spawn, clock=lambda: 0.0,
                           render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=4)
    assert len(prompts) >= 2
    assert "You already answered this message" not in prompts[1]
    assert "the result is still owed" not in prompts[1]


def test_answer_after_asking_back_is_the_one_reported(tmp_path):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind="question", body="work", meta={"request_id": "r"})
    store.send(sender="beta", recipient="alpha", kind="question", body="asked back",
               meta={"request_id": "r-back", "in_reply_to": inbound.id})
    answer = store.send(sender="beta", recipient="alpha", body="answer", meta={"in_reply_to": inbound.id})
    assert prompt.repeated_answer_state(store, "beta", {"id": inbound.id, "kind": "question"}) == (
        answer.ts, answer.id, False)
