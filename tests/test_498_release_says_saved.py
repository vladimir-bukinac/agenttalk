"""#498 step 1: `release` says that the stop order is saved, not that the agents stood down, and a wrapper that
stops for an order sent before it started says so. Throwaway stores; the real release command and wrapper loop."""

from __future__ import annotations

import sys
import threading
from functools import partial
from pathlib import Path

import pytest
from _wrap_loop import run_wrapped_loop

from agenttalk import cli
from agenttalk import store as store_mod
from agenttalk.store import Store
from agenttalk.wrapper import draft_proof, loop, recv_api, run


def _store(tmp_path: Path) -> Store:
    s = Store(tmp_path)
    s.init(["lead", "beta", "gamma"])
    s.set_operator_facing("lead")
    return s


def _release(tmp_path: Path, *target: str) -> int:
    return cli.main(["--root", str(tmp_path), "release", "--from", "lead", *target, "--relay-human", "-m", "end"])


def _says_saved(out: str) -> None:
    assert "stood down" not in out
    assert "stop order is saved" in out
    assert "keep" in out and "running until then" in out
    assert "agenttalk --root" in out and "status" in out
    # status shows heartbeats and advisory health, not proof that a process runs: the words claim only that
    assert "last sign of life" in out and "who is still running" not in out


def test_release_to_one_agent_says_the_order_is_saved(tmp_path, capsys) -> None:
    _store(tmp_path)
    assert _release(tmp_path, "--to", "beta") == 0
    out = capsys.readouterr().out
    _says_saved(out)
    assert "That does not mean that beta has stopped" in out
    assert "An agent that is listening stops when it reads the order" in out
    assert "If beta is not running, the order waits for its next start" in out


def test_release_to_many_agents_says_the_order_is_saved(tmp_path, capsys) -> None:
    _store(tmp_path)
    assert _release(tmp_path, "--all") == 0
    out = capsys.readouterr().out
    _says_saved(out)
    assert "these 2 agents" in out and "That does not mean that they have stopped" in out
    assert "An agent that is listening stops when it reads the order" in out
    assert "An agent that is not running keeps its order until its next start" in out


def _valid_release(s: Store):
    return s.send(
        sender="lead",
        recipient="beta",
        body="maintenance",
        kind="release",
        meta={"release_authority": "human", "operator_decision": "true", "authority_reason": "maintenance"},
    )


def _run(s: Store, started: str | None, monkeypatch) -> None:
    """The real wrap path, with its answer check; only the wrapper clock is fixed, to choose "before the start".
    With started=None the real clock runs."""

    def forbidden(_rec):
        raise AssertionError("a turn was started")

    if started is not None:
        monkeypatch.setattr(loop, "run_loop", partial(loop.run_loop, now_iso=lambda: started))
    run_wrapped_loop(s, "beta", forbidden)


def _spent_note(err: str, order) -> bool:
    return (
        f"stop order sent at {order.ts}" in err
        and "before this wrapper began reading messages" in err
        and "It is used up now. Start the agent again to go on." in err
        and "If it stops again at once, another old stop order was waiting." in err
        and "again is enough" not in err
    )


class _BrokenStream:
    """A stream that fails the way a reentrant or custom stream can: not an OSError."""

    def write(self, _text):
        raise RuntimeError("reentrant call")

    def flush(self):
        raise RuntimeError("reentrant call")


def test_an_order_from_before_the_start_is_named_when_obeyed(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    order = _valid_release(s)
    _run(s, "2999-01-01T00:00:00Z", monkeypatch)
    assert _spent_note(capsys.readouterr().err, order)


def test_an_order_sent_while_running_gets_no_such_note(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    order = _valid_release(s)
    _run(s, "2000-01-01T00:00:00Z", monkeypatch)
    assert "stop order sent at" not in capsys.readouterr().err
    assert recv_api.next_record(s, "beta") is None  # the stop itself is unchanged: the order was obeyed and used up
    assert order.id


def test_an_order_behind_a_held_message_is_named_too(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    head = s.send(sender="lead", recipient="beta", body="work", kind="message", meta={})
    s.record_attempt_start("beta", {"id": head.id}, attempt_id="a0a0a0a0a0a0", at="2026-10-14T00:00:00Z")
    s.record_attempt_result(
        "beta", head.id, failure_class=loop.CLASS_CONFIG_BLOCKED, summary="held", at="2026-10-14T00:00:00Z"
    )
    order = _valid_release(s)
    _run(s, "2999-01-01T00:00:00Z", monkeypatch)
    assert s.stand_down_honoured("beta", order.id)
    assert _spent_note(capsys.readouterr().err, order)


def _held_head(s: Store) -> None:
    head = s.send(sender="lead", recipient="beta", body="work", kind="message", meta={})
    s.record_attempt_start("beta", {"id": head.id}, attempt_id="a0a0a0a0a0a0", at="2026-10-14T00:00:00Z")
    s.record_attempt_result(
        "beta", head.id, failure_class=loop.CLASS_CONFIG_BLOCKED, summary="held", at="2026-10-14T00:00:00Z"
    )


def test_a_note_that_cannot_be_shown_never_breaks_the_stop(tmp_path, monkeypatch) -> None:
    s = _store(tmp_path)
    order = _valid_release(s)
    monkeypatch.setattr(sys, "stderr", _BrokenStream())
    _run(s, "2999-01-01T00:00:00Z", monkeypatch)  # returns normally: the failed note did not escape the stop
    monkeypatch.undo()
    assert recv_api.next_record(s, "beta") is None
    assert order.id


def test_a_note_that_cannot_be_shown_never_breaks_the_stop_behind_a_held_message(tmp_path, monkeypatch) -> None:
    s = _store(tmp_path)
    _held_head(s)
    order = _valid_release(s)
    monkeypatch.setattr(sys, "stderr", _BrokenStream())
    _run(s, "2999-01-01T00:00:00Z", monkeypatch)
    monkeypatch.undo()
    assert s.stand_down_honoured("beta", order.id)


def test_an_order_later_in_the_same_second_is_not_called_old(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    order = _valid_release(s)
    # the start as a whole second without a fraction, as _iso_now can give it: the order came after it
    _run(s, order.ts[:19] + "Z", monkeypatch)
    assert "stop order sent at" not in capsys.readouterr().err
    assert recv_api.next_record(s, "beta") is None


def test_a_start_time_that_cannot_be_read_gives_no_note(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    _valid_release(s)
    _run(s, "not-a-time", monkeypatch)
    assert "stop order sent at" not in capsys.readouterr().err
    assert recv_api.next_record(s, "beta") is None


def test_an_order_sent_during_startup_is_named_as_before_reading(tmp_path, capsys, monkeypatch) -> None:
    """The boundary: the wrapper reads no message before its loop begins, so an order sent during the startup
    work is truly sent "before this wrapper began reading messages". Real clock, no timing tricks."""
    s = _store(tmp_path)
    sent = []
    original = draft_proof.notify_pending

    def send_during_startup(store, agent):
        if not sent:
            sent.append(_valid_release(s))
        return original(store, agent)

    monkeypatch.setattr(draft_proof, "notify_pending", send_during_startup)
    _run(s, None, monkeypatch)
    assert sent and _spent_note(capsys.readouterr().err, sent[0])


class _BlockingStream:
    """A stream that blocks on the notice the way a full pipe does, until the test lets it go."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.go = threading.Event()
        self.text: list[str] = []

    def write(self, text):
        if "stop order sent at" in text:
            self.entered.set()
            self.go.wait(60)
        self.text.append(text)
        return len(text)

    def flush(self):
        pass


def test_a_notice_that_blocks_comes_after_the_stop_is_saved_and_the_lease_is_free(tmp_path, monkeypatch) -> None:
    s = _store(tmp_path)
    s.set_managed_lead_loop("beta")
    order = _valid_release(s)
    monkeypatch.setattr(run, "make_drive", lambda *a, **k: lambda _: (_ for _ in ()).throw(AssertionError("driven")))
    monkeypatch.setattr(run, "preflight_launch_runtime", lambda argv, *a, **k: run.LaunchPreflightResult(argv, None))
    stream = _BlockingStream()
    monkeypatch.setattr(sys, "stderr", stream)
    result: list[int] = []

    def wrap() -> None:
        result.append(
            cli._wrap_loop_mode(
                s,
                "beta",
                cli="codex",
                base_argv=["codex"],
                sender="beta",
                min_interval=0.0,
                render=False,
                lead_loop=True,
            )
        )

    worker = threading.Thread(target=wrap, daemon=True)
    worker.start()
    try:
        assert stream.entered.wait(60), "the notice was never written"
        # while the notice blocks: the stop is on disk and the lease is free, so nothing waits on this stream
        marker = s.read_lead_loop_exit("beta")
        lease = s.read_lead_loop_lease("beta")
    finally:
        stream.go.set()
        worker.join(60)
    assert marker and marker["state"] == "stood_down"
    assert lease is None
    assert result == [cli._LEAD_LOOP_STOOD_DOWN_EXIT]
    assert _spent_note("".join(stream.text), order)


def test_two_old_orders_stop_two_starts_and_the_notice_allows_for_it(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    first, second = _valid_release(s), _valid_release(s)
    _run(s, None, monkeypatch)
    assert _spent_note(capsys.readouterr().err, first)
    assert recv_api.next_record(s, "beta")["id"] == second.id  # each order stops the agent once
    _run(s, None, monkeypatch)
    assert _spent_note(capsys.readouterr().err, second)
    assert recv_api.next_record(s, "beta") is None
    _run(s, None, monkeypatch)  # the third start finds no order and keeps listening until its polls end
    assert "stop order sent at" not in capsys.readouterr().err


def _cannot_free(reason):
    def release(self, agent, *, lease_id=None):
        if reason == "busy":
            raise store_mod.LockContention("lease lock busy", what="lead-loop lease")
        return False  # the lease file could not be removed

    return release


@pytest.mark.parametrize("reason", ["cannot-remove", "busy"])
def test_no_notice_while_the_lease_is_not_freed(tmp_path, capsys, monkeypatch, reason) -> None:
    s = _store(tmp_path)
    s.set_managed_lead_loop("beta")
    _valid_release(s)
    monkeypatch.setattr(run, "make_drive", lambda *a, **k: lambda _: (_ for _ in ()).throw(AssertionError("driven")))
    monkeypatch.setattr(run, "preflight_launch_runtime", lambda argv, *a, **k: run.LaunchPreflightResult(argv, None))
    monkeypatch.setattr(Store, "release_lead_loop_lease", _cannot_free(reason))
    code = cli._wrap_loop_mode(
        s, "beta", cli="codex", base_argv=["codex"], sender="beta", min_interval=0.0, render=False, lead_loop=True
    )
    # the notice could block on a full stream while this wrapper still holds the lease, so it is left out
    assert "stop order sent at" not in capsys.readouterr().err
    assert s.read_lead_loop_exit("beta")["state"] == "stood_down"
    assert s.read_lead_loop_lease("beta") is not None
    assert code == cli._LEAD_LOOP_STOOD_DOWN_EXIT
