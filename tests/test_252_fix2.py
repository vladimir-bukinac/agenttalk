"""Regressions for queued cancellations and unreadable history."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from agenttalk import reply_transport
from agenttalk.wrapper import loop, recv_api
from agenttalk.wrapper.health import WrapperHealthWriter
from test_252_admission import _rescind, _run, _store, _task


def test_older_unreadable_file_does_not_hold_request(tmp_path, monkeypatch):
    store = _store(tmp_path)
    old = store.send(sender="alpha", recipient="alpha", kind="note", body="old")
    task = _task(store)
    read = Path.read_text

    def unreadable(path, *args, **kwargs):
        if path.name == old.id + ".json":
            raise PermissionError("injected")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable)
    _, driven, _ = _run(store)
    assert [r["id"] for r in driven] == [task.id]


def test_newer_unreadable_eventually_runs_and_reports_health(tmp_path, monkeypatch, capsys):
    store = _store(tmp_path)
    task = _task(store)
    later = store.send(sender="alpha", recipient="alpha", kind="note", body="later")
    read = Path.read_text

    def unreadable(path, *args, **kwargs):
        if path.name == later.id + ".json":
            raise PermissionError("injected")
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", unreadable)
    now, health_seen, driven = [0.0], [], []
    health = WrapperHealthWriter(store, "beta", cli="claude", mode="loop")

    def drive(record):
        driven.append(record["id"])
        health_seen.append(store.read_health("beta"))
        return True

    loop.run_loop(
        store, "beta", drive, clock=lambda: now[0],
        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
        idle_interval=1, on_health_idle=health.idle, max_polls=100, max_turns=1,
    )
    assert driven == [task.id] and 60 <= now[0] <= 90
    assert "check unavailable" in capsys.readouterr().err
    assert "request_currentness_unreadable" in str(health_seen[0])
    health.idle()
    assert "request_currentness_unreadable" in str(store.read_health("beta"))


def test_skipped_request_preserves_its_reply_as_refused(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    draft = reply_transport.reply_draft_path(store, "beta", task.id)
    draft.parent.mkdir(parents=True)
    draft.write_text("draft", encoding="utf-8")
    _rescind(store)
    _, driven, _ = _run(store)
    assert not driven and not draft.exists()
    assert draft.with_suffix(".refused.md").read_text(encoding="utf-8") == "draft"
    assert draft not in reply_transport.stray_reply_drafts(store, "beta")


def test_skipped_draft_does_not_overwrite_existing_refusal(tmp_path):
    store = _store(tmp_path)
    task = _task(store)
    draft = reply_transport.reply_draft_path(store, "beta", task.id)
    draft.parent.mkdir(parents=True)
    draft.write_text("new draft", encoding="utf-8")
    existing = draft.with_suffix(".refused.md")
    existing.write_text("older draft", encoding="utf-8")
    _rescind(store)
    _run(store)
    assert not draft.exists()
    assert existing.read_text(encoding="utf-8") == "older draft"
    assert [p.read_text(encoding="utf-8") for p in draft.parent.glob(f"{draft.stem}.*.refused.md")] == ["new draft"]
    assert not reply_transport.stray_reply_drafts(store, "beta")


@pytest.mark.parametrize("mismatch", ["recipient", "sender"])
def test_row_from_another_party_does_not_skip_request(tmp_path, monkeypatch, mismatch):
    store = _store(tmp_path)
    task = _task(store)
    row = SimpleNamespace(is_broadcast=False, opener_recipient="beta", opener_sender="alpha",
                          state="closed-superseded")
    setattr(row, "opener_" + mismatch, "other")
    monkeypatch.setattr(recv_api, "thread_row_for", lambda *args, **kwargs: row)
    record = recv_api.to_record(task, mode="global", cursor_before="", cursor_after=task.id)
    record["kind"] = "message"  # The full-history branch still protects later non-request messages.
    assert recv_api.superseded_for_responder(store, "beta", record) == "current"


@pytest.mark.parametrize("mismatch", ["sender", "recipient", "request", "older"])
def test_group_cancellation_must_match_the_request_and_member(tmp_path, monkeypatch, mismatch):
    store = _store(tmp_path)
    opener = SimpleNamespace(kind="question", recipient="beta", sender="alpha", id="2",
                             meta={"request_id": "rq-1", "broadcast_id": "bc-1"})
    cancel = SimpleNamespace(kind="rescind", recipient="beta", sender="alpha", id="3",
                             meta={"request_id": "rq-1"})
    if mismatch == "request":
        cancel.meta["request_id"] = "rq-other"
    elif mismatch == "older":
        cancel.id = "1"
    else:
        setattr(cancel, mismatch, "other")
    monkeypatch.setattr(store, "_validated_message_snapshot", lambda **kw: (
        [m for m in (opener, cancel) if not kw.get("since_id") or m.id > kw["since_id"]], [], None, None, None))
    monkeypatch.setattr(recv_api, "thread_row_for", lambda *args, **kwargs: None)
    record = {"id": "2", "kind": "question", "from": "alpha", "request_id": "rq-1", "broadcast_id": "bc-1"}
    assert recv_api.superseded_for_responder(store, "beta", record) == "current"
