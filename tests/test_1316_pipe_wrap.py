"""A successful piped bus write is performed once by the real wrapper."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agenttalk import cli
from agenttalk.wrapper import loop, run
from test_1257_refused_send_checked_seat import _store


@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows PowerShell pipeline")
@pytest.mark.parametrize("kind", ["send-output", "send-input", "escalate-output"])
def test_wrap_piped_success_sends_exactly_once(tmp_path, monkeypatch, kind):
    store = _store(tmp_path)
    store.send(sender="alpha", recipient="beta", body="do work")
    actual_make_drive, actual_run_loop = run.make_drive, loop.run_loop
    attempts = []
    python = Path(sys.executable).as_posix()
    root = tmp_path.as_posix()
    prefix = f"& {python} -m agenttalk --root {root}"
    if kind == "send-input":
        script = f"Write-Output seen | {prefix} send --from beta --to alpha --file -"
    elif kind == "send-output":
        script = f"{prefix} send --from beta --to alpha -m sent | Select-Object -Last 1"
    else:
        script = f"{prefix} escalate --from beta -m question | Select-Object -Last 1"
    command = f'pwsh -Command "{script}"'

    def spawn(_argv, _stdin):
        attempts.append(command)
        names = ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "PYTHONPATH")
        env = {key: os.environ[key] for key in names}
        env["PROBE_SECRET"] = "made-up-secret"
        env["PATHEXT"] = ".COM;.EXE;.BAT;.CMD"
        result = subprocess.run([r"C:\Program Files\PowerShell\7\pwsh.exe", "-NoProfile", "-Command", script],
                                cwd=tmp_path, env=env, capture_output=True, text=True,
                                creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS, timeout=30)
        assert result.returncode == 0, result.stderr
        return [json.dumps(event) for event in [
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "command_execution", "command": command,
             "status": "completed", "exit_code": 0, "aggregated_output": result.stdout + result.stderr}},
            {"type": "turn.completed"},
        ]]

    def make_drive(*args, **kwargs):
        kwargs["runtime_writer"] = None
        kwargs["spawn"] = spawn
        return actual_make_drive(*args, **kwargs)

    def bounded_loop(*args, **kwargs):
        kwargs.update(max_polls=4, max_turns=1, sleep=lambda _: None)
        return actual_run_loop(*args, **kwargs)

    monkeypatch.setattr(run, "preflight_launch_runtime", lambda argv, *a, **k: run.LaunchPreflightResult(argv, None))
    monkeypatch.setattr(run, "select_runtime_mode", lambda *a, **k: "source")
    monkeypatch.setattr(run, "make_drive", make_drive)
    monkeypatch.setattr(loop, "run_loop", bounded_loop)
    result_code = cli.main(["--root", str(tmp_path), "wrap", "--for", "beta", "--cli", "codex",
                     "--loop", "--no-render", "--", "codex"])
    recipient = "lead" if kind == "escalate-output" else "alpha"
    messages = [m for m in store.messages_for(recipient) if m.sender == "beta"]
    assert len(attempts) == 1 and len(messages) == 1, (result_code, len(attempts), len(messages))
    assert result_code == 0
    if kind == "escalate-output":
        assert messages[0].kind == "question" and messages[0].body == "question"
    else:
        assert messages[0].body.strip() == ("seen" if kind == "send-input" else "sent")




@pytest.mark.skipif(sys.platform != "win32", reason="uses the Windows PowerShell pipeline")
def test_real_refusal_with_successful_pipeline_is_uncertain(tmp_path):
    _store(tmp_path)
    python = Path(sys.executable).as_posix()
    root = tmp_path.as_posix()
    script = (f"& {python} -m agenttalk --root {root} send --from beta --to missing -m sent "
              "| Select-Object -Last 1; exit 0")
    env = {key: os.environ[key] for key in ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "PYTHONPATH")}
    env.update(PATHEXT=".COM;.EXE;.BAT;.CMD", PROBE_SECRET="made-up-secret")
    result = subprocess.run([r"C:\Program Files\PowerShell\7\pwsh.exe", "-NoProfile", "-Command", script],
                            cwd=tmp_path, env=env, capture_output=True, text=True,
                            creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS, timeout=30)
    assert result.returncode == 0 and "agenttalk:" in result.stderr
    classified = run.classify_bus_execution(
        f'pwsh -Command "{script}"', result.stdout + result.stderr, result.returncode)
    assert classified["kind"] == run.BUS_KIND_UNKNOWN_FAILURE and classified.get("refusal") is None

