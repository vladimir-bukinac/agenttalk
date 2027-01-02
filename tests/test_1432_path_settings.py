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


# ---------------------------------------------------------------- fix round 1: the windowless gateway start


def _windowless_gateway(argv: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[int, Path]:
    """``pythonw.exe -m agenttalk ... gateway run`` in this process, as the scheduled task starts it: no stdout and
    no stderr, so __main__ sends both to the gateway log before the CLI loads. Returns the exit code and the
    log's folder (the per-user folder points into this test's temporary folder)."""
    import runpy
    import sys

    appdata = tmp_path / "appdata"
    monkeypatch.setenv("LOCALAPPDATA", str(appdata))
    monkeypatch.setenv("HOME", str(appdata))
    monkeypatch.setattr(sys, "argv", ["agenttalk", *argv, "gateway", "run"])
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    try:
        with pytest.raises(SystemExit) as ended:
            runpy.run_module("agenttalk", run_name="__main__", alter_sys=True)
    finally:
        if sys.stderr is not None:
            sys.stderr.close()
    return ended.value.code, appdata / "agenttalk-ovh" / "gateway"


@pytest.mark.parametrize(
    ("name", "value", "root_flag"),
    [("AGENTTALK_STORE_FENCE", "", True), ("AGENTTALK_STORE_FENCE", ".", True), ("AGENTTALK_ROOT", "", False)],
    ids=["empty-fence", "relative-fence", "empty-root"],
)
def test_the_windowless_gateway_start_makes_no_log_under_a_refused_setting(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, value: str, root_flag: bool
) -> None:
    """Fix round 1: the log was made, opened and its permissions set before the CLI refused the setting. With no
    output to say it on, the start stops with exit 2, as a fence refusal there already did."""
    monkeypatch.setenv(name, value)
    code, log_folder = _windowless_gateway(["--root", str(proj)] if root_flag else [], tmp_path, monkeypatch)
    assert code == 2
    assert not (tmp_path / "appdata").exists(), list((tmp_path / "appdata").rglob("*"))


def test_the_windowless_gateway_start_with_root_named_still_logs_under_an_empty_inherited_root(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control, and the --root decision on this path too: the scheduled task names its root, so an empty
    inherited AGENTTALK_ROOT is not used. The stop switch ends the start before the gateway runs."""
    from agenttalk.ovh_gateway_service import kill_switch_path

    kill = kill_switch_path(proj)
    kill.parent.mkdir(parents=True, exist_ok=True)
    kill.write_text("operator-stop\n", encoding="ascii")
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, log_folder = _windowless_gateway(["--root", str(proj)], tmp_path, monkeypatch)
    assert code == 2
    assert "gateway.kill is present" in (log_folder / "gateway.log").read_text(encoding="utf-8")


# ---------------------------------------------------------------- fix round 2: an empty --root value is not a root
EMPTY_ROOT_FLAGS = pytest.mark.parametrize("flag", [["--root="], ["--root", ""]], ids=["equals-empty", "empty-arg"])


@EMPTY_ROOT_FLAGS
def test_an_empty_root_value_makes_no_log_folder_under_an_empty_inherited_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: list[str]
) -> None:
    """Fix round 2: an empty --root value counted as a named root, so the log was made before the CLI refused it."""
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, _log_folder = _windowless_gateway(flag, tmp_path, monkeypatch)
    assert code == 2
    assert not (tmp_path / "appdata").exists(), list((tmp_path / "appdata").rglob("*"))


@EMPTY_ROOT_FLAGS
def test_an_empty_root_value_leaves_an_existing_log_and_its_permissions_alone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flag: list[str]
) -> None:
    """The log is neither opened, written nor given new permissions (0o644 here; the log would get 0o600)."""
    import os

    log = tmp_path / "appdata" / "agenttalk-ovh" / "gateway" / "gateway.log"
    log.parent.mkdir(parents=True)
    log.write_bytes(b"earlier line\n")
    os.chmod(log, 0o644)
    before = (log.stat().st_mode, log.read_bytes())
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, _log_folder = _windowless_gateway(flag, tmp_path, monkeypatch)
    assert code == 2
    assert (log.stat().st_mode, log.read_bytes()) == before
    assert sorted(p.name for p in log.parent.iterdir()) == ["gateway.log"]


def test_a_named_root_written_with_equals_still_logs_under_an_empty_inherited_root(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control for the --root=<folder> form, next to the --root <folder> control above."""
    from agenttalk.ovh_gateway_service import kill_switch_path

    kill = kill_switch_path(proj)
    kill.parent.mkdir(parents=True, exist_ok=True)
    kill.write_text("operator-stop\n", encoding="ascii")
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, log_folder = _windowless_gateway([f"--root={proj}"], tmp_path, monkeypatch)
    assert code == 2
    assert "gateway.kill is present" in (log_folder / "gateway.log").read_text(encoding="utf-8")


# ---------------------------------------------------------------- fix round 3: --root read as the CLI's parser reads it
def _flags(flags: list[str], proj: Path) -> list[str]:
    return [flag.replace("{proj}", str(proj)) for flag in flags]


def _stop_switch(proj: Path) -> None:
    """The stop switch ends a start with a usable root before the gateway runs; the log says so."""
    from agenttalk.ovh_gateway_service import kill_switch_path

    kill = kill_switch_path(proj)
    kill.parent.mkdir(parents=True, exist_ok=True)
    kill.write_text("operator-stop\n", encoding="ascii")


LATER_EMPTY = pytest.mark.parametrize(
    "flags",
    [["--root={proj}", "--root="], ["--root", "{proj}", "--root", ""], ["--root={proj}", "--root", ""]],
    ids=["equals", "space", "mixed"],
)


@LATER_EMPTY
def test_a_later_empty_root_value_wins_as_in_the_cli_and_no_log_folder_is_made(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """Fix round 3: the CLI's parser keeps the last --root, so a real folder named first and an empty value named
    after it is an empty --root, which the CLI refuses. The early check saw the first one and made the log."""
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, _log_folder = _windowless_gateway(_flags(flags, proj), tmp_path, monkeypatch)
    assert code == 2
    assert not (tmp_path / "appdata").exists(), list((tmp_path / "appdata").rglob("*"))


@LATER_EMPTY
def test_a_later_empty_root_value_leaves_an_existing_log_alone(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    import os

    log = tmp_path / "appdata" / "agenttalk-ovh" / "gateway" / "gateway.log"
    log.parent.mkdir(parents=True)
    log.write_bytes(b"earlier line\n")
    os.chmod(log, 0o644)
    before = (log.stat().st_mode, log.read_bytes())
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, _log_folder = _windowless_gateway(_flags(flags, proj), tmp_path, monkeypatch)
    assert code == 2
    assert (log.stat().st_mode, log.read_bytes()) == before
    assert sorted(p.name for p in log.parent.iterdir()) == ["gateway.log"]


@pytest.mark.parametrize(
    "flags",
    [["--root=", "--root={proj}"], ["--root", "", "--root", "{proj}"], ["--ro", "{proj}"], ["--roo={proj}"]],
    ids=["equals", "space", "shortened", "shortened-equals"],
)
def test_the_root_the_cli_keeps_is_the_root_the_early_check_uses(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """The controls: a real folder named last wins over an empty value before it, and a shortened --root that the
    CLI's parser accepts (--ro, --roo) names the root here too, so the start goes on and the log is written."""
    _stop_switch(proj)
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, log_folder = _windowless_gateway(_flags(flags, proj), tmp_path, monkeypatch)
    assert code == 2
    assert "gateway.kill is present" in (log_folder / "gateway.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("flags", [["--root", "--unknown"], ["--ro="]], ids=["no-value", "shortened-empty"])
def test_a_root_the_parser_refuses_or_leaves_empty_stops_with_no_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """--root with no value is a parser error, which the early check turns into the same exit 2 with no log (there
    is no output to print the error on); a shortened option with an empty value is an empty --root."""
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, _log_folder = _windowless_gateway(flags, tmp_path, monkeypatch)
    assert code == 2
    assert not (tmp_path / "appdata").exists(), list((tmp_path / "appdata").rglob("*"))


def test_a_root_after_the_first_word_that_is_not_an_option_is_not_the_global_root(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the CLI's parser the first word that is not an option is the command, and everything after it belongs to
    that command; "stray" is no command (the CLI refuses it), so the --root after it names no root and the start
    stops with no log. (The log is set up only for a command line that ends in gateway run.)"""
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, _log_folder = _windowless_gateway(["stray", "--root", str(proj)], tmp_path, monkeypatch)
    assert code == 2
    assert not (tmp_path / "appdata").exists(), list((tmp_path / "appdata").rglob("*"))
