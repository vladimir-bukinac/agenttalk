"""#1322: an agent whose answers are checked must not be reported as "delivery failed" when its answer arrived.

Part 1 of the issue, on the real wrapper loop and the real commit gate with an invented store. The stand-in agent runs
the real CLI in process, as a model's shell command would, and answers by typing `reply --to-request` itself instead of
the command the turn gave it (the pattern of tests/test_1257_refused_send_checked_seat.py). Part 2 (no instructions
for an id that is not safe in a command) is the Codex developer's trial, kept below.
"""

from __future__ import annotations

import contextlib
import io
import os
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop, run
from agenttalk.wrapper.obligations import DETECTION_GRADE, DetectionCommitGate, PolicySnapshot
from agenttalk.wrapper.prompt import assemble_turn_prompt

ANSWER = "399"


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    s = Store(tmp_path)
    s.init(["alpha", "beta", "lead"])
    s.set_operator_facing("lead")
    return s


def _gate(store: Store, fence: str = "wrapper-1") -> DetectionCommitGate:
    store.write_waiting(
        "beta", {"mode": "wrapper-loop", "wrapper_generation": fence, "wait_token": fence, "pid": os.getpid()}
    )
    policy = PolicySnapshot.from_mapping({"schema_version": 1, "agents": {"beta": {"grade": DETECTION_GRADE}}}, "beta")
    return DetectionCommitGate(store, "beta", policy, fence=fence)


def _cli(root: Path, args: list[str]) -> tuple[int, str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
        try:
            code = cli.main(["--root", str(root), *args])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
    return code, err.getvalue()


def _hand_sent_answer_agent(root: Path):
    """Every turn the agent answers by typing the reply itself, by request number, and the command succeeds."""
    turns: list[dict] = []

    def drive(record: dict) -> loop.DriveOutcome:
        turns.append(record)
        args = ["reply", "--from", "beta", "--to-request", "q-1", "-m", ANSWER]
        code, text = _cli(root, args)
        bus = run.classify_bus_execution("agenttalk " + " ".join(args), text, code)
        assert bus["kind"] == run.BUS_KIND_OK_OR_NO_SIGNAL, text
        return loop.DriveOutcome(ok=True, bus_action_attempted=True)

    return drive, turns


def test_a_hand_sent_answer_that_arrived_is_not_reported_as_a_failed_delivery(store, tmp_path):
    inbound = store.send(
        sender="alpha", recipient="beta", kind="question", body="What is 19 * 21?", meta={"request_id": "q-1"}
    )
    gate = _gate(store)
    drive, turns = _hand_sent_answer_agent(tmp_path)

    loop.run_loop(store, "beta", drive, commit_gate=gate, clock=lambda: 0.0, sleep=lambda _d: None, max_polls=8)

    answers = [
        m.body for m in store.valid_messages() if m.sender == "beta" and (m.meta or {}).get("in_reply_to") == inbound.id
    ]
    status = gate.delivery_status("q-1", "alpha")
    assert answers, f"The stand-in agent's answer did not arrive, so the case was not reached ({len(turns)} turns)."
    assert status is None or status["state"] != "delivery_failed", (
        f"The person who asked received the answer ({len(answers)} time(s)), yet after {len(turns)} turns the program "
        f"records that delivery failed: {status.get('reason')!r}"
    )


def test_unsafe_question_id_explains_how_to_answer():
    """Part 2, the Codex developer's trial, unchanged."""
    record = {
        "kind": "question",
        "id": "bad id",
        "from": "worker",
        "body": "Which colour?",
        "meta": {"request_id": "rq-1322"},
    }
    with patch.object(subprocess, "Popen", side_effect=AssertionError("process start forbidden")):
        text = assemble_turn_prompt(record, rules="", seat="liaison")
    assert "No ready reply command is shown" in text, "The unsafe-id scenario was not reached."
    assert "agenttalk threads" in text and "--to-request" in text, (
        "The agent gets no instructions for finding and sending an answer to this question."
    )
