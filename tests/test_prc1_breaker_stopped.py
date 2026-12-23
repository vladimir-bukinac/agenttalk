"""#1204, the maintainers' second read of PR-C1: a stopped agent's warning and stand-down."""

import json
from pathlib import Path

import pytest

from agenttalk import cli
from agenttalk.wrapper import loop, recv_api
from agenttalk.wrapper.obligations import POLICY_ENV
from test_1204_breaker import _restart, _trip
from test_owed_action_detection import _question, _store

BREAKER = "owed_action_compliance_breaker"


def _settings(monkeypatch, tmp_path: Path, kind: str) -> None:
    """Gate settings for this terminal: none, a damaged file, or a readable file that switches the gate off."""
    if kind == "missing":
        monkeypatch.delenv(POLICY_ENV, raising=False)
        return
    path = tmp_path / "commit-gate-policy.json"
    if kind == "damaged":
        path.write_text("{not json", encoding="utf-8")
    else:
        policy = {"schema_version": 1, "agents": {"beta": {"grade": "detection", "enabled": False}}}
        path.write_text(json.dumps(policy), encoding="utf-8")
    monkeypatch.setenv(POLICY_ENV, str(path))


@pytest.mark.parametrize("kind", ["missing", "damaged"])
def test_status_without_readable_settings_keeps_a_stopped_agents_warning(tmp_path, monkeypatch, kind):
    """Point 1: looking at a stopped agent from a terminal without usable gate settings never erases its warning."""
    store = _store(tmp_path)
    _trip(store)
    _settings(monkeypatch, tmp_path, kind)
    assert cli.main(["--root", str(tmp_path), "commit-gate", "--for", "beta", "status"]) == 0
    assert store.read_config_blocked_hold("beta")["summary"] == BREAKER
    # A lead's reset still removes it, in the same terminal.
    assert (
        cli.main(
            ["--root", str(tmp_path), "commit-gate", "--for", "beta", "reset", "--from", "lead", "--reason", "repaired"]
        )
        == 0
    )
    assert store.read_config_blocked_hold("beta") is None


def test_a_release_behind_an_ordinary_message_stands_a_stopped_agent_down(tmp_path):
    """Point 2: the refused message is held, so the release behind it is honoured, and no turn starts."""
    store = _store(tmp_path)
    gate = _trip(store)
    note = store.send(sender="lead", recipient="beta", kind="message", body="work", meta={})
    assert (
        cli.main(
            ["--root", str(tmp_path), "release", "--from", "lead", "--to", "beta", "--relay-human", "-m", "stand down"]
        )
        == 0
    )
    release = [m for m in store.messages_for("beta") if m.kind == "release"][-1]
    calls = []

    def drive(record):
        calls.append(record["id"])
        return loop.DriveOutcome(ok=True)

    loop.run_loop(store, "beta", drive, commit_gate=gate, clock=lambda: 0.0, sleep=lambda _: None, max_polls=10)
    assert calls == []
    assert store.stand_down_honoured("beta", release.id)
    assert recv_api.next_record(store, "beta")["id"] == note.id  # the held message waits, unread


@pytest.mark.parametrize("kind, removed", [("off", True), ("missing", False), ("damaged", False)])
def test_wrapper_start_removes_the_warning_only_when_readable_settings_say_off(tmp_path, monkeypatch, kind, removed):
    """Point 3: switching the gate off removes the warning when the wrapper starts, without a status or reset."""
    store = _store(tmp_path)
    _trip(store)
    _settings(monkeypatch, tmp_path, kind)
    _restart(monkeypatch, store)
    hold = store.read_config_blocked_hold("beta")
    assert (hold is None) if removed else (hold["summary"] == BREAKER)


def test_a_release_behind_an_owed_question_stands_a_stopped_agent_down(tmp_path):
    """Round 3, point 1: an owed question is refused at admission and held, so the release behind it is honoured."""
    store = _store(tmp_path)
    gate = _trip(store)
    question = _question(store, "q-behind-release")
    assert (
        cli.main(
            ["--root", str(tmp_path), "release", "--from", "lead", "--to", "beta", "--relay-human", "-m", "stand down"]
        )
        == 0
    )
    release = [m for m in store.messages_for("beta") if m.kind == "release"][-1]
    calls = []

    def drive(record):
        calls.append(record["id"])
        return loop.DriveOutcome(ok=True)

    loop.run_loop(store, "beta", drive, commit_gate=gate, clock=lambda: 0.0, sleep=lambda _: None, max_polls=10)
    assert calls == []
    assert store.stand_down_honoured("beta", release.id)
    assert recv_api.next_record(store, "beta")["id"] == question.id  # the owed question waits, unread


@pytest.mark.parametrize("where", ["status", "wrapper start"])
def test_an_empty_agent_entry_in_the_settings_keeps_the_warning(tmp_path, monkeypatch, where):
    """Round 3, point 2: an agent entry that is present but empty is invalid settings, not a switch-off."""
    store = _store(tmp_path)
    _trip(store)
    path = tmp_path / "commit-gate-policy.json"
    path.write_text(json.dumps({"schema_version": 1, "agents": {"beta": None}}), encoding="utf-8")
    monkeypatch.setenv(POLICY_ENV, str(path))
    if where == "status":
        assert cli.main(["--root", str(tmp_path), "commit-gate", "--for", "beta", "status"]) == 0
    else:
        _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta")["summary"] == BREAKER
