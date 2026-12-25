"""A repeated unchecked turn is told about an answer that already landed."""

import json
from datetime import datetime, timezone

import pytest

from agenttalk.wrapper import loop, prompt, run, session
from test_1257_refused_send_checked_seat import _gate, _store


@pytest.mark.parametrize("cli", ["codex", "claude"])
@pytest.mark.parametrize("kind", ["question", "task"])
@pytest.mark.parametrize("case", ["answered", "absent", "other_agent", "other_message", "archived", "control",
                                  "unreadable"])
def test_repeated_turn_reports_its_already_sent_answer(tmp_path, monkeypatch, cli, kind, case):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind=kind, body="work", meta={"request_id": "r"})
    prompts, answer, lookups = [], [], []
    original_lookup = prompt.repeated_answer_state

    def lookup(*args):
        lookups.append(True)
        if case == "unreadable":
            with monkeypatch.context() as broken:
                broken.setattr(store, "valid_messages", lambda: (_ for _ in ()).throw(OSError("unreadable")))
                return original_lookup(*args)
        return original_lookup(*args)

    monkeypatch.setattr(prompt, "repeated_answer_state", lookup)

    def spawn(_argv, stdin):
        prompts.append(stdin)
        if len(prompts) == 1:
            assert lookups  # this message was already in the inbox at startup
            if case != "absent":
                anchor = inbound.id
                if case == "other_message":
                    anchor = store.send(sender="alpha", recipient="lead", kind="note", body="elsewhere").id
                answer.append(store.send(sender="lead" if case == "other_agent" else "beta",
                                         recipient="alpha", body="answer",
                                         kind=("progress" if case == "control" else
                                               "task-response" if kind == "task" else "message"),
                                         meta={"request_id": "r", "in_reply_to": anchor,
                                               **({"status": "done"} if kind == "task" else {})}))
                if case == "archived":
                    store.compacted_dir.mkdir(parents=True, exist_ok=True)
                    (store.messages_dir / f"{answer[0].id}.json").replace(store.compacted_dir / f"{answer[0].id}.json")
        failed = len(prompts) == 1
        if cli == "codex":
            events = [{"type": "turn.started"}, {"type": "turn.failed", "error": {"message": "failure"}}
                      if failed else {"type": "turn.completed"}]
        else:
            events = [{"type": "stream_event", "event": {"type": "message_start"}}]
            if not failed:
                events.append({"type": "stream_event", "event": {"type": "message_stop"}})
            events.append({"type": "result", "is_error": failed, "result": "failure" if failed else "done"})
        return [json.dumps(event) for event in events]

    state = session.SessionState(cli=cli, claude_session_id="s" if cli == "claude" else "")
    drive = run.make_drive(store, "beta", cli, state, [cli], spawn=spawn, clock=lambda: 0.0,
                           render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=4)
    assert len(prompts) >= 2
    assert "You already answered this message" not in prompts[0]
    assert bool(lookups)
    assert ("You already answered this message" in prompts[1]) == (case == "answered")
    if case == "answered":
        assert answer[0].id in prompts[1] and answer[0].ts in prompts[1]
        assert prompts[1].index("You already answered this message") < prompts[1].index("== HOW TO REPLY")


@pytest.mark.parametrize("cli", ["codex", "claude"])
def test_repeated_accepted_task_still_owes_result(tmp_path, cli):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind="task", body="work", meta={"request_id": "r"})
    prompts = []

    def spawn(_argv, stdin):
        prompts.append(stdin)
        if len(prompts) == 1:
            store.send(sender="beta", recipient="alpha", kind="task-response", body="accepted",
                       meta={"request_id": "r", "in_reply_to": inbound.id, "status": "accepted"})
        failed = len(prompts) == 1
        events = ([{"type": "turn.started"}, {"type": "turn.failed", "error": {"message": "failure"}}
                   if failed else {"type": "turn.completed"}] if cli == "codex" else
                  [{"type": "stream_event", "event": {"type": "message_start"}},
                   *([] if failed else [{"type": "stream_event", "event": {"type": "message_stop"}}]),
                   {"type": "result", "is_error": failed, "result": "failure" if failed else "done"}])
        return [json.dumps(event) for event in events]

    state = session.SessionState(cli=cli, claude_session_id="s" if cli == "claude" else "")
    drive = run.make_drive(store, "beta", cli, state, [cli], spawn=spawn, clock=lambda: 0.0,
                           render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=4)
    assert len(prompts) >= 2 and "the result is still owed" in prompts[1]
    assert "Do not send that answer again" not in prompts[1]


def test_unreadable_history_is_advisory(tmp_path, monkeypatch):
    store = _store(tmp_path)
    monkeypatch.setattr(store, "valid_messages", lambda: (_ for _ in ()).throw(OSError("unreadable")))
    assert prompt.repeated_answer_state(store, "beta", {"id": "anything"}) is None


def test_final_task_result_takes_precedence_over_acceptance(tmp_path):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind="task", body="work", meta={"request_id": "r"})
    for status in ("accepted", "done"):
        answer = store.send(sender="beta", recipient="alpha", kind="task-response", body=status,
                            meta={"request_id": "r", "in_reply_to": inbound.id, "status": status})
    assert prompt.repeated_answer_state(store, "beta", {"id": inbound.id, "kind": "task"}) == (
        answer.ts, answer.id, False)


def test_checked_agent_does_not_get_repeat_decoration(tmp_path):
    store = _store(tmp_path)
    store.send(sender="alpha", recipient="beta", kind="question", body="work", meta={"request_id": "r"})
    gate = _gate(store)
    seen = []

    def drive(record):
        seen.append(record)
        return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_AMBIGUOUS)

    loop.run_loop(store, "beta", drive, commit_gate=gate, clock=lambda: 0.0, sleep=lambda _: None, max_polls=1)
    assert seen and "repeated_turn" not in seen[0]


@pytest.mark.parametrize("cli", ["codex", "claude"])
@pytest.mark.parametrize("scoped", [False, True], ids=["continuous", "one-shot"])
def test_accepted_task_is_remembered_after_wrapper_restart(tmp_path, cli, scoped):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind="task", body="work", meta={"request_id": "r"})
    prompts = []

    def spawn(_argv, stdin):
        prompts.append(stdin)
        if len(prompts) == 1:
            store.send(sender="beta", recipient="alpha", kind="task-response", body="accepted",
                       meta={"request_id": "r", "in_reply_to": inbound.id, "status": "accepted"})
        failed = len(prompts) == 1
        events = ([{"type": "turn.started"}, {"type": "turn.failed", "error": {"message": "failure"}}
                   if failed else {"type": "turn.completed"}] if cli == "codex" else
                  [{"type": "stream_event", "event": {"type": "message_start"}},
                   *([] if failed else [{"type": "stream_event", "event": {"type": "message_stop"}}]),
                   {"type": "result", "is_error": failed, "result": "failure" if failed else "done"}])
        return [json.dumps(event) for event in events]

    def serve():
        state = session.SessionState(cli=cli, claude_session_id="s" if cli == "claude" else "")
        drive = run.make_drive(store, "beta", cli, state, [cli], spawn=spawn, clock=lambda: 0.0,
                               render=False, heartbeat=lambda: None)
        loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=1,
                      **({"only_request_id": "r"} if scoped else {}))

    serve()
    serve()
    assert len(prompts) == 2 and "the result is still owed" in prompts[1]


@pytest.mark.parametrize("answered", [False, True])
def test_message_waiting_at_start_checks_previous_answer(tmp_path, answered):
    store = _store(tmp_path)
    inbound = store.send(sender="alpha", recipient="beta", kind="question", body="work", meta={"request_id": "r"})
    if answered:
        store.send(sender="beta", recipient="alpha", body="answer", meta={"in_reply_to": inbound.id})
    prompts = []
    def spawn(_argv, stdin):
        prompts.append(stdin)
        return [json.dumps({"type": "turn.started"}), json.dumps({"type": "turn.completed"})]
    drive = run.make_drive(store, "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=spawn, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=2, max_turns=1)
    assert len(prompts) == 1
    assert ("You already answered this message" in prompts[0]) == answered


def test_message_arriving_after_start_adds_no_answer_history_read(tmp_path, monkeypatch):
    store = _store(tmp_path)
    store.send(sender="alpha", recipient="beta", body="older")
    lookups, prompts = [], []
    lookup = prompt.repeated_answer_state
    def observed(*args):
        lookups.append(args[2]["id"])
        return lookup(*args)
    monkeypatch.setattr(prompt, "repeated_answer_state", observed)
    def spawn(_argv, stdin):
        prompts.append(stdin)
        if len(prompts) == 1:
            store.send(sender="alpha", recipient="beta", body="arrived later")
        return [json.dumps({"type": "turn.started"}), json.dumps({"type": "turn.completed"})]
    drive = run.make_drive(store, "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=spawn, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=4, max_turns=2)
    assert len(prompts) == 2 and len(lookups) == 1


def test_message_arriving_during_startup_adds_no_answer_history_read(tmp_path, monkeypatch):
    store = _store(tmp_path)
    started = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    store.send(sender="alpha", recipient="beta", body="arrived during setup")
    monkeypatch.setattr(prompt, "repeated_answer_state", lambda *_args: pytest.fail("unexpected history read"))
    def spawn(_argv, _stdin):
        return [json.dumps({"type": "turn.started"}), json.dumps({"type": "turn.completed"})]
    drive = run.make_drive(store, "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=spawn, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    assert loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None,
                         max_polls=2, max_turns=1, started=started) == 1


def test_scoped_failure_then_continuous_warns_on_second_global_message(tmp_path):
    store = _store(tmp_path)
    store.send(sender="alpha", recipient="beta", body="older unrelated")
    target = store.send(sender="alpha", recipient="beta", kind="question", body="scoped target",
                        meta={"request_id": "rq-1"})
    def scoped(record):
        store.send(sender="beta", recipient="alpha", body="answer already sent", meta={"in_reply_to": record["id"]})
        return False
    loop.run_loop(store, "beta", scoped, only_request_id="rq-1", max_polls=1,
                  clock=lambda: 0.0, sleep=lambda _: None)
    prompts = []
    def spawn(_argv, stdin):
        prompts.append(stdin)
        return [json.dumps({"type": "turn.started"}), json.dumps({"type": "turn.completed"})]
    drive = run.make_drive(store, "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=spawn, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, max_turns=2, max_polls=8, clock=lambda: 0.0, sleep=lambda _: None)
    assert len(prompts) == 2 and target.id in prompts[1]
    assert "You already answered this message" in prompts[1]
