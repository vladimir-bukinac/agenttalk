"""The breaker remains authoritative across operator and status paths."""

from pathlib import Path
from threading import Thread

import pytest

from agenttalk import cli
from agenttalk.store import LockContention
from agenttalk.wrapper import loop
from agenttalk.wrapper.obligations import _new_ledger
from test_1204_breaker import _trip
from test_owed_action_detection import _gate, _store


@pytest.mark.parametrize("tripped", [False, True])
def test_operator_question_waits_for_breaker_then_is_answered(tmp_path, tripped):
    store = _store(tmp_path)
    store.set_operator_facing("beta")
    gate = _trip(store) if tripped else _gate(store)
    question = store.send(
        sender="alpha",
        recipient="beta",
        kind="question",
        body="Choose",
        meta={"request_id": "esc-breaker", "needs_operator": "true"},
    )
    cursor_before = store.cursor("beta")
    calls = []

    def answer(record):
        calls.append(record["id"])
        assert (
            cli.main(
                [
                    "--root",
                    str(tmp_path),
                    "relay",
                    "operator-answer",
                    "--from",
                    "beta",
                    "--to-request",
                    "esc-breaker",
                    "-m",
                    "Proceed",
                    "--quiet",
                ]
            )
            == 0
        )
        return loop.DriveOutcome(ok=True)

    def run():
        return loop.run_loop(
            store, "beta", answer, commit_gate=gate, clock=lambda: 0.0, sleep=lambda _: None, max_turns=1, max_polls=5
        )

    if tripped:
        assert run() == 0
        assert calls == [] and store.cursor("beta") == cursor_before
        gate.reset_compliance_breaker(actor="beta", reason="repaired")
    assert run() == 1
    assert calls == [question.id]
    answers = [m for m in store.messages_for("alpha") if (m.meta or {}).get("operator_answer") == "true"]
    assert len(answers) == 1 and answers[0].body == "Proceed"


@pytest.mark.parametrize("missing", [False, True])
def test_status_does_not_clear_a_newly_tripped_breaker_hold(tmp_path, monkeypatch, missing):
    store = _store(tmp_path)
    gate = _gate(store)
    tripped = []
    if missing:
        exists = Path.exists

        def exists_then_trip(path):
            result = exists(path)
            if path == gate.epoch_anchor_path and not result and not tripped:
                tripped.append(True)
                _trip(store)
            return result

        monkeypatch.setattr(Path, "exists", exists_then_trip)
    else:
        gate._write(_new_ledger())
        load = gate._load

        def load_then_trip(*, create=True):
            snapshot = load(create=create)
            if not create and not tripped:
                tripped.append(True)
                _trip(store)
            return snapshot

        monkeypatch.setattr(gate, "_load", load_then_trip)
    gate.status()
    assert tripped
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"
    assert _gate(store).status()["breaker"]["tripped"] is True


def test_reset_does_not_clear_a_newly_tripped_breaker_hold(tmp_path, monkeypatch):
    store = _store(tmp_path)
    gate = _trip(store)
    original = type(store).clear_config_blocked_hold
    tripped = []

    def trip_before_clear(self, agent, *args, **kwargs):
        if kwargs.get("only_summary") and not tripped:
            tripped.append(True)
            _trip(store)
        return original(self, agent, *args, **kwargs)

    monkeypatch.setattr(type(store), "clear_config_blocked_hold", trip_before_clear)
    gate.reset_compliance_breaker(actor="lead", reason="repaired")
    assert tripped
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"
    assert _gate(store).status()["breaker"]["tripped"] is True


def test_status_holds_ledger_lock_through_hold_removal(tmp_path, monkeypatch):
    store = _store(tmp_path)
    gate = _gate(store)
    gate._write(_new_ledger())
    store.write_config_blocked_hold("beta", summary="owed_action_compliance_breaker")
    hold_path = store.config_blocked_hold_path("beta")
    unlink = Path.unlink
    attempts = []

    def try_ledger_lock():
        try:
            with store._exclusive_lock(gate.path.with_suffix(".lock"), timeout=0.2, poll=0.01):
                attempts.append("acquired")
        except LockContention:
            attempts.append("blocked")

    def check_before_unlink(path, *args, **kwargs):
        if path == hold_path:
            contender = Thread(target=try_ledger_lock)
            contender.start()
            contender.join(5)
            assert not contender.is_alive()
        return unlink(path, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", check_before_unlink)
    gate.status()
    assert attempts == ["blocked"]
    assert store.read_config_blocked_hold("beta") is None


def test_status_without_hold_does_not_lock_for_a_clear(tmp_path, monkeypatch):
    store = _store(tmp_path)
    gate = _gate(store)

    def unexpected_clear(*args, **kwargs):
        pytest.fail("status attempted a clear when no hold exists")

    monkeypatch.setattr(store, "clear_config_blocked_hold", unexpected_clear)
    assert gate.status()["breaker"] == {}
