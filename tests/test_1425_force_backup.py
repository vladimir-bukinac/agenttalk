"""Force initialization preserves prior settings and dropped-agent messages."""

import json
import os
from contextlib import contextmanager
from pathlib import Path

import pytest

from agenttalk import cli, doctor
from agenttalk.store import Store
from agenttalk import _atomic


@pytest.fixture
def team(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "worker", "lost"])
    store.set_role("lead", "lead")
    return store


def force(store, names="lead,worker"):
    return cli.main(["--root", str(store.root), "init", "--agents", names, "--force", "--no-packs"])


def backups(store):
    return sorted(store.dir.glob("config.before-force-*.json"))


def test_force_backup_survives_later_roster_add(team, capsys):
    cfg = team.load_config()
    cfg["invented_secret"] = "fake-secret-1425"
    team._write_config(cfg)
    before = team.config_path.read_bytes()
    assert force(team) == 0
    found = backups(team)
    assert len(found) == 1 and found[0].read_bytes() == before
    notice = capsys.readouterr().err
    assert found[0].name in notice and "lost" in notice and "fake-secret-1425" not in notice
    assert "init --force" in notice and ".agenttalk/" in notice and "messages name them" in notice
    team.add_agent("newcomer")
    assert found[0].read_bytes() == before


def test_force_fails_when_link_creation_fails(team, monkeypatch):
    before = team.config_path.read_bytes()
    original = os.link

    def fail(*args, **kwargs):
        if Path(args[0]) == team.config_path:
            raise OSError("hard links unavailable")
        return original(*args, **kwargs)

    monkeypatch.setattr("agenttalk.store.os.link", fail)
    assert force(team) == 2
    assert team.config_path.read_bytes() == before


def test_backup_is_a_hard_link_when_created(team, monkeypatch):
    original = os.link
    seen = []

    def record(src, dst, **kwargs):
        result = original(src, dst, **kwargs)
        if Path(src) == team.config_path:
            seen.append(os.path.samefile(src, dst))
        return result

    monkeypatch.setattr("agenttalk.store.os.link", record)
    assert force(team) == 0
    assert seen == [True]


def test_two_forces_in_same_second_keep_distinct_backups(team, monkeypatch):
    monkeypatch.setattr("agenttalk.store._now_iso", lambda: "2030-01-02T03:04:05Z")
    assert force(team) == 0
    first = backups(team)[0].read_bytes()
    assert force(team) == 0
    assert len(backups(team)) == 2
    assert first in [p.read_bytes() for p in backups(team)]


def test_linked_config_is_refused(team):
    os.link(team.config_path, team.dir / "other-config-name")
    before = team.config_path.read_bytes()
    assert force(team) == 2
    assert team.config_path.read_bytes() == before


def test_corrupt_config_is_backed_up_before_force(team):
    team.config_path.write_bytes(b"{ invalid config")
    assert force(team) == 0
    assert backups(team)[0].read_bytes() == b"{ invalid config"


def test_no_existing_config_has_no_backup(tmp_path):
    store = Store(tmp_path)
    assert force(store) == 0
    assert backups(store) == []


def test_doctor_and_prune_keep_out_of_team_messages(team, capsys):
    team.send(sender="worker", recipient="lost", kind="message", body="hello")
    team.remove_agent("lost")
    invalid = team.list_invalid_message_paths()
    assert len(invalid) == 1
    check = doctor._check_store_hygiene(team)
    assert "not checked further" in check.details + check.fix
    assert "roster add" in check.details + check.fix
    assert cli.main(["--root", str(team.root), "prune", "--invalid"]) == 0
    assert invalid[0][0].exists()
    output = capsys.readouterr()
    assert "roster add" in output.err and "nothing to move" in output.out


def test_prune_json_remains_parseable_with_kept_messages(team, capsys):
    team.send(sender="worker", recipient="lost", kind="message", body="hello")
    team.remove_agent("lost")
    assert cli.main(["--root", str(team.root), "prune", "--invalid", "--json"]) == 0
    output = capsys.readouterr()
    assert json.loads(output.out)["selected"] == []
    assert "roster add" in output.err


def test_prune_moves_damaged_files_and_keeps_unknown_agent_files(team, capsys):
    team.send(sender="worker", recipient="lost", kind="message", body="hello")
    team.remove_agent("lost")
    unknown = team.list_invalid_message_paths()[0][0]
    damaged = team.messages_dir / "damaged.json"
    damaged.write_text("{invalid", encoding="utf8")
    check = doctor._check_store_hygiene(team)
    assert "roster add" in check.fix and "prune" in check.fix
    assert cli.main(["--root", str(team.root), "prune", "--invalid"]) == 0
    assert unknown.exists() and not damaged.exists()
    assert (team.quarantine_dir / damaged.name).exists()
    assert "1 message" in capsys.readouterr().err


def test_refused_replacement_removes_backup(team, monkeypatch, capsys):
    before = team.config_path.read_bytes()
    cursors = {p.name: p.read_bytes() for p in team.state_dir.glob("*.cursor")}
    from agenttalk import store as store_module

    original = store_module._atomic_write_text

    def refuse(path, *args, **kwargs):
        if path == team.config_path and kwargs.get("require_replace"):
            raise OSError("injected replacement failure")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(store_module, "_atomic_write_text", refuse)
    assert force(team) == 2
    assert team.config_path.read_bytes() == before
    assert {p.name: p.read_bytes() for p in team.state_dir.glob("*.cursor")} == cursors
    assert backups(team) == []
    assert "unchanged" in capsys.readouterr().err.lower()


def test_notice_failure_keeps_settings_and_cursors(team, monkeypatch):
    before = team.config_path.read_bytes()
    cursors = {p.name: p.read_bytes() for p in team.state_dir.glob("*.cursor")}

    def refuse(_message):
        raise OSError("injected notice failure")

    monkeypatch.setattr("agenttalk.store._write_waiting_warning", refuse)
    assert force(team) == 2
    assert team.config_path.read_bytes() == before
    assert {p.name: p.read_bytes() for p in team.state_dir.glob("*.cursor")} == cursors
    assert backups(team) == []


def test_lock_failure_keeps_settings_and_cursors(team, monkeypatch):
    before = team.config_path.read_bytes()
    cursors = {p.name: p.read_bytes() for p in team.state_dir.glob("*.cursor")}

    @contextmanager
    def refuse(*_args, **_kwargs):
        raise OSError("injected lock failure")
        yield

    monkeypatch.setattr(Store, "_config_lock", refuse)
    assert force(team) == 2
    assert team.config_path.read_bytes() == before
    assert {p.name: p.read_bytes() for p in team.state_dir.glob("*.cursor")} == cursors
    assert backups(team) == []


def test_failed_backup_removal_names_danger(team, monkeypatch, capsys):
    from agenttalk import store as store_module

    original_write = store_module._atomic_write_text
    original_unlink = Path.unlink

    def refuse_write(path, *args, **kwargs):
        if path == team.config_path and kwargs.get("require_replace"):
            raise OSError("injected replacement failure")
        return original_write(path, *args, **kwargs)

    def refuse_unlink(path, *args, **kwargs):
        if path.name.startswith("config.before-force-"):
            raise OSError("injected removal failure")
        return original_unlink(path, *args, **kwargs)

    monkeypatch.setattr(store_module, "_atomic_write_text", refuse_write)
    monkeypatch.setattr(Path, "unlink", refuse_unlink)
    assert force(team) == 2
    found = backups(team)
    assert len(found) == 1
    message = capsys.readouterr().err
    assert found[0].name in message and "change" in message.lower()
    assert "settings unchanged" in message and "by hand" in message


def test_backup_survives_later_in_place_fallback(team, monkeypatch):
    before = team.config_path.read_bytes()
    assert force(team) == 0
    backup = backups(team)[0]
    calls = []
    original = _atomic._direct_write

    def record(path, *args, **kwargs):
        calls.append(path)
        return original(path, *args, **kwargs)

    monkeypatch.setattr(_atomic, "_sandbox_direct_write", True)
    monkeypatch.setattr(_atomic, "_direct_write", record)
    team.add_agent("newcomer")
    assert team.config_path in calls
    assert backup.read_bytes() == before
