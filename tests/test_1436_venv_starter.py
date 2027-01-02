"""#1436: the supervisor claim accepts the starter (launcher) of the venv agenttalk runs in, and nothing else.

On Windows a venv's ``Scripts\\python.exe`` is a small launcher that starts the base interpreter as a
second process, so the README's venv puts one extra process between PowerShell (or its cmd.exe hop)
and the Python that claims the supervisor instance.
"""

from __future__ import annotations

import os
import subprocess  # nosec B404 - runs only a fresh venv's own python.exe with an argument list
import sys
import types
from pathlib import Path

import pytest

from agenttalk import powershell_host as psh
from agenttalk import supervisor_lifecycle as lifecycle

PWSH = r"C:\Program Files\PowerShell\7\pwsh.exe"
CMD = r"C:\Windows\System32\cmd.exe"
LAUNCHER = r"C:\proj\.venv\Scripts\python.exe"
BASE = r"C:\Python314\python.exe"
OTHER = r"C:\Tools\runner.exe"
SRC = Path(__file__).resolve().parents[1] / "src"


def _identity(path: str) -> psh.NativeFileIdentity:
    return psh.NativeFileIdentity("win32-file-id-v1", path, "aabbccdd", format(abs(hash(path)), "x"), 1, 2)


def _obs(pid: int, parent: int, path: str, ticks: int) -> lifecycle.ProcessObservation:
    return lifecycle.ProcessObservation(
        pid=pid,
        parent_pid=parent,
        path=path,
        creation_token="2027-01-02T10:00:00.000000Z",
        creation_ticks=ticks,
        identity=_identity(path),
        handle=0,
    )


def _patch(
    monkeypatch,
    chain: list[lifecycle.ProcessObservation],
    *,
    venv: bool = True,
    executable: str = LAUNCHER,
    base: str = BASE,
) -> None:
    by_pid = {obs.pid: obs for obs in chain}
    monkeypatch.setattr(lifecycle, "os", types.SimpleNamespace(name="nt", getpid=lambda: chain[0].pid))
    monkeypatch.setattr(lifecycle, "_process_parent_map", lambda: {o.pid: o.parent_pid for o in chain})
    monkeypatch.setattr(lifecycle, "_open_process_observation", lambda pid, parents=None: by_pid[pid])
    monkeypatch.setattr(psh, "native_file_identity", _identity)
    monkeypatch.setattr(
        lifecycle,
        "sys",
        types.SimpleNamespace(
            prefix=r"C:\proj\.venv" if venv else r"C:\Python314",
            base_prefix=r"C:\Python314",
            executable=executable,
            _base_executable=base,
        ),
        raising=False,
    )


def test_own_venv_launcher_between_cmd_and_python_is_accepted(monkeypatch):
    host = _obs(100, 1, PWSH, 10)
    chain = [_obs(400, 300, BASE, 40), _obs(300, 200, LAUNCHER, 30), _obs(200, 100, CMD, 20)]
    _patch(monkeypatch, chain)
    assert lifecycle._validate_ancestry(host) == tuple(chain)


def test_own_venv_launcher_started_by_powershell_itself_is_accepted(monkeypatch):
    host = _obs(100, 1, PWSH, 10)
    chain = [_obs(400, 300, BASE, 40), _obs(300, 100, LAUNCHER, 30)]
    _patch(monkeypatch, chain)
    assert lifecycle._validate_ancestry(host) == tuple(chain)


@pytest.mark.parametrize(
    ("case", "chain", "options"),
    [
        ("another program in between", [(400, 300, BASE, 40), (300, 200, OTHER, 30), (200, 100, CMD, 20)], {}),
        (
            "a second python.exe from the same base install",
            [(400, 300, BASE, 40), (300, 100, BASE, 30)],
            {"venv": False, "executable": BASE},
        ),
        ("a launcher that is not this venv's", [(400, 300, BASE, 40), (300, 100, r"C:\x\Scripts\python.exe", 30)], {}),
        (
            "this process is not the base interpreter",
            [(400, 300, r"C:\x\python.exe", 40), (300, 100, LAUNCHER, 30)],
            {},
        ),
        ("the launcher started after this process", [(400, 300, BASE, 30), (300, 100, LAUNCHER, 40)], {}),
        (
            "a program between PowerShell and the launcher",
            [(400, 300, BASE, 40), (300, 200, LAUNCHER, 30), (200, 100, OTHER, 20)],
            {},
        ),
        (
            "a venv whose launcher file is the interpreter itself",
            [(400, 300, BASE, 40), (300, 100, BASE, 30)],
            {"executable": BASE},
        ),
        ("two launcher hops", [(400, 300, BASE, 40), (300, 200, LAUNCHER, 30), (200, 100, LAUNCHER, 20)], {}),
    ],
)
def test_anything_else_in_between_stays_refused_and_says_what_to_do(monkeypatch, case, chain, options):
    _patch(monkeypatch, [_obs(*row) for row in chain], **options)
    with pytest.raises(lifecycle.SupervisorLifecycleError, match="unsupported") as refused:
        lifecycle._validate_ancestry(_obs(100, 1, PWSH, 10))
    assert "supervise --select-pwsh" in str(refused.value), case


def _fresh_venv(tmp_path: Path) -> Path:
    base = getattr(sys, "_base_executable", sys.executable)
    venv = tmp_path / "venv"
    subprocess.run([base, "-I", "-m", "venv", "--without-pip", str(venv)], check=True, timeout=120)  # nosec B603
    site = next((venv / "Lib").glob("site-packages"))
    (site / "agenttalk-src.pth").write_text(str(SRC) + "\n", encoding="utf-8")
    return venv / "Scripts" / "python.exe"


_CHILD = (
    "import os, sys\n"
    "from agenttalk import supervisor_lifecycle as lc\n"
    "host = lc._open_process_observation(int(sys.argv[1]))\n"
    "try:\n"
    "    lc._validate_ancestry(host)\n"
    "    print('accepted')\n"
    "except lc.SupervisorLifecycleError as exc:\n"
    "    print('refused:', exc)\n"
)


@pytest.mark.skipif(sys.platform != "win32", reason="only a Windows venv's python.exe is a separate launcher")
def test_real_starter_of_a_fresh_venv(tmp_path: Path) -> None:
    launcher = _fresh_venv(tmp_path)
    direct = subprocess.run(  # nosec B603
        [str(launcher), "-I", "-c", _CHILD, str(os.getpid())],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert direct.stdout.strip() == "accepted", direct.stdout + direct.stderr
    # Another program in between: this test's Python starts a second Python, which runs the launcher.
    hop = "import subprocess, sys; sys.exit(subprocess.run(sys.argv[1:]).returncode)"
    base = getattr(sys, "_base_executable", sys.executable)
    nested = subprocess.run(  # nosec B603
        [base, "-I", "-c", hop, str(launcher), "-I", "-c", _CHILD, str(os.getpid())],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert nested.stdout.strip().startswith("refused:"), nested.stdout + nested.stderr
    assert "unsupported" in nested.stdout
