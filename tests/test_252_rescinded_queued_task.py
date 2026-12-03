"""#252: a wrapped seat must never hand a task to its assistant once the requester has rescinded it.

Real `agenttalk wrap --loop` processes with a stand-in assistant (no model call). The stand-in records the request id
of every task the wrapper hands it. Waits are bounded waits for a file or a bus state, never a fixed sleep."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from agenttalk.store import Store

STAND_IN = Path(__file__).parent / "support" / "stand_in_252.py"
SRC = Path(__file__).parents[1] / "src"


def _env(tmp_path: Path) -> dict:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(SRC) + os.pathsep + env.get("PYTHONPATH", "")
    env["PROBE_252_LOG"] = str(tmp_path / "handed.log")
    env["PROBE_252_GO"] = str(tmp_path / "go")
    for name in ("AGENTTALK_SELF", "AGENTTALK_ROOT"):
        env.pop(name, None)
    return env


def _at(root: Path, env: dict, *argv: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "agenttalk", "--root", str(root), *argv],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )


def _team(tmp_path: Path, env: dict) -> Path:
    root = tmp_path / "team"
    root.mkdir()
    Store(root).init(["lead", "beta"])
    roster = _at(root, env, "roster", "set-role", "lead", "lead")
    assert roster.returncode == 0
    return root


def _task(root: Path, env: dict, body: str, *, before_start: bool = False) -> str:
    # `task` refuses a seat that has not started unless --force queues it for when it starts.
    sent = _at(root, env, "task", "--from", "lead", "--to", "beta", *(["--force"] if before_start else []), "-m", body)
    assert sent.returncode == 0, sent.stderr
    found = [m for m in Store(root).messages_for("beta") if m.kind == "task" and m.body == body]
    assert len(found) == 1
    return found[0].meta["request_id"]


def _handed(env: dict) -> list[str]:
    log = Path(env["PROBE_252_LOG"])
    return log.read_text(encoding="utf-8").split() if log.exists() else []


def _wait(condition, seconds: float = 90.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.2)
    return condition()


def _start_wrapper(root: Path, env: dict, tmp_path: Path) -> subprocess.Popen:
    out = open(tmp_path / "wrapper.out.log", "w", encoding="utf-8")  # noqa: SIM115 - closed with the process
    err = open(tmp_path / "wrapper.err.log", "w", encoding="utf-8")  # noqa: SIM115
    return subprocess.Popen(  # noqa: S603
        [
            sys.executable,
            "-m",
            "agenttalk",
            "--root",
            str(root),
            "wrap",
            "--for",
            "beta",
            "--cli",
            "claude",
            "--loop",
            "--",
            sys.executable,
            str(STAND_IN),
        ],
        env=env,
        stdout=out,
        stderr=err,
        cwd=root,
    )


def _stop_wrapper(root: Path, env: dict, proc: subprocess.Popen) -> None:
    Path(env["PROBE_252_GO"]).touch()
    if proc.poll() is None:
        _at(root, env, "release", "--from", "lead", "--to", "beta", "--relay-human", "-m", "test finished")
        try:
            proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()  # this test's own child only
            proc.wait(timeout=30)


def _report(root: Path, env: dict, rid: str) -> dict:
    threads = _at(root, env, "threads", "--for", "lead", "--json")
    rows = json.loads(threads.stdout) if threads.returncode == 0 and threads.stdout.strip() else threads.stderr
    check = _at(root, env, "check", "--for", "beta", "--to-request", rid)
    return {"threads": rows, "check_exit": check.returncode, "check_out": check.stdout.strip()}


def test_252_a_task_rescinded_while_the_seat_works_on_another_is_never_handed_over(tmp_path: Path) -> None:
    env = _env(tmp_path)
    root = _team(tmp_path, env)
    first = _task(root, env, "first task HOLD-UNTIL-GO", before_start=True)
    proc = _start_wrapper(root, env, tmp_path)
    try:
        reached_first = _wait(lambda: first in _handed(env))
        assert reached_first, "the first task never reached the assistant"
        second = _task(root, env, "second task, to be rescinded")
        rescind = _at(root, env, "rescind", "--from", "lead", "--to-request", second, "-m", "called off")
        assert rescind.returncode == 0, rescind.stderr
        Path(env["PROBE_252_GO"]).touch()  # let the first turn finish
        marker = _task(root, env, "marker task after the rescind")
        reached_marker = _wait(lambda: marker in _handed(env))
        assert reached_marker, "the wrapper never reached the marker task"
        report = _report(root, env, second)
        print(
            json.dumps(
                {
                    "case": "mid-turn",
                    "first": first,
                    "second": second,
                    "marker": marker,
                    "handed": _handed(env),
                    **report,
                },
                indent=1,
            )
        )
        handed = _handed(env)
        assert second not in handed, "#252: the rescinded task was handed to the assistant"
    finally:
        _stop_wrapper(root, env, proc)


def test_252_a_task_rescinded_before_the_seat_starts_is_never_handed_over(tmp_path: Path) -> None:
    env = _env(tmp_path)
    root = _team(tmp_path, env)
    early = _task(root, env, "task rescinded before the seat starts", before_start=True)
    rescind = _at(root, env, "rescind", "--from", "lead", "--to-request", early, "-m", "called off")
    assert rescind.returncode == 0, rescind.stderr
    marker = _task(root, env, "marker task", before_start=True)
    proc = _start_wrapper(root, env, tmp_path)
    try:
        reached_marker = _wait(lambda: marker in _handed(env))
        assert reached_marker, "the wrapper never reached the marker task"
        report = _report(root, env, early)
        print(
            json.dumps(
                {"case": "before-start", "rescinded": early, "marker": marker, "handed": _handed(env), **report},
                indent=1,
            )
        )
        handed = _handed(env)
        assert early not in handed, "#252: the rescinded task was handed to the assistant"
    finally:
        _stop_wrapper(root, env, proc)
