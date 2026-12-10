"""The elapsed-time pilot reads real threads from a private store."""

from datetime import datetime, timedelta
import json

import pytest


def _send(store, kind="task", sender="alpha", recipient="beta", **meta):
    return store.send(
        sender=sender,
        recipient=recipient,
        kind=kind,
        body="test",
        subject="fix login",
        meta={"request_id": "r1", **meta},
    )


def _report(store, now):
    from agenttalk import next_move

    valid, problems = store.validated_messages_with_problems()
    return next_move.collect(store, valid_messages=valid, problems=problems, now=now)


def _time(message, seconds=7200):
    return datetime.fromisoformat(message.ts.replace("Z", "+00:00")) + timedelta(seconds=seconds)


def _timestamp(store, message, timestamp):
    path = store.messages_dir / f"{message.id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["ts"] = timestamp
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("extra", ["none", "progress", "progress-no-id", "chatter", "accepted"])
def test_owed_task_clock_starts_at_the_hand_off(store, extra):
    handoff = _send(store)
    if extra == "progress":
        _send(store, "progress", sender="beta", recipient="alpha")
    elif extra == "progress-no-id":
        store.send(sender="beta", recipient="alpha", kind="progress", body="working")
    elif extra == "chatter":
        store.send(sender="alpha", recipient="beta", kind="message", body="hello")
    elif extra == "accepted":
        _send(store, "task-response", sender="beta", recipient="alpha", status="accepted")
    report = _report(store, _time(handoff))
    (row,) = [row for row in report.rows if row.seat == "beta"]
    assert row.clock_msg_id == handoff.id
    assert row.age_seconds == 7200
    assert row.title == 'elapsed time requiring a check (limit 30m): beta\'s move on "fix login"'


def test_heartbeat_does_not_move_the_clock(store):
    handoff = _send(store)
    now = _time(handoff)
    before = _report(store, now)
    store.write_heartbeat("beta")
    after = _report(store, now)
    assert before.rows and before.rows == after.rows


def test_fresh_empty_cursor_retains_the_real_handoff_age(store):
    assert (store.state_dir / "beta.cursor").read_bytes() == b""
    handoff = _send(store)
    (row,) = [row for row in _report(store, _time(handoff)).rows if row.seat == "beta"]
    assert row.clock_msg_id == handoff.id and row.age_seconds == 7200 and not row.age_unknown


def test_the_limit_setting(store):
    handoff = _send(store)
    report = _report(store, _time(handoff))
    assert report.limit_seconds == 1800
    assert any(row.clock_msg_id == handoff.id for row in report.rows)


@pytest.mark.parametrize("limit", [None, 3600])
def test_valid_limit_keeps_only_over_limit_rows(store, limit):
    handoff = _send(store)
    sibling = store.send(
        sender="beta", recipient="alpha", kind="task", body="sibling", subject="sibling", meta={"request_id": "r2"}
    )
    config = store.load_config()
    config["overdue"] = {"next_move_seconds": limit}
    store.config_path.write_text(json.dumps(config), encoding="utf-8")
    _timestamp(store, handoff, _time(sibling, 4500).isoformat())
    report = _report(store, _time(sibling))
    assert report.limit_seconds == (1800 if limit is None else 3600)
    assert any(row.request_id == "r2" and row.age_seconds == 7200 for row in report.rows)
    assert any(row.request_id == "r1" for row in report.rows) is (limit is None)


@pytest.mark.parametrize("closed", ["rescinded", "read", "retired"])
def test_finished_or_retired_work_is_not_listed(store, closed):
    _send(store)
    store.add_agent("gamma")
    sibling = store.send(
        sender="alpha", recipient="gamma", kind="task", body="sibling", subject="sibling", meta={"request_id": "r2"}
    )
    if closed == "rescinded":
        _send(store, "rescind")
    elif closed == "read":
        reply = _send(store, "task-response", sender="beta", recipient="alpha", status="done")
        store.set_cursor("alpha", reply.id)
    else:
        store.retire_agent("beta", reason="test")
    report = _report(store, _time(sibling))
    assert not any(row.request_id == "r1" for row in report.rows)
    assert any(row.request_id == "r2" and row.age_seconds == 7200 for row in report.rows)


def test_a_re_ask_restarts_the_owed_clock(store):
    handoff = _send(store)
    again = _send(store)
    _timestamp(store, handoff, (_time(again, -7200)).isoformat())
    (row,) = [r for r in _report(store, _time(again, 3600)).rows if r.seat == "beta"]
    assert row.clock_msg_id == again.id
    assert row.age_seconds == 3600


@pytest.mark.parametrize("age", [1740, 1800])
def test_nothing_is_shown_at_or_under_the_limit_or_for_finished_work(store, age):
    handoff = _send(store)
    sibling = store.send(
        sender="beta", recipient="alpha", kind="task", body="sibling", subject="sibling", meta={"request_id": "r2"}
    )
    _timestamp(store, handoff, _time(sibling, 7200 - age).isoformat())
    report = _report(store, _time(sibling))
    assert not any(row.request_id == "r1" for row in report.rows)
    (row,) = [row for row in report.rows if row.request_id == "r2"]
    assert row.age_seconds == 7200 and row.clock_msg_id == sibling.id
    assert row.title == 'elapsed time requiring a check (limit 30m): alpha\'s move on "sibling"'


@pytest.mark.parametrize("timestamp", ["not-a-time", "2999-01-01T00:00:00Z"])
def test_untrusted_time_gives_elapsed_time_unknown(store, timestamp):
    handoff = _send(store)
    sibling = store.send(
        sender="beta", recipient="alpha", kind="task", body="sibling", subject="sibling", meta={"request_id": "r2"}
    )
    _timestamp(store, handoff, timestamp)
    report = _report(store, _time(sibling))
    (row,) = [row for row in report.rows if row.request_id == "r1"]
    assert row.age_unknown and row.age_seconds is None
    assert row.title == 'elapsed time unknown: beta\'s move on "fix login"'
    (sibling_row,) = [row for row in report.rows if row.request_id == "r2"]
    assert sibling_row.age_seconds == 7200
    assert sibling_row.title == 'elapsed time requiring a check (limit 30m): alpha\'s move on "sibling"'


@pytest.mark.parametrize("case", ["timed", "unknown", "outside", "history", "setting"])
def test_no_title_says_stalled(store, case):
    from agenttalk import attention

    handoff = _send(store)
    if case == "unknown":
        _timestamp(store, handoff, "not-a-time")
    elif case == "outside":
        path = store.messages_dir / f"{handoff.id}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["meta"].update({"broadcast_id": "r1", "audience": "all"})
        path.write_text(json.dumps(raw), encoding="utf-8")
    elif case == "history":
        (store.messages_dir / f"{handoff.id}.json").unlink()
    elif case == "setting":
        config = store.load_config()
        config["overdue"] = {"next_move_seconds": 0}
        store.config_path.write_text(json.dumps(config), encoding="utf-8")
    items = attention.next_move_items(_report(store, _time(handoff)))
    assert items
    assert all("stalled" not in item["title"].lower() for item in items)


def test_unread_reply_clock_is_the_oldest_unread_event(store):
    _send(store)
    accepted = _send(store, "task-response", sender="beta", recipient="alpha", status="accepted")
    done = _send(store, "task-response", sender="beta", recipient="alpha", status="done")
    _timestamp(store, done, _time(accepted, 4800).isoformat())
    (row,) = [row for row in _report(store, _time(accepted)).rows if row.seat == "alpha"]
    assert row.clock_msg_id == accepted.id
    assert row.age_seconds == 7200


def test_needs_info_and_answer_start_the_appropriate_seats_clocks(store):
    opener = store.send(
        sender="alpha",
        recipient="beta",
        kind="review-request",
        body="review",
        subject="review",
        meta={"request_id": "review"},
    )
    store.set_cursor("beta", opener.id)
    request = store.send(
        sender="beta",
        recipient="alpha",
        kind="review-result",
        body="details?",
        meta={"request_id": "review", "status": "needs-info"},
    )
    before = _report(store, _time(request))
    (alpha,) = [row for row in before.rows if row.seat == "alpha" and row.request_id == "review"]
    assert alpha.clock_msg_id == request.id and alpha.age_seconds == 7200
    store.set_cursor("alpha", request.id)
    answer = store.send(sender="alpha", recipient="beta", kind="message", body="details", meta={"request_id": "review"})
    after = _report(store, _time(answer))
    (beta,) = [row for row in after.rows if row.seat == "beta" and row.request_id == "review"]
    assert beta.clock_msg_id == answer.id and beta.age_seconds == 7200


def test_identity_is_stable_over_time_and_new_on_hand_off(store):
    from agenttalk import attention

    handoff = _send(store)
    (first,) = attention.next_move_items(_report(store, _time(handoff)))
    (later,) = attention.next_move_items(_report(store, _time(handoff, 7800)))
    assert (first["item_id"], first["source_hash"]) == (later["item_id"], later["source_hash"])
    assert later["age_seconds"] == first["age_seconds"] + 600
    again = _send(store)
    (changed,) = attention.next_move_items(_report(store, _time(again)))
    assert changed["item_id"] != first["item_id"]
    assert "7200" not in first["item_id"]


@pytest.mark.parametrize("failure", ["unreadable", "absent-opener", "absent-answer"])
def test_history_and_state_problems_are_error_items_never_silence(store, failure):
    from agenttalk import attention

    handoff = _send(store)
    answer = _send(store, "task-response", sender="beta", recipient="alpha", status="done")
    if failure == "unreadable":
        (store.messages_dir / f"{handoff.id}.json").write_text("{", encoding="utf-8")
    else:
        missing = handoff if failure == "absent-opener" else answer
        (store.messages_dir / f"{missing.id}.json").unlink()
    report = _report(store, _time(handoff))
    items = attention.next_move_items(report)
    assert any(item["title"] == "elapsed-time checks incomplete: history unreadable" for item in items)
    assert any(problem.code == "history_unreadable" for problem in report.problems)


@pytest.mark.parametrize("state_file", ["beta.cursor", "beta.threadstate.json"])
def test_damaged_seat_state_gives_unknown_and_an_error(store, state_file):
    from agenttalk import attention

    handoff = _send(store)
    (store.state_dir / state_file).write_text("torn", encoding="utf-8")
    report = _report(store, _time(handoff))
    (row,) = [row for row in report.rows if row.seat == "beta"]
    assert row.age_unknown and row.age_seconds is None
    assert any(
        item["title"] == "elapsed-time checks incomplete: history unreadable"
        for item in attention.next_move_items(report)
    )
    assert any(problem.code == "seat_state_damaged" and problem.seat == "beta" for problem in report.problems)


def test_uncovered_work_is_counted_on_one_outside_coverage_line(store):
    from agenttalk import attention

    sibling = _send(store)
    store.add_agent("gamma")
    store.set_role("alpha", "lead")
    store.send(
        sender="alpha",
        recipient="beta",
        kind="question",
        body="broadcast",
        meta={"request_id": "b1", "broadcast_id": "b1", "audience": "all"},
    )
    store.send(
        sender="alpha",
        recipient="beta",
        kind="task",
        body="broadcast task",
        meta={"request_id": "b2", "broadcast_id": "b2", "audience": "all"},
    )
    store.send(sender="alpha", recipient="beta", kind="review-request", body="review", meta={"request_id": "review"})
    store.send(
        sender="alpha",
        recipient="beta",
        kind="question",
        body="relay request",
        meta={"request_id": "relay", "relay_to": "gamma"},
    )
    store.send(sender="beta", recipient="alpha", kind="message", body="result", meta={"request_id": "relay"})
    report = _report(store, _time(sibling))
    assert any(row.request_id == "r1" and row.age_seconds == 7200 for row in report.rows)
    items = attention.next_move_items(report)
    assert any(
        item["title"] == "outside coverage: 4 open moves not timed by this pilot (2 broadcast, 1 relay, 1 other)"
        for item in items
    )
    store.send(
        sender="gamma",
        recipient="alpha",
        kind="question",
        body="operator decision",
        meta={"request_id": "e1", "needs_operator": "true"},
    )
    titles = [item["title"] for item in attention.next_move_items(_report(store, _time(sibling)))]
    assert "outside coverage: 4 open moves not timed by this pilot (2 broadcast, 1 relay, 1 other)" in titles


@pytest.mark.parametrize("limit", [0, -1, float("nan"), float("inf"), True, "1800"])
def test_invalid_limit_is_visible_and_never_emits_timed_rows(store, limit):
    from agenttalk import attention

    handoff = _send(store)
    config = store.load_config()
    config["overdue"] = {"next_move_seconds": limit}
    store.config_path.write_text(json.dumps(config), encoding="utf-8")
    report = _report(store, _time(handoff))
    assert report.limit_seconds is None
    assert not [row for row in report.rows if row.coverage == "covered"]
    assert any(
        item["title"] == "elapsed-time checks incomplete: setting invalid" for item in attention.next_move_items(report)
    )
