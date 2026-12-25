"""A failed compound command may have attempted a bus write, never a proven refusal."""

import json

import pytest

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
