"""Follow-ups to the queued cancellation check."""

from pathlib import Path

from agenttalk.wrapper import loop, recv_api
from agenttalk.wrapper.health import WrapperHealthWriter
from test_252_admission import _rescind, _store, _task


def test_manual_says_cancelled_id_cannot_be_reused():
    manual = (Path(__file__).resolve().parents[1] / "docs" / "AGENT-MANUAL.md").read_text(encoding="utf-8")
    assert "A cancelled ID cannot be used again; send new work under a new ID" in manual


def test_warning_clears_only_after_a_later_successful_check(tmp_path, monkeypatch):
    store = _store(tmp_path)
    first = _task(store)
    second = _task(store, rid="rq-2")
    now = [0.0]
    health = WrapperHealthWriter(store, "beta", cli="claude", mode="loop")
    original = recv_api.superseded_for_responder
    seen = []

    def check(store, agent, record):
        if record["id"] == first.id:
            return "unreadable"
        return original(store, agent, record)

    def drive(record):
        seen.append((record["id"], store.read_health("beta")))
        return True

    monkeypatch.setattr(recv_api, "superseded_for_responder", check)
    loop.run_loop(store, "beta", drive, clock=lambda: now[0],
                  sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
                  idle_interval=1, on_health_idle=health.idle, max_polls=100, max_turns=2)
    assert [item[0] for item in seen] == [first.id, second.id]
    assert "request_currentness_unreadable" in str(seen[0][1])
    assert "request_currentness_unreadable" not in str(seen[1][1])


def test_warning_survives_a_message_without_a_currentness_check(tmp_path, monkeypatch):
    store = _store(tmp_path)
    first = _task(store)
    ordinary = store.send(sender="alpha", recipient="beta", kind="message", body="hello")
    last = _task(store, rid="rq-2")
    now = [0.0]
    health = WrapperHealthWriter(store, "beta", cli="claude", mode="loop")
    original = recv_api.superseded_for_responder
    seen = []

    def check(store, agent, record):
        return "unreadable" if record["id"] == first.id else original(store, agent, record)

    def drive(record):
        seen.append((record["id"], store.read_health("beta")))
        return True

    monkeypatch.setattr(recv_api, "superseded_for_responder", check)
    loop.run_loop(store, "beta", drive, clock=lambda: now[0],
                  sleep=lambda seconds: now.__setitem__(0, now[0] + seconds),
                  idle_interval=1, on_health_idle=health.idle, max_polls=100, max_turns=3)
    assert [item[0] for item in seen] == [first.id, ordinary.id, last.id]
    assert "request_currentness_unreadable" in str(seen[1][1])
    assert "request_currentness_unreadable" not in str(seen[2][1])


def test_non_request_with_shared_id_preserves_other_openers(tmp_path):
    store = _store(tmp_path)
    store.add_agent("gamma")
    _task(store, sender="gamma")
    task = _task(store)
    message = store.send(sender="alpha", recipient="beta", kind="message", body="more work",
                         meta={"request_id": "rq-1", "in_reply_to": task.id})
    _rescind(store)
    row = recv_api.thread_row_for(store, "beta", "rq-1")
    assert row.opener_sender == "gamma"
    record = recv_api.to_record(message, mode="global", cursor_before="", cursor_after=message.id)
    assert recv_api.superseded_for_responder(store, "beta", record) == "current"
