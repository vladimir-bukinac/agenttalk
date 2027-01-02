"""#1432: three settings that say where agenttalk may work are refused when they are empty or not a full path.

``AGENTTALK_STORE_FENCE`` empty or not a full path, ``AGENTTALK_RECOVERY_DIR`` not a full path and
``AGENTTALK_ROOT`` empty are refused with exit 2 before anything is written; ``doctor`` shows the fence in force,
and ``roster add`` names the store it changes when that store came only from the inherited ``AGENTTALK_ROOT``.
A drive-relative path (C:foo) and a rooted path without a drive (\\foo) are not full paths either. The commands
run in this process: the suite's own fence replaces whatever fence a child process is given.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agenttalk import cli, doctor
from agenttalk.store import Store, find_root

NOT_FULL = ["", ".", "proj", "C:foo", "\\foo"]


def _snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


@pytest.fixture
def proj(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A store, the current folder inside it, and a fence report of this test's own: a refusal here is on
    purpose, and must not fail the run."""
    root = tmp_path / "proj"
    Store(root).init(["lead", "worker"])
    monkeypatch.chdir(root)
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    monkeypatch.delenv("AGENTTALK_RECOVERY_DIR", raising=False)
    monkeypatch.setenv("AGENTTALK_STORE_FENCE_REPORT", str(tmp_path / "own-report.txt"))
    return root


def _set_role(proj: Path, *, root_flag: bool = True) -> int:
    return cli.main([*(["--root", str(proj)] if root_flag else []), "roster", "set-role", "worker", "reviewer"])


# ---------------------------------------------------------------- AGENTTALK_STORE_FENCE


@pytest.mark.parametrize("value", NOT_FULL)
def test_an_empty_or_not_full_fence_is_refused_and_nothing_is_written(
    proj: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, value: str
) -> None:
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", value)
    before = _snapshot(proj)
    assert _set_role(proj) == 2
    err = capsys.readouterr().err
    assert "AGENTTALK_STORE_FENCE" in err and "not a full path" in err, err
    assert _snapshot(proj) == before


@pytest.mark.parametrize("value", NOT_FULL)
def test_init_of_a_new_store_is_refused_under_a_not_full_fence_too(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, value: str
) -> None:
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    monkeypatch.chdir(fresh)
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", value)
    assert cli.main(["init", "--agents", "lead,worker"]) == 2
    assert "not a full path" in capsys.readouterr().err
    assert list(fresh.iterdir()) == []


def test_a_full_fence_and_no_fence_work_as_today(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", str(tmp_path))
    assert _set_role(proj) == 0
    monkeypatch.delenv("AGENTTALK_STORE_FENCE")
    assert cli.main(["--root", str(proj), "roster", "set-role", "worker", "builder"]) == 0
    assert Store(proj).load_config()["roles"]["worker"] == "builder"
    capsys.readouterr()


def test_doctor_shows_the_fence_in_force(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", str(tmp_path))
    rows = [c for c in doctor.run(proj).checks if c.name == "store_fence"]
    assert len(rows) == 1 and rows[0].status == "ok" and str(tmp_path.resolve()) in rows[0].details, rows
    cli.main(["--root", str(proj), "doctor"])
    assert str(tmp_path.resolve()) in capsys.readouterr().out
    monkeypatch.delenv("AGENTTALK_STORE_FENCE")
    assert not [c for c in doctor.run(proj).checks if c.name == "store_fence"]


# ---------------------------------------------------------------- AGENTTALK_RECOVERY_DIR


@pytest.mark.parametrize("value", [".", "backups", "C:backups", "\\backups"])
def test_a_recovery_folder_that_is_not_a_full_path_is_refused_and_no_folder_is_made(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, value: str
) -> None:
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setenv("AGENTTALK_RECOVERY_DIR", value)
    before = _snapshot(tmp_path)
    assert cli.main(["--root", str(proj), "backup"]) == 2
    err = capsys.readouterr().err
    assert "AGENTTALK_RECOVERY_DIR" in err and "write the full path" in err, err
    assert _snapshot(tmp_path) == before and list(work.iterdir()) == []


@pytest.mark.parametrize("form", ["full", "home", "empty", "unset"])
def test_a_full_home_empty_or_unset_recovery_folder_works_as_today(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, form: str
) -> None:
    for name in ("HOME", "USERPROFILE", "LOCALAPPDATA", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(name, str(tmp_path / "user"))
    value = {"full": str(tmp_path / "full"), "home": "~/home-backups", "empty": "", "unset": None}[form]
    if value is not None:
        monkeypatch.setenv("AGENTTALK_RECOVERY_DIR", value)
    assert cli.main(["--root", str(proj), "backup"]) == 0, capsys.readouterr().err
    where = {"full": tmp_path / "full", "home": tmp_path / "user" / "home-backups"}.get(form, tmp_path / "user")
    assert any(p.name == "manifest.json" for p in where.rglob("*")), form
    capsys.readouterr()


# ---------------------------------------------------------------- AGENTTALK_ROOT


def test_an_empty_project_setting_is_refused_before_anything_is_changed(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    before = _snapshot(proj)
    assert _set_role(proj, root_flag=False) == 2
    err = capsys.readouterr().err
    assert "AGENTTALK_ROOT" in err and "empty" in err, err
    assert _snapshot(proj) == before
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    monkeypatch.chdir(fresh)
    assert cli.main(["init", "--agents", "lead,worker"]) == 2  # init reads the setting on its own
    assert list(fresh.iterdir()) == []
    with pytest.raises(ValueError, match="AGENTTALK_ROOT"):
        find_root()
    capsys.readouterr()


def test_an_explicit_root_wins_over_an_empty_inherited_project_setting(
    proj: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    """Decision for #1432: --root names the project on purpose, so the empty setting is not used and the
    command runs there; without --root the same shell is refused (the test above)."""
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    assert _set_role(proj) == 0
    assert Store(proj).load_config()["roles"]["worker"] == "reviewer"
    capsys.readouterr()


def test_an_unset_or_full_project_setting_works_as_today(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    assert _set_role(proj, root_flag=False) == 0  # unset: the project of the current folder
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENTTALK_ROOT", str(proj))
    assert cli.main(["roster", "set-role", "worker", "builder"]) == 0
    assert Store(proj).load_config()["roles"]["worker"] == "builder"
    capsys.readouterr()


# ---------------------------------------------------------------- roster add names the store


@pytest.fixture
def inherited(proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A seat's shell: the store comes only from the inherited AGENTTALK_ROOT, with no fence (as in
    tests/test_probe_store.py; every store here stays inside the temporary folder)."""
    monkeypatch.delenv("AGENTTALK_STORE_FENCE")
    monkeypatch.setenv("AGENTTALK_ROOT", str(proj))
    monkeypatch.setenv("AGENTTALK_SELF", "lead")
    monkeypatch.chdir(tmp_path)
    return proj


def test_roster_add_names_the_store_it_changes_as_set_role_does(inherited: Path, capsys: pytest.CaptureFixture) -> None:
    assert cli.main(["roster", "add", "helper"]) == 0
    assert f"roster add: changing the store at {inherited} (from the inherited AGENTTALK_ROOT)" in (
        capsys.readouterr().err
    )
    assert cli.main(["roster", "set-role", "helper", "reviewer"]) == 0
    assert f"changing the store at {inherited} (from the inherited AGENTTALK_ROOT)" in capsys.readouterr().err


def test_roster_add_stays_quiet_for_a_seat_adding_itself_or_a_named_root(
    inherited: Path, capsys: pytest.CaptureFixture
) -> None:
    assert cli.main(["roster", "add", "lead"]) == 0  # a seat registers itself
    assert cli.main(["--root", str(inherited), "roster", "add", "other"]) == 0
    assert "inherited AGENTTALK_ROOT" not in capsys.readouterr().err
