"""Regressions for the bounded currentness check and later-message scan."""
import json
from pathlib import Path

import pytest

from agenttalk.store import RescindedTaskRefused
from agenttalk.wrapper import loop, recv_api
from test_252_admission import _rescind, _store, _task


def record(msg):
    return recv_api.to_record(msg, mode="global", cursor_before="", cursor_after=msg.id)


def test_old_read_failure_does_not_use_up_a_later_wait(tmp_path, monkeypatch):
    store = _store(tmp_path)
    task = _task(store)
    now = [0.0]
    state = {"phase": 0, "calls": 0}
    original = recv_api.superseded_for_responder

    def check(store, agent, rec):
        if rec.get("id") != task.id:
            return original(store, agent, rec)
        state["calls"] += 1
        if state["phase"] == 0:
            return "unreadable" if state["calls"] == 1 else "current"
        return "unreadable" if state["calls"] <= 3 else "superseded"

    def drive(rec):
        if state["phase"] == 0:
            _rescind(store)
        state["phase"] += 1
        state["calls"] = 0
        now[0] += 100
        return False

    monkeypatch.setattr(recv_api, "superseded_for_responder", check)
    loop.run_loop(store, "beta", drive, clock=lambda: now[0],
                  sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
                  idle_interval=1, max_polls=10)
    assert state["phase"] == 1
    assert state["calls"] >= 2


def test_old_message_is_never_opened_for_a_request(tmp_path, monkeypatch):
    store = _store(tmp_path)
    old = store.send(sender="alpha", recipient="alpha", kind="note", body="old")
    task = _task(store)
    read = Path.read_text

    def checked(path, *args, **kwargs):
        assert path.name != old.id + ".json", "old message was opened"
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", checked)
    assert recv_api.superseded_for_responder(store, "beta", record(task)) == "current"


def test_legacy_new_request_reusing_cancelled_id_is_current(tmp_path, monkeypatch):
    store = _store(tmp_path)
    _task(store)
    _rescind(store)
    with monkeypatch.context() as patch:
        patch.setattr(store, "_refuse_rescinded_task", lambda *args, **kwargs: None)
        new = _task(store)
    assert recv_api.superseded_for_responder(store, "beta", record(new)) == "current"


def test_new_request_reusing_cancelled_id_is_refused(tmp_path):
    store = _store(tmp_path)
    _task(store)
    _rescind(store)
    with pytest.raises(RescindedTaskRefused):
        _task(store)


def test_impossible_date_cancellation_does_not_count(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    cancel = _rescind(store)
    (store.messages_dir / (cancel.id + ".json")).unlink()
    data = cancel.to_dict()
    data["id"] = "99999999-999999-999999-aaaa"
    (store.messages_dir / (data["id"] + ".json")).write_text(json.dumps(data), encoding="utf-8")
    assert recv_api.superseded_for_responder(store, "beta", record(task)) == "current"


def test_unreadable_impossible_date_does_not_hold(tmp_path, monkeypatch):
    store = _store(tmp_path)
    task = _task(store)
    invalid = store.messages_dir / "99999999-999999-999999-aaaa.json"
    invalid.write_text("x", encoding="utf-8")
    read = Path.read_text

    def checked(path, *args, **kwargs):
        if path == invalid:
            raise PermissionError("injected")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", checked)
    assert recv_api.superseded_for_responder(store, "beta", record(task)) == "current"


def test_impossible_date_with_invalid_utf8_does_not_hold(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    (store.messages_dir / "99999999-999999-999999-aaaa.json").write_bytes(b"\xff")
    assert recv_api.superseded_for_responder(store, "beta", record(task)) == "current"


def test_broadcast_proposal_is_checked_for_a_later_cancel(tmp_path):
    store = _store(tmp_path)
    proposal = store.send(sender="alpha", recipient="beta", kind="proposal", body="work",
                          meta={"request_id": "rq-1", "broadcast_id": "bc-1"})
    _rescind(store)
    assert recv_api.superseded_for_responder(store, "beta", record(proposal)) == "superseded"
