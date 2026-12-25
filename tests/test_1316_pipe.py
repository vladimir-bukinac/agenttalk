"""Pipeline success cannot prove a bus write succeeded."""

import json

import pytest

from agenttalk.wrapper import run, session
from test_1257_refused_send_checked_seat import _store


@pytest.mark.parametrize("command", [
    "agenttalk reply --to-request missing -m Done | tail -1",
    "cd /project && agenttalk reply --to-request missing -m Done | tail -1",
    ["bash", "-lc", "agenttalk reply --to-request missing -m Done | tail -1"],
    "pwsh -Command 'agenttalk reply --to-request missing -m Done | Select-Object -Last 1'",
    "agenttalk status | agenttalk reply --to-request missing -m Done",
    "printf hello | agenttalk reply --to-request missing -m Done",
])
def test_zero_exit_from_pipe_is_uncertain(command):
    result = run.classify_bus_execution(command, "", 0)
    assert result["kind"] == run.BUS_KIND_UNKNOWN_FAILURE
    assert result.get("refusal") is None


@pytest.mark.parametrize("command", [
    "echo 'agenttalk reply --to-request missing' | tail -1",
    "cat old.log | grep 'agenttalk reply'",
    "agenttalk reply --to-request q -m 'hello | world'",
    "agenttalk reply --to-request q -m Done 2>&1",
    "agenttalk status | grep 'agenttalk reply'",
    ["agenttalk", "reply", "--to-request", "q", "-m", "|"],
])
def test_output_and_quoted_pipes_are_not_uncertain(command):
    result = run.classify_bus_execution(command, "agenttalk reply: failed | tail", 0)
    assert result["kind"] == run.BUS_KIND_OK_OR_NO_SIGNAL


def test_successful_pipeline_still_marks_turn_uncertain(tmp_path):
    command = "agenttalk reply --to-request missing -m Done | tail -1"
    stream = [json.dumps(event) for event in [
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "command_execution", "command": command,
         "status": "completed", "exit_code": 0, "aggregated_output": ""}},
        {"type": "turn.completed"},
    ]]
    drive = run.make_drive(_store(tmp_path), "beta", "codex", session.SessionState(cli="codex"), ["codex"],
                           spawn=lambda *_: stream, clock=lambda: 0.0, render=False, heartbeat=lambda: None)
    outcome = drive({"from": "alpha", "kind": "message", "body": "x"})
    assert not outcome.ok and outcome.bus_action_attempted and outcome.bus_action_infra
