"""Expiry refusal matches the later readers, without rejecting old records."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from agenttalk import cli, gates, knowledge as kn, knowledge_pack as kp
from agenttalk.store import Store


@pytest.fixture
def team(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "dev"])
    return store


def run(team, *args):
    return cli.main(["--root", str(team.root), *args])


def waive(team, expires):
    return run(
        team,
        "gate",
        "waive",
        "--name",
        "tests",
        "--operator",
        "lead",
        "--reason",
        "reviewed",
        "--scope",
        "global",
        "--expires",
        expires,
    )


def publish(team, expires):
    return run(
        team,
        "knowledge",
        "publish",
        "--from",
        "dev",
        "--type",
        "lesson",
        "--key",
        "expiry-test",
        "--scope",
        "process",
        "--trigger",
        "test",
        "--evidence-ref",
        "trial",
        "--review-after",
        "2000-01-01",
        "--expires-at",
        expires,
        "--verified-against",
        "a" * 40,
        "-m",
        "A test lesson",
    )


@pytest.mark.parametrize("operation", ["gate", "knowledge"])
def test_past_expiry_is_refused_without_saving(team, capsys, operation):
    now = datetime.now(timezone.utc)
    before = gates.gates_path(team.root) if operation == "gate" else kn.notes_path(team)
    old = before.read_bytes() if before.exists() else None
    date = (now - timedelta(days=2)).date().isoformat()
    assert (waive(team, date) if operation == "gate" else publish(team, date)) == 2
    assert now.date().isoformat() in capsys.readouterr().err
    assert (before.read_bytes() if before.exists() else None) == old


@pytest.mark.parametrize("operation", ["gate", "knowledge"])
def test_future_expiry_is_accepted(team, operation):
    future = (datetime.now(timezone.utc) + timedelta(days=3)).date().isoformat()
    assert (waive(team, future) if operation == "gate" else publish(team, future)) == 0


def test_gate_today_remains_active(team):
    now = datetime.now(timezone.utc)
    assert waive(team, now.date().isoformat()) == 0
    waiver = gates.load_gate_state(team.root)["gates"]["tests"]["waiver"]
    assert gates._waiver_active(waiver, now=now)


def test_lesson_today_at_midnight_is_already_expired(team, capsys):
    now = datetime.now(timezone.utc)
    assert publish(team, now.date().isoformat()) == 2
    assert now.date().isoformat() in capsys.readouterr().err
    assert not kn.notes_path(team).exists()


@pytest.mark.parametrize("operation,expected", [("gate", 0), ("knowledge", 2)])
def test_exact_expiry_matches_reader_boundary(team, monkeypatch, operation, expected):
    fixed = datetime(2030, 1, 2, 12, tzinfo=timezone.utc)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(cli, "datetime", Clock)
    monkeypatch.setattr(kn, "_coerce_now", lambda now=None: fixed)
    result = waive(team, fixed.isoformat()) if operation == "gate" else publish(team, fixed.isoformat())
    assert result == expected
    if operation == "gate":
        waiver = gates.load_gate_state(team.root)["gates"]["tests"]["waiver"]
        assert gates._waiver_active(waiver, now=fixed)


def test_old_pack_lessons_can_still_be_imported_and_read(team, tmp_path, monkeypatch):
    folder = tmp_path / "packs"
    folder.mkdir()
    monkeypatch.setattr(kp, "PACKS_DIR", folder)
    item = {
        "key": "old",
        "scope": "process",
        "trigger": "when old",
        "body": "Old lesson.",
        "applies_to": ["migration"],
        "evidence": "trial",
        "pack": "demo",
        "pack_version": 1,
    }
    (folder / "demo.jsonl").write_text(json.dumps(item) + "\n", encoding="utf8")
    kp.load(
        team,
        "demo",
        registry=lambda: ("rh", kn.VIRTUAL_PROCESS_DOMAIN_HASH),
        now=datetime(2000, 1, 1, tzinfo=timezone.utc),
    )
    events, problems = kn.read_events(team)
    assert not problems and events
    notes = kn.current_view(events)
    note = notes[(kn.PROCESS_DOMAIN, "pack.demo:old")]
    assert kn.compute_lesson_state(note)["expired"]
