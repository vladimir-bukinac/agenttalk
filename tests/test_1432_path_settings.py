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


@pytest.mark.parametrize("how", [["--path", "{fresh}"], ["--here"]], ids=["path", "here"])
def test_init_that_names_its_folder_works_under_an_empty_project_setting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, how: list[str]
) -> None:
    """Fix round 4: init --path and init --here name the folder themselves, so the empty setting is never read."""
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    monkeypatch.chdir(fresh)
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    argv = ["init", *(part.replace("{fresh}", str(fresh)) for part in how), "--agents", "lead,worker"]
    assert cli.main(argv) == 0, capsys.readouterr().err
    assert Store(fresh).load_config()["agents"] == ["lead", "worker"]


HOOKS = pytest.mark.parametrize(
    "hook",
    [["checkpoint", "save", "--hook", "--for", "worker"], ["heartbeat", "--hook", "--fallback-for", "worker"]],
    ids=["checkpoint-save", "fallback-heartbeat"],
)


@HOOKS
@pytest.mark.parametrize(
    ("name", "value"),
    [("AGENTTALK_ROOT", ""), ("AGENTTALK_STORE_FENCE", ""), ("AGENTTALK_STORE_FENCE", ".")],
    ids=["empty-root", "empty-fence", "relative-fence"],
)
def test_a_hook_under_a_refused_setting_ends_with_0_and_writes_nothing(
    proj: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
    hook: list[str],
    name: str,
    value: str,
) -> None:
    """Fix round 4: exit 2 from a Claude Code hook can stop it from shortening a conversation, so a hook ends
    with 0 as before #1432, says why in exactly one line, and writes nothing: no checkpoint, no heartbeat, no hook
    log, no fence report (the setting is refused before any store is looked at)."""
    before = _snapshot(tmp_path)
    monkeypatch.setenv(name, value)
    assert cli.main(hook) == 0
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and name in err, err
    assert _snapshot(tmp_path) == before


@HOOKS
def test_a_hook_at_a_fence_that_leaves_its_store_out_says_so_once_and_reports_once(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, hook: list[str]
) -> None:
    """Fix round 5 (zlead's decisions 1 and 4): a full fence that leaves the store out is refused by the store's
    own check. The hook still ends with 0 and says why in exactly one line; it writes nothing into the store, and
    the report for refused folders, set up on purpose, gets exactly one line (not a second one when the checkpoint
    hook notes its error)."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", str(elsewhere))
    before = _snapshot(proj)
    assert cli.main(hook) == 0
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "refusing" in err and "AGENTTALK_STORE_FENCE" in err, err
    assert _snapshot(proj) == before
    assert len((tmp_path / "own-report.txt").read_text(encoding="utf-8").splitlines()) == 1


@pytest.mark.parametrize("value", ["", "."], ids=["empty-fence", "relative-fence"])
def test_checkpoint_resume_hook_keeps_the_ordinary_refusal(
    proj: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, value: str
) -> None:
    """Fix round 5 (zlead's decision 2): the resume hook runs when a session starts and stops nothing, so a wrong
    fence ends it with exit 2 and the refusal, where the person can see that the folder setting is wrong."""
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", value)
    assert cli.main(["checkpoint", "resume", "--hook", "--for", "worker"]) == 2
    out, err = capsys.readouterr()
    assert out == "" and "AGENTTALK_STORE_FENCE" in err, (out, err)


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


# ---------------------------------------------------------------- the windowless gateway start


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


def _flags(flags: list[str], proj: Path) -> list[str]:
    return [flag.replace("{proj}", str(proj)) for flag in flags]


def _stop_switch(proj: Path) -> None:
    """The stop switch ends a start with a usable root before the gateway runs; the log says so."""
    from agenttalk.ovh_gateway_service import kill_switch_path

    kill = kill_switch_path(proj)
    kill.parent.mkdir(parents=True, exist_ok=True)
    kill.write_text("operator-stop\n", encoding="ascii")


@pytest.mark.parametrize("value", ["", "."], ids=["empty-fence", "relative-fence"])
def test_the_windowless_gateway_start_makes_no_log_under_a_refused_fence(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    """The fence says where files may be written, so a wrong one stops the start before the log is made; with no
    output to say it on, the start ends with exit 2, as a fence refusal there already did."""
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", value)
    code, _log_folder = _windowless_gateway(["--root", str(proj)], tmp_path, monkeypatch)
    assert code == 2
    assert not (tmp_path / "appdata").exists(), list((tmp_path / "appdata").rglob("*"))


@pytest.mark.parametrize(
    ("flags", "said"),
    [
        ([], "AGENTTALK_ROOT is set but empty"),
        (["--root="], "AGENTTALK_ROOT is set but empty"),
        (["--root", ""], "AGENTTALK_ROOT is set but empty"),
        (["--root={proj}", "--root="], "AGENTTALK_ROOT is set but empty"),
        (["--ro="], "AGENTTALK_ROOT is set but empty"),
        (["--root", "--unknown"], "--root"),
        (["stray", "--root", "{proj}"], "invalid choice"),
    ],
    ids=["no-root", "equals-empty", "empty-arg", "later-empty", "shortened-empty", "no-value", "stray-word"],
)
def test_the_windowless_gateway_start_says_why_it_stops_in_its_log(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str], said: str
) -> None:
    """Fix round 4: the log is the only place a person can read why a start without a window stopped, so an empty
    AGENTTALK_ROOT, and a command line the CLI refuses, end there with exit 2, in the CLI's own words."""
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, log_folder = _windowless_gateway(_flags(flags, proj), tmp_path, monkeypatch)
    assert code == 2
    assert said in (log_folder / "gateway.log").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "flags",
    [["--root", "{proj}"], ["--root={proj}"], ["--root=", "--root={proj}"], ["--ro", "{proj}"], ["--roo={proj}"]],
    ids=["space", "equals", "later-named", "shortened", "shortened-equals"],
)
def test_the_windowless_gateway_start_with_root_named_still_runs_under_an_empty_inherited_root(
    proj: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    """The controls: the scheduled task names its root, so an empty inherited AGENTTALK_ROOT is not used; the root
    the CLI keeps (the last one, in any spelling) is used, and the stop switch ends the start before the gateway
    runs."""
    _stop_switch(proj)
    monkeypatch.setenv("AGENTTALK_ROOT", "")
    code, log_folder = _windowless_gateway(_flags(flags, proj), tmp_path, monkeypatch)
    assert code == 2
    assert "gateway.kill is present" in (log_folder / "gateway.log").read_text(encoding="utf-8")
