"""Cancellation seen before a wrapped turn is consumed without driving it."""

from pathlib import Path

import pytest

from agenttalk.store import Store
from agenttalk.wrapper import loop


def _store(tmp_path):
    store = Store(tmp_path)
    store.init(["alpha", "beta"])
    return store


def _task(store, rid="rq-1", sender="alpha", recipient="beta"):
    return store.send(sender=sender, recipient=recipient, kind="task", body="work", meta={"request_id": rid})


def _rescind(store, rid="rq-1", sender="alpha", recipient="beta"):
    return store.send(sender=sender, recipient=recipient, kind="rescind", body="called off", meta={"request_id": rid})


def _run(store, **kwargs):
    driven, disposed = [], []
    turns = loop.run_loop(
        store,
        "beta",
        lambda rec: driven.append(rec) or True,
        sleep=lambda _: None,
        max_polls=kwargs.pop("max_polls", 5),
        on_message_disposed=lambda rec, disposition, facts: disposed.append((rec, disposition, facts)),
        **kwargs,
    )
    return turns, driven, disposed


def test_252_the_rescind_notice_is_not_a_turn(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    notice = _rescind(store)
    store.advance_cursor("beta", task.id)
    _, driven, _ = _run(store)
    assert not driven
    assert store.cursor("beta") == notice.id


def test_252_no_reply_lands_on_a_rescinded_thread(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    _rescind(store)
    _, driven, disposed = _run(store)
    assert all(rec["id"] != task.id for rec in driven)
    assert any(rec["id"] == task.id and outcome == "outcome_unknown" for rec, outcome, _ in disposed)
    replies = [m for m in store.valid_messages() if m.sender == "beta" and m.meta.get("request_id") == "rq-1"]
    assert not replies


def test_252_an_acknowledged_rescinded_task_is_never_handed_over(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    store.close_thread("beta", "rq-1")
    _rescind(store)
    _, driven, _ = _run(store)
    assert all(rec["id"] != task.id for rec in driven)


def test_252_a_reply_to_the_seats_own_rescinded_request_is_still_delivered(tmp_path):
    store = _store(tmp_path)
    _task(store, sender="beta", recipient="alpha")
    _rescind(store, sender="beta", recipient="alpha")
    reply = store.send(sender="alpha", recipient="beta", kind="message", body="answer", meta={"request_id": "rq-1"})
    _, driven, _ = _run(store)
    assert [rec["id"] for rec in driven] == [reply.id]


def test_252_missing_thread_goes_to_normal_admission(tmp_path):
    store = _store(tmp_path)
    msg = store.send(sender="alpha", recipient="beta", kind="message", body="ordinary", meta={"request_id": "missing"})
    _, driven, _ = _run(store)
    assert [rec["id"] for rec in driven] == [msg.id]


def test_252_an_unreadable_log_holds_and_never_skips(tmp_path, monkeypatch, capsys):
    store = _store(tmp_path)
    task = _task(store)
    notice = _rescind(store)
    bad = store.messages_dir / f"{notice.id}.json"
    read_text = Path.read_text

    def fail_read(path, *args, **kwargs):
        if path == bad:
            raise PermissionError("injected read failure")
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_read)
    _, driven, disposed = _run(store, max_polls=2)
    output = capsys.readouterr().err
    assert not driven and not disposed and store.cursor("beta") < task.id
    assert "unreadable" in output and "skipped_superseded" not in output


def test_252_release_behind_unreadable_unrelated_file_stands_down(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.init(["alpha", "beta", "gamma"])
    store.set_operator_facing("alpha")
    task = _task(store)
    note = store.send(sender="alpha", recipient="gamma", kind="note", body="unrelated")
    release = store.send(
        sender="alpha",
        recipient="beta",
        kind="release",
        body="stop",
        meta={"release_authority": "human", "operator_decision": "true", "authority_reason": "test"},
    )
    bad = store.messages_dir / f"{note.id}.json"
    read_text = Path.read_text

    def fail_read(path, *args, **kwargs):
        if path == bad:
            raise PermissionError("injected read failure")
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_read)
    polls = []
    turns, driven, disposed = _run(store, max_polls=4, on_idle_poll=lambda: polls.append(1))
    honoured = store.stand_down_honoured("beta", release.id)
    assert turns == 0 and not driven and not disposed
    assert store.cursor("beta") < task.id
    assert honoured and len(polls) == 1


def test_252_release_when_final_currentness_read_becomes_unreadable(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.init(["alpha", "beta", "gamma"])
    store.set_operator_facing("alpha")
    task = _task(store)
    note = store.send(sender="alpha", recipient="gamma", kind="note", body="unrelated")
    bad = store.messages_dir / f"{note.id}.json"
    read_text = Path.read_text
    reconcile = store.reconcile_crash_in_progress
    later = []

    def fail_read(path, *args, **kwargs):
        if later and path == bad:
            raise PermissionError("injected read failure")
        return read_text(path, *args, **kwargs)

    def release_during_admission(*args, **kwargs):
        result = reconcile(*args, **kwargs)
        release = store.send(
            sender="alpha",
            recipient="beta",
            kind="release",
            body="stop",
            meta={"release_authority": "human", "operator_decision": "true", "authority_reason": "test"},
        )
        later.append(release.id)
        return result

    monkeypatch.setattr(Path, "read_text", fail_read)
    monkeypatch.setattr(store, "reconcile_crash_in_progress", release_during_admission)
    turns, driven, disposed = _run(store, max_polls=1)
    honoured = store.stand_down_honoured("beta", later[0])
    assert turns == 0 and not driven and not disposed
    assert store.cursor("beta") < task.id and honoured


def test_252_unreadable_warning_is_once_per_head(tmp_path, monkeypatch, capsys):
    store = _store(tmp_path)
    first = _task(store)
    second = _task(store, rid="rq-2")
    notice = _rescind(store)
    bad = store.messages_dir / f"{notice.id}.json"
    read_text = Path.read_text

    def fail_read(path, *args, **kwargs):
        if path == bad:
            raise PermissionError("injected read failure")
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_read)
    polls = []

    def on_poll():
        polls.append(1)
        if len(polls) == 3:
            store.advance_cursor("beta", first.id)

    _, driven, disposed = _run(store, max_polls=5, on_idle_poll=on_poll)
    output = capsys.readouterr().err
    assert not driven and not disposed and store.cursor("beta") < second.id
    assert output.count("[request_currentness_unreadable]") == 2
    assert "skipped_superseded" not in output


@pytest.mark.parametrize("timing", ["before", "after"])
def test_252_a_rescind_at_the_start_boundary(tmp_path, monkeypatch, timing):
    store = _store(tmp_path)
    task = _task(store)
    real = store.record_attempt_start
    reconcile = store.reconcile_crash_in_progress

    def start(agent, record, **kwargs):
        if timing == "before":
            pytest.fail("the task should have been stopped before the start write")
        result = real(agent, record, **kwargs)
        _rescind(store)
        return result

    monkeypatch.setattr(store, "record_attempt_start", start)
    if timing == "before":

        def rescind_during_admission(*args, **kwargs):
            _rescind(store)
            return reconcile(*args, **kwargs)

        monkeypatch.setattr(store, "reconcile_crash_in_progress", rescind_during_admission)
    _, driven, _ = _run(store, max_polls=1)
    assert bool(driven) == (timing == "after")
    assert all(rec["id"] == task.id for rec in driven)


@pytest.mark.parametrize("state", ["held", "config", "usage", "escalation", "deadletter"])
def test_252_cancelled_head_is_skipped_before_early_exits(tmp_path, state):
    store = _store(tmp_path)
    task = _task(store)
    _rescind(store)
    next_task = _task(store, rid="rq-2")
    attempts = store.dead_letter_attempts("beta")
    rec = {"id": task.id, "poison_eligible_failures": 100, "in_progress": False}
    if state == "held":
        store.write_gateway_held("beta", task.id)
    elif state == "config":
        rec["last_failure_class"] = loop.CLASS_CONFIG_BLOCKED
    elif state == "usage":
        rec["park_state"] = "parked"
    elif state == "escalation":
        rec["poison_eligible_failures"] = 1
    attempts["messages"][task.id] = rec
    store._write_attempts("beta", attempts)
    _, driven, _ = _run(store)
    assert [r["id"] for r in driven] == [next_task.id]
    assert store.attempt_record("beta", task.id) is None
    assert store.read_gateway_held("beta") is None


@pytest.mark.parametrize("notice_first", [True, False])
def test_252_new_request_runs_in_either_queue_order(tmp_path, notice_first):
    store = _store(tmp_path)
    old = _task(store)
    if notice_first:
        _rescind(store)
    new = _task(store, rid="rq-2")
    if not notice_first:
        _rescind(store)
    _, driven, _ = _run(store)
    assert [r["id"] for r in driven] == [new.id]
    assert old.id != new.id


def test_252_journal_records_skipped_request_as_outcome_unknown(tmp_path):
    from agenttalk import turn_events as te

    store = _store(tmp_path / "team")
    task = _task(store)
    _rescind(store)
    sink = te.TurnEventSink(tmp_path / "journal", "beta", start_seconds=5, close_seconds=5)
    started = sink.start()
    assert started
    try:

        def record(rec, disposition, facts):
            sink.emit("message_disposed", message_id=rec["id"], disposition=disposition, message_at=rec["ts"], **facts)

        loop.run_loop(store, "beta", lambda rec: True, sleep=lambda _: None, max_polls=4, on_message_disposed=record)
    finally:
        sink.close()
    events = [item[2] for item in te.iter_records(tmp_path / "journal" / "beta", None)]
    outcomes = [
        event["disposition"]
        for event in events
        if event["kind"] == "message_disposed" and event["message_id"] == task.id
    ]
    assert outcomes == ["outcome_unknown"]


def test_252_unrescinded_and_broadcast_messages_are_driven(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    broadcast = store.send(
        sender="alpha", recipient="beta", kind="question", body="broadcast", meta={"broadcast_id": "bc-1"}
    )
    _, driven, _ = _run(store)
    assert [r["id"] for r in driven] == [task.id, broadcast.id]


def test_252_a_rescinded_broadcast_with_request_id_is_still_driven(tmp_path, monkeypatch):
    from agenttalk.wrapper import recv_api

    store = Store(tmp_path)
    store.init(["alpha", "beta", "gamma"])
    rid = "bc-1"
    broadcast = store.send(
        sender="alpha",
        recipient="beta",
        kind="question",
        body="broadcast",
        meta={"request_id": rid, "broadcast_id": rid, "audience": "all"},
    )
    _rescind(store, rid=rid)
    note = store.send(sender="alpha", recipient="gamma", kind="note", body="unrelated")
    thread = recv_api.thread_row_for(store, "beta", rid)
    assert thread is not None and thread.is_broadcast and thread.state == "closed-superseded"
    bad = store.messages_dir / f"{note.id}.json"
    read_text = Path.read_text

    def fail_read(path, *args, **kwargs):
        if path == bad:
            raise PermissionError("injected read failure")
        return read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", fail_read)
    _, driven, _ = _run(store, max_polls=1)
    assert [record["id"] for record in driven] == [broadcast.id]


@pytest.mark.parametrize("kind", ["task", "review-request", "question"])
@pytest.mark.parametrize("seat", ["beta", "gamma"])
def test_252_rescinded_group_dispatch_respects_each_members_thread(tmp_path, kind, seat, capsys):
    from agenttalk import cli
    from agenttalk.wrapper import recv_api

    store = Store(tmp_path)
    store.init(["lead", "beta", "gamma"])
    store.set_role("lead", "lead")
    for member in ("beta", "gamma"):
        store.write_health(member, {"state": "running", "agenttalk_version": "0.88.0"})
    rid = "group-request"
    assert cli.main(["--root", str(tmp_path), "broadcast", "--from", "lead", "--all", "--force",
                     "--kind", kind, "--meta", f"request_id={rid}", "-m", "work"]) == 0
    assert cli.main(["--root", str(tmp_path), "rescind", "--from", "lead", "--to-request", rid,
                     "-m", "called off"]) == 0
    capsys.readouterr()
    copies = [m for m in store.messages_for(seat) if m.kind == kind and m.meta.get("request_id") == rid]
    assert len(copies) == 1
    row = recv_api.thread_row_for(store, seat, rid)
    if kind == "task" or (kind == "review-request" and seat == "beta"):
        assert row is not None and row.state == "closed-superseded" and not row.is_broadcast
    elif kind == "review-request":
        assert row is None or row.opener_recipient != seat
    driven = []
    loop.run_loop(store, seat, lambda rec: driven.append(rec) or True, sleep=lambda _: None, max_polls=5)
    ids = [rec["id"] for rec in driven]
    if kind == "task" or (kind == "review-request" and seat == "beta"):
        assert ids == []
    else:
        assert copies[0].id in ids


def test_252_non_request_broadcast_keeps_its_existing_delivery(tmp_path):
    store = _store(tmp_path)
    _task(store)
    _rescind(store)
    note = store.send(sender="alpha", recipient="beta", kind="note", body="broadcast note",
                      meta={"request_id": "rq-1", "broadcast_id": "bc-1"})
    _, driven, _ = _run(store)
    assert [record["id"] for record in driven] == [note.id]


def test_252_valid_release_still_stands_down(tmp_path):
    store = _store(tmp_path)
    store.set_operator_facing("alpha")
    release = store.send(
        sender="alpha",
        recipient="beta",
        kind="release",
        body="stop",
        meta={"release_authority": "human", "operator_decision": "true", "authority_reason": "test"},
    )
    later = _task(store)
    _, driven, _ = _run(store)
    assert not driven
    assert store.cursor("beta") == release.id and release.id < later.id


def test_252_repeated_rescinds_still_allow_a_new_request(tmp_path):
    store = _store(tmp_path)
    _task(store)
    _rescind(store)
    _rescind(store)
    new = _task(store, rid="rq-2")
    _, driven, _ = _run(store, max_polls=6)
    assert [r["id"] for r in driven] == [new.id]
