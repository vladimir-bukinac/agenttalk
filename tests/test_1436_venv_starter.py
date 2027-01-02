"""#1436: from a README venv the supervisor starts the real Python, not the venv's small starter.

On Windows a venv's ``Scripts\\python.exe`` is a starter that runs the base interpreter as a second process.
The generated scripts now start that base interpreter themselves and name the venv in ``__PYVENV_LAUNCHER__``
(as ``multiprocessing`` does on Windows), both for their own agenttalk calls (``bin\\agenttalk.cmd``) and for
every agent they start (``Start-WrapperProcess``). The ancestor check of the supervisor claim stays as strict as
before: a starter between PowerShell (or its cmd.exe hop) and the claiming Python is still refused, and the
refusal now says what to do. ``__PYVENV_LAUNCHER__`` is not in Python's public documentation, so the tests below
start a real fresh venv.
"""

from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404 - runs only real Pythons, cmd.exe and PowerShell with argument lists
import sys
import types
from pathlib import Path

import pytest

from agenttalk import __version__, cli
from agenttalk import powershell_host as psh
from agenttalk import supervisor as sup
from agenttalk import supervisor_lifecycle as lifecycle
from agenttalk.store import Store

PWSH = r"C:\Program Files\PowerShell\7\pwsh.exe"
CMD = r"C:\Windows\System32\cmd.exe"
LAUNCHER = r"C:\proj\.venv\Scripts\python.exe"
BASE = r"C:\Python314\python.exe"
SRC = Path(__file__).resolve().parents[1] / "src"
MARK = "fresh-1436-venv-site-read"
WINDOWS = pytest.mark.skipif(os.name != "nt", reason="only a Windows venv's python.exe is a separate starter")
IN_VENV = pytest.mark.skipif(sys.prefix == sys.base_prefix, reason="the test Python must run in a venv")


# ---- which Python the generated scripts start -------------------------------------------------------------


@WINDOWS
@IN_VENV
def test_the_starter_of_this_venv_maps_to_its_real_python() -> None:
    base = sup.venv_base_python(sys.executable)
    assert os.path.normcase(base) == os.path.normcase(sys._base_executable), "the file multiprocessing starts too"


def _venv(tmp_path: Path, cfg: str | None, name: str = "python.exe", base_names=("python.exe", "pythonw.exe")):
    """An invented venv: Scripts/<name>, a base folder with `base_names`, and pyvenv.cfg holding `cfg`
    (``{base}`` is replaced by the base folder). None: no pyvenv.cfg at all."""
    base = tmp_path / "base"
    base.mkdir(exist_ok=True)
    for base_name in base_names:
        (base / base_name).write_bytes(b"")
    scripts = tmp_path / "venv" / "Scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / name).write_bytes(b"")
    if cfg is not None:
        (tmp_path / "venv" / "pyvenv.cfg").write_text(cfg.replace("{base}", str(base)), encoding="utf-8")
    return scripts / name, base


@WINDOWS
@pytest.mark.parametrize(
    ("name", "cfg", "expected"),
    [
        ("python.exe", "home = {base}\n", "python.exe"),
        ("pythonw.exe", "home = {base}\nversion = 3.14.7\n", "pythonw.exe"),
        ("tool.exe", "home = {base}\n", ""),
        ("python.exe", None, ""),
        ("python.exe", "home\n", ""),
        ("python.exe", "home = \n", ""),
        ("python.exe", "home = {base}\nhome = {base}\n", ""),
        ("python.exe", "home = {base}-moved\n", ""),
    ],
    ids=[
        "the venv's python.exe",
        "the venv's pythonw.exe",
        "another program in Scripts",
        "no pyvenv.cfg",
        "a home line without =",
        "an empty home",
        "two home lines",
        "the real Python moved away",
    ],
)
def test_only_the_venvs_own_python_takes_the_direct_way(tmp_path, monkeypatch, name, cfg, expected) -> None:
    starter, base = _venv(tmp_path, cfg, name, base_names=("python.exe", "pythonw.exe", "tool.exe"))
    monkeypatch.chdir(base)  # an empty or relative home must never resolve against the current folder
    assert sup.venv_base_python(str(starter)) == (str(base / expected) if expected else "")


@WINDOWS
def test_an_unreadable_pyvenv_cfg_or_a_python_outside_a_venv_takes_todays_way(tmp_path: Path) -> None:
    starter, base = _venv(tmp_path, None)
    (tmp_path / "venv" / "pyvenv.cfg").mkdir()  # exists, but cannot be read as a file
    assert sup.venv_base_python(str(starter)) == ""
    assert sup.venv_base_python(str(base / "python.exe")) == "", "outside a venv there is no starter"


@WINDOWS
def test_a_microsoft_store_python_takes_todays_way_and_the_refusal_names_it(tmp_path: Path) -> None:
    store = tmp_path / "WindowsApps" / "PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0"
    store.mkdir(parents=True)
    (store / "python.exe").write_bytes(b"")
    starter, _base = _venv(tmp_path, f"home = {store}\n")
    assert sup.venv_base_python(str(starter)) == "", "a Store Python may only be started through Windows"
    assert "Microsoft Store" in _refusal_of_a_starter_between_cmd_and_python()


def test_the_shim_starts_the_real_python_only_for_the_baked_starter() -> None:
    plain = sup.agenttalk_shim(LAUNCHER, "id", False)
    assert "__PYVENV_LAUNCHER__" not in plain and "AGENTTALK_START" not in plain
    shim = sup.agenttalk_shim(LAUNCHER, "id", False, BASE)
    assert f'if /i "%AGENTTALK_PYTHON%"=="{LAUNCHER}" if exist "{BASE}" set "AGENTTALK_START={BASE}"' in shim
    assert f'if /i "%AGENTTALK_PYTHON%"=="{LAUNCHER}" if exist "{BASE}" set "__PYVENV_LAUNCHER__={LAUNCHER}"' in shim
    assert sup._baked_python_pin(shim.encode("utf-8")) == LAUNCHER, "the recorded Python stays the starter"
    lines = shim.split("\r\n")
    run = lines.index('"%AGENTTALK_START%" -I -m agenttalk %*')
    clear = lines.index('set "__PYVENV_LAUNCHER__="')
    diagnostic = next(i for i, line in enumerate(lines) if '-c "import agenttalk"' in line)
    assert run < clear < diagnostic, "cleared right after the one start, before the diagnostic start"


@WINDOWS
def test_scripts_made_before_the_real_python_moved_are_refused_until_refreshed(tmp_path) -> None:
    # Only a move is recognised: the scripts name the path of the real Python, so an update of Python in the
    # same folder renders the same scripts and is not reported (the program at that path is started).
    starter, base = _venv(tmp_path, "home = {base}\n")
    root = tmp_path / "proj"
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--agents", "lead,dev", "--no-packs"]) == 0
    store = Store(root)
    (store.dir / "supervisor.json").write_text('{"agents": {"lead": {"cli": "claude"}}}', encoding="utf-8")
    sup.init(store, python_exe=str(starter), source_checkout=False)
    assert f"$AgenttalkBasePython = '{base / 'python.exe'}'" in (store.dir / "supervisor.ps1").read_text("utf-8")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "python.exe").write_bytes(b"")
    for change in ("moved to another folder", "gone"):
        if change == "moved to another folder":
            (tmp_path / "venv" / "pyvenv.cfg").write_text(f"home = {elsewhere}\n", encoding="utf-8")
        else:
            (elsewhere / "python.exe").unlink()
        with pytest.raises(sup.ArtifactValidationError, match="refresh-scripts") as refused:
            sup.validate_artifact_bundle(store, boundary="supervisor")
        assert "rendered content differs" in str(refused.value), change
        sup.refresh_artifacts(store, python_exe=str(starter), source_checkout=False)
        assert sup.validate_artifact_bundle(store, boundary="supervisor")["ok"], change
    assert "$AgenttalkBasePython = ''" in (store.dir / "supervisor.ps1").read_text("utf-8"), "today's way"


# ---- the supervisor claim stays strict ----------------------------------------------------------------------


def _obs(pid: int, parent: int, path: str, ticks: int) -> lifecycle.ProcessObservation:
    identity = psh.NativeFileIdentity("win32-file-id-v1", path, "aabbccdd", format(abs(hash(path)), "x"), 1, 2)
    return lifecycle.ProcessObservation(
        pid=pid,
        parent_pid=parent,
        path=path,
        creation_token="2027-01-02T10:00:00.000000Z",
        creation_ticks=ticks,
        identity=identity,
        handle=0,
    )


def _refusal_of_a_starter_between_cmd_and_python() -> str:
    chain = [_obs(400, 300, BASE, 40), _obs(300, 200, LAUNCHER, 30), _obs(200, 100, CMD, 20)]
    by_pid = {obs.pid: obs for obs in chain}
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(lifecycle, "os", types.SimpleNamespace(name="nt", getpid=lambda: 400))
        patch.setattr(lifecycle, "_process_parent_map", lambda: {o.pid: o.parent_pid for o in chain})
        patch.setattr(lifecycle, "_open_process_observation", lambda pid, parents=None: by_pid[pid])
        with pytest.raises(lifecycle.SupervisorLifecycleError, match="unsupported") as refused:
            lifecycle._validate_ancestry(_obs(100, 1, PWSH, 10))
    return str(refused.value)


def test_a_starter_between_cmd_and_python_is_still_refused_and_says_what_to_do() -> None:
    assert "supervise --select-pwsh" in _refusal_of_a_starter_between_cmd_and_python()


def test_an_identity_read_that_fails_gives_the_ordinary_refusal(tmp_path, monkeypatch, capsys) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    assert cli.main(["--root", str(root), "init", "--agents", "lead,dev", "--no-packs"]) == 0

    def unreadable(*_args, **_kwargs):
        raise psh.PowerShellHostError("cannot read the file identity of the process image")

    monkeypatch.setattr(lifecycle, "claim_powershell_supervisor", unreadable)
    rc = cli.main(["--root", str(root), "supervise", "--claim-instance", "--pid", "123", "--pid-start", "x"])
    assert rc == 3
    assert "agenttalk supervise --claim-instance: cannot read the file identity" in capsys.readouterr().err


# ---- a real fresh venv (the variable is not publicly documented) -------------------------------------------


def _fresh_venv(tmp_path: Path) -> tuple[Path, str]:
    base = getattr(sys, "_base_executable", sys.executable)
    venv = tmp_path / "venv"
    subprocess.run([base, "-I", "-m", "venv", "--without-pip", str(venv)], check=True, timeout=120)  # nosec B603
    site = next((venv / "Lib").glob("site-packages"))
    (site / "agenttalk-src.pth").write_text(str(SRC) + "\n", encoding="utf-8")
    # A .pth line that starts with "import" runs when Python reads this venv's site-packages: proof of the venv.
    (site / "zz-1436-probe.pth").write_text(f"import sys; sys.stderr.write({MARK!r})\n", encoding="utf-8")
    return venv / "Scripts" / "python.exe", base


def _clean_env(tmp_path: Path) -> dict[str, str]:
    keep = ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    env.update(
        PATH=os.path.dirname(os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe")),
        TEMP=str(tmp_path),
        TMP=str(tmp_path),
        TRIAL_FAKE_SECRET="not-a-real-secret-1436",
    )
    return env


_PROBE = (
    "import os, subprocess, sys\n"
    "print('in-venv', sys.prefix != sys.base_prefix)\n"
    "print('parent', os.getppid())\n"
    "print('exe', sys.executable)\n"
    "child = subprocess.run([os.environ['COMSPEC'], '/c', 'if defined __PYVENV_LAUNCHER__ (echo yes) else (echo no)'],"
    " capture_output=True, text=True).stdout.strip()\n"
    "print('child-sees-variable', child)\n"
)


@WINDOWS
def test_real_python_with_the_variable_runs_in_a_fresh_venv_without_a_second_process(tmp_path: Path) -> None:
    starter, base = _fresh_venv(tmp_path)
    env = _clean_env(tmp_path) | {"__PYVENV_LAUNCHER__": str(starter)}
    done = subprocess.run([base, "-I", "-c", _PROBE], env=env, capture_output=True, text=True, timeout=120)  # nosec
    facts = dict(line.split(" ", 1) for line in done.stdout.splitlines())
    assert facts["in-venv"] == "True", done.stdout + done.stderr
    assert facts["parent"] == str(os.getpid()), "no starter between the caller and the real Python"
    assert os.path.normcase(facts["exe"]) == os.path.normcase(str(starter)), "sys.executable is the recorded Python"
    assert facts["child-sees-variable"] == "no", "the variable never reaches another program"


@WINDOWS
def test_generated_shim_of_a_fresh_venv_runs_agenttalk_through_the_real_python(tmp_path: Path) -> None:
    starter, base = _fresh_venv(tmp_path)
    shim = tmp_path / "agenttalk.cmd"
    make = (
        "import sys; from pathlib import Path; from agenttalk import supervisor as sup\n"
        "base = sup.venv_base_python(sys.executable)\n"
        "assert base, 'a fresh venv starter must map to its real Python'\n"
        "Path(sys.argv[1]).write_text(sup.agenttalk_shim(sys.executable, 'id', False, base), newline='')\n"
    )
    subprocess.run([str(starter), "-I", "-c", make, str(shim)], check=True, timeout=120)  # nosec B603
    # The answer depends only on the starter and its venv, not on which Python asks.
    made = shim.read_bytes().decode("utf-8")
    assert made == sup.agenttalk_shim(str(starter), "id", False, sup.venv_base_python(str(starter)))
    # Control: the real Python alone (no variable) does not read this venv's site-packages.
    alone = subprocess.run(
        [base, "-I", "-c", "pass"],
        env=_clean_env(tmp_path),  # nosec B603
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert MARK not in alone.stderr
    ran = subprocess.run(
        [os.environ["COMSPEC"], "/c", str(shim), "--version"],
        env=_clean_env(tmp_path),  # nosec
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert __version__ in ran.stdout, ran.stdout + ran.stderr
    assert MARK in ran.stderr, "agenttalk ran inside the fresh venv"


@WINDOWS
def test_a_shim_whose_recorded_real_python_is_gone_takes_the_starter(tmp_path: Path) -> None:
    starter, _base = _fresh_venv(tmp_path)
    shim = tmp_path / "agenttalk.cmd"
    shim.write_bytes(sup.agenttalk_shim(str(starter), "id", False, str(tmp_path / "moved" / "python.exe")).encode())
    ran = subprocess.run(
        [os.environ["COMSPEC"], "/c", str(shim), "--version"],
        env=_clean_env(tmp_path),  # nosec
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert __version__ in ran.stdout and MARK in ran.stderr, "today's way: the starter runs agenttalk in the venv"
    # The environment itself can no longer find its Python either: its own starter says so, and agenttalk never runs.
    (starter.parent.parent / "pyvenv.cfg").write_text(f"home = {tmp_path / 'moved'}\n", encoding="utf-8")
    broken = subprocess.run(
        [os.environ["COMSPEC"], "/c", str(shim), "--version"],
        env=_clean_env(tmp_path),  # nosec
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert broken.returncode != 0 and __version__ not in broken.stdout
    assert str(tmp_path / "moved") in broken.stderr, "the starter names the Python it cannot find"


# ---- each agent start -------------------------------------------------------------------------------------


def _start_wrapper_function() -> str:
    template = sup.PS_TEMPLATE
    start = template.index("function Start-WrapperProcess([hashtable]$startArgs) {")
    return template[start : template.index("function Start-WrapperProcessDirect(", start)]


@WINDOWS
@pytest.mark.skipif(shutil.which("pwsh") is None, reason="needs PowerShell 7")
@pytest.mark.parametrize(
    ("base", "file", "expected_file", "expected_variable", "outcome"),
    [
        (BASE, LAUNCHER, BASE, LAUNCHER, "started"),
        (BASE, LAUNCHER, BASE, LAUNCHER, "failed"),
        (BASE, r"C:\Tools\codex.exe", r"C:\Tools\codex.exe", "", "started"),
        ("", LAUNCHER, LAUNCHER, "", "started"),
    ],
    ids=[
        "recorded starter: real Python",
        "recorded starter, the start fails: still cleared",
        "another program: as it is",
        "no starter known: as it is",
    ],
)
def test_agent_start_uses_the_real_python_only_for_the_recorded_starter(
    tmp_path: Path,
    base: str,
    file: str,
    expected_file: str,
    expected_variable: str,
    outcome: str,
) -> None:
    out = tmp_path / "seen.txt"
    script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            f"$AgenttalkPython = '{LAUNCHER}'",
            f"$AgenttalkBasePython = '{base}'",
            "function Start-WrapperProcessDirect([hashtable]$startArgs) {",
            "  $script:seen = '{0}|{1}' -f $startArgs.FilePath, $env:__PYVENV_LAUNCHER__",
            f"  if ('{outcome}' -eq 'failed') {{ throw 'the start failed' }}",
            "  return 'started'",
            "}",
            _start_wrapper_function(),
            f"$result = try {{ Start-WrapperProcess @{{ FilePath = '{file}' }} }} catch {{ [string]$_ }}",
            "$after = if (Test-Path Env:__PYVENV_LAUNCHER__) { 'left' } else { 'gone' }",
            f"Set-Content -LiteralPath '{out}' -Value ('{{0}}|{{1}}|{{2}}' -f $script:seen, $result, $after)",
        ]
    )
    path = tmp_path / "start.ps1"
    path.write_text(script, encoding="utf-8-sig")
    done = subprocess.run(
        [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-File", str(path)],  # nosec B603
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    result = "the start failed" if outcome == "failed" else "started"
    assert out.read_text(encoding="utf-8-sig").strip() == f"{expected_file}|{expected_variable}|{result}|gone"
