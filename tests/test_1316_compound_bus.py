"""A failed compound command may have attempted a bus write, never a proven refusal."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agenttalk import cli
from agenttalk.wrapper import loop, run, session
from test_1257_refused_send_checked_seat import _question, _store


REFUSAL = "agenttalk reply: --to-request missing: no validated message addressed to beta "


@pytest.mark.parametrize("command", [
    "cd /project && agenttalk reply --to-request missing -m Done",
    "export X=y; agenttalk reply --to-request missing -m Done",
    "X=y; agenttalk send --to alpha -m Done",
    ["bash", "-lc", "cd /project && agenttalk reply --to-request missing -m Done"],
    "sh -c 'cd /project && agenttalk reply --to-request missing -m Done'",
    "cd /project && python -I -m agenttalk reply --to-request missing -m Done",
    "cd /project && agenttalk reply --to-request missing -m '&&'",
    "cd /project && agenttalk reply --to-request missing -m 'literal $(5)'",
    "cd /project && agenttalk reply --to-request missing -m 'use `notes`'",
    "X=y agenttalk reply --to-request missing -m Done",
    "X='hello world' agenttalk reply --to-request missing -m Done",
    "env X=y agenttalk reply --to-request missing -m Done",
    ["env", "X=y", "agenttalk", "reply", "--to-request", "missing", "-m", "Done"],
    "cd /project\nagenttalk reply --to-request missing -m Done",
    "pwsh -Command 'cd C:/project; & $env:AGENTTALK_PY -m agenttalk reply --to-request missing -m Done'",
    "pwsh -Command '$env:X=y; & $env:AGENTTALK_PY -m agenttalk reply --to-request missing -m Done'",
])
def test_compound_failed_write_is_uncertain_not_a_proven_refusal(command):
    result = run.classify_bus_execution(command, REFUSAL, 2)
    assert result["kind"] == run.BUS_KIND_UNKNOWN_FAILURE
    assert result["refusal"] is None
    assert run._is_one_agenttalk_call(command) is not True


@pytest.mark.parametrize("status", [1, 2, 3, "failed"])
def test_compound_failures_of_unknown_origin_remain_uncertain(status):
    result = run.classify_bus_execution("cd /project && agenttalk reply --to-request missing -m Done", REFUSAL, status)
    assert result["kind"] == run.BUS_KIND_UNKNOWN_FAILURE and result["refusal"] is None


def test_successful_compound_command_has_no_failure():
    result = run.classify_bus_execution("cd /project && agenttalk reply --to-request q -m Done", "ok", 0)
    assert result["subtype"] == "no_failed_execution_signal"


@pytest.mark.parametrize("command", [
    "cat old.log",
    "cat old.log | grep agenttalk",
    "echo 'cd /project && agenttalk reply --to-request missing'",
    "echo hello # ; agenttalk reply --to-request missing",
    "echo '&&' agenttalk reply --to-request missing",
    r"echo \; agenttalk reply --to-request missing",
    "printf 'agenttalk reply' > output.txt",
    ["echo", "agenttalk", "reply"],
    "cat <<EOF\n; agenttalk reply --to-request missing\nEOF",
    "echo $(printf '%s' '; agenttalk reply --to-request missing')",
    "printf x > agenttalk",
])
def test_words_in_output_or_non_commands_do_not_count(command):
    assert run.classify_bus_execution(command, REFUSAL, 2)["subtype"] == "out_of_scope"


def test_terminal_text_containing_a_compound_command_is_not_a_tool_call():
    text = "Access is denied while running cd /project && agenttalk reply --to-request missing -m Done"
    assert run._terminal_config_blocked_summary(text) is None


def test_failed_compound_write_makes_the_turn_fail(tmp_path):
    command = "cd /project && agenttalk reply --to-request missing -m Done"
    stream = [
        json.dumps({"type": "turn.started"}),
        json.dumps({"type": "item.completed", "item": {"type": "command_execution", "command": command,
                    "status": "failed", "exit_code": 2, "aggregated_output": REFUSAL}}),
        json.dumps({"type": "turn.completed"}),
    ]
    drive = run.make_drive(_store(tmp_path), "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=lambda *_args: stream, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    outcome = drive({"from": "alpha", "kind": "message", "body": "x"})
    assert not outcome.ok and outcome.bus_action_attempted and outcome.bus_action_infra
    assert outcome.bus_refusal is None


def test_compound_failure_gets_a_second_turn(tmp_path):
    store, prompts = _store(tmp_path), []
    _question(store)
    def spawn(_argv, stdin):
        prompts.append(stdin)
        commands = [] if len(prompts) > 1 else [{"type": "item.completed", "item": {
            "type": "command_execution", "command": "cd /project && agenttalk reply --to-request missing -m Done",
            "status": "failed", "exit_code": 2, "aggregated_output": REFUSAL}}]
        return [json.dumps(event) for event in [{"type": "turn.started"}, *commands, {"type": "turn.completed"}]]
    drive = run.make_drive(store, "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=spawn, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    loop.run_loop(store, "beta", drive, clock=lambda: 0.0, sleep=lambda _: None, max_polls=4, max_turns=1)
    assert len(prompts) == 2


@pytest.mark.skipif(sys.platform != "win32", reason="uses PowerShell 7")
def test_wrap_cd_send_quoting_refusal_sends_once(tmp_path, monkeypatch):
    store = _store(tmp_path)
    store.send(sender="alpha", recipient="beta", body="do work")
    make_drive, run_loop = run.make_drive, loop.run_loop
    attempts = []
    body = "agenttalk send: empty body (use -m TEXT"
    python = Path(sys.executable).as_posix()
    root = tmp_path.as_posix()
    command = f"cd . && & '{python}' -m agenttalk --root '{root}' send --from beta --to alpha -m '{body}'"

    def spawn(_argv, _stdin):
        attempts.append(command)
        keys = ("SystemRoot", "WINDIR", "PATH", "TEMP", "TMP", "USERPROFILE", "PYTHONPATH", "PATHEXT", "COMSPEC")
        env = {key: os.environ[key] for key in keys}
        env["PROBE_SECRET"] = "made-up-secret"
        result = subprocess.run([r"C:\Program Files\PowerShell\7\pwsh.exe", "-NoProfile", "-Command", command],
                                cwd=tmp_path, env=env, capture_output=True, text=True,
                                creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS, timeout=30)
        assert result.returncode == 0, result.stderr
        return [json.dumps(event) for event in [
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "command_execution", "command": command,
             "status": "completed", "exit_code": 0, "aggregated_output": result.stdout + result.stderr}},
            {"type": "turn.completed"},
        ]]

    def drive(*args, **kwargs):
        kwargs.update(runtime_writer=None, spawn=spawn)
        return make_drive(*args, **kwargs)

    def bounded_loop(*args, **kwargs):
        kwargs.update(max_polls=4, max_turns=1, sleep=lambda _: None)
        return run_loop(*args, **kwargs)

    monkeypatch.setattr(run, "preflight_launch_runtime", lambda argv, *a, **k: run.LaunchPreflightResult(argv, None))
    monkeypatch.setattr(run, "select_runtime_mode", lambda *a, **k: "source")
    monkeypatch.setattr(run, "make_drive", drive)
    monkeypatch.setattr(loop, "run_loop", bounded_loop)
    result = cli.main(["--root", str(tmp_path), "wrap", "--for", "beta", "--cli", "codex",
                       "--loop", "--no-render", "--", "codex"])
    messages = [m for m in store.messages_for("alpha") if m.sender == "beta"]
    assert result == 0 and len(attempts) == 1 and [m.body for m in messages] == [body]
