"""#498 step 1: `release` says that the stop order is saved, not that the agents stood down, and a wrapper that
stops for an order sent before it started says so. Throwaway stores; the real release command and wrapper loop."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from _wrap_loop import run_wrapped_loop

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop, recv_api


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
    assert "agenttalk --root" in out and "status" in out  # the command that shows who is still running


def test_release_to_one_agent_says_the_order_is_saved(tmp_path, capsys) -> None:
    _store(tmp_path)
    assert _release(tmp_path, "--to", "beta") == 0
    out = capsys.readouterr().out
    _says_saved(out)
    assert "beta stops when it reads" in out


def test_release_to_many_agents_says_the_order_is_saved(tmp_path, capsys) -> None:
    _store(tmp_path)
    assert _release(tmp_path, "--all") == 0
    out = capsys.readouterr().out
    _says_saved(out)
    assert "these 2 agents" in out and "Each one stops when it reads" in out


def _valid_release(s: Store):
    return s.send(
        sender="lead",
        recipient="beta",
        body="maintenance",
        kind="release",
        meta={"release_authority": "human", "operator_decision": "true", "authority_reason": "maintenance"},
    )


def _run(s: Store, started: str, monkeypatch) -> None:
    """The real wrap path, with its answer check; only the wrapper clock is fixed, to choose "before the start"."""

    def forbidden(_rec):
        raise AssertionError("a turn was started")

    monkeypatch.setattr(loop, "run_loop", partial(loop.run_loop, now_iso=lambda: started))
    run_wrapped_loop(s, "beta", forbidden)


def _spent_note(err: str, order) -> bool:
    return (
        f"stop order sent at {order.ts}" in err
        and "before this wrapper started" in err
        and "used up now" in err
        and "starting the agent again is enough" in err
    )


def test_an_order_from_before_the_start_is_named_when_obeyed(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    order = _valid_release(s)
    _run(s, "2999-01-01T00:00:00Z", monkeypatch)
    assert _spent_note(capsys.readouterr().err, order)


def test_an_order_sent_while_running_gets_no_such_note(tmp_path, capsys, monkeypatch) -> None:
    s = _store(tmp_path)
    order = _valid_release(s)
    _run(s, "2000-01-01T00:00:00Z", monkeypatch)
    assert "before this wrapper started" not in capsys.readouterr().err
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
