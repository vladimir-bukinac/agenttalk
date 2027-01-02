"""#1332 fault trial: a one-off agent ends with an error when a shared file is busy while it saves its result.

A one-off agent (started for one request) has done its paid turn: the model wrote the answer and sent it. Then the
program writes down the result in the answer-check ledger. If another program holds that file longer than the lock
wait (about 10 seconds), the one-off agent should wait and try the saving again within its time limit, without running
the model again. On a495d8e4 the run ends with the lock error instead, and the result of the paid turn is not written
down (newest comment of #1332, 2026-12-28: "After the turn: the run stops while it saves the result").

The busy file is simulated: the gate step raises the same LockContention a held lock raises, once, right after the
paid turn. Everything else is the real loop, gate and CLI in process; the model is a stand-in.
"""

import os
from pathlib import Path

import pytest

from agenttalk.store import LockContention
from agenttalk.wrapper import loop, obligations
from test_1310_blocked_answer import Seat, run_cli


def _one_request(seat: Seat, busy_step: str) -> dict:
    seen = {"model_calls": 0, "after_turn": False, "raised": 0, "error": None}

    def drive(record):
        owed = record.get("owed_action")
        if owed is None:
            return loop.DriveOutcome(ok=True)
        seen["model_calls"] += 1
        Path(owed["draft_path"]).write_bytes(b"the report\n")
        assert run_cli(seat.root, list(owed["argv"][3:])) == 0
        seen["after_turn"] = True
        return loop.DriveOutcome(ok=True, bus_action_attempted=True)

    seat.store.write_waiting(
        "beta", {"mode": "wrapper-loop", "wrapper_generation": "o1", "wait_token": "o1", "pid": os.getpid()}
    )
    policy = obligations.PolicySnapshot.from_mapping(
        {"schema_version": 1, "agents": {"beta": {"grade": obligations.DETECTION_GRADE}}}, "beta"
    )
    gate = obligations.DetectionCommitGate(seat.store, "beta", policy, fence="o1")
    real_step = getattr(gate, busy_step)

    def busy_once(*args, **kwargs):
        if seen["after_turn"] and not seen["raised"]:
            seen["raised"] += 1
            raise LockContention(
                "could not acquire the owed-action ledger lock (stand-in: held by another program)",
                what="owed-action ledger",
            )
        return real_step(*args, **kwargs)

    seat.patch.setattr(gate, busy_step, busy_once)
    try:
        loop.run_loop(
            seat.store,
            "beta",
            drive,
            commit_gate=gate,
            only_request_id="q-1",
            max_turns=1,
            idle_interval=0.1,
            max_wall=30.0,
        )
    except Exception as exc:  # noqa: BLE001 - the trial reports what the one-off run ended with
        seen["error"] = exc
    return seen


@pytest.mark.parametrize("busy_step", ["mark_dispatch_result", "resolve", "finalize"])
def test_a_one_off_agent_waits_for_a_busy_ledger_after_its_paid_turn_and_saves_the_result(
    tmp_path: Path, monkeypatch, busy_step: str
):
    seat = Seat(tmp_path, monkeypatch)
    seen = _one_request(seat, busy_step)

    assert seen["model_calls"] == 1 and len(seat.answers()) == 1, f"setup: one paid turn and one answer ({seen})"
    if not seen["raised"]:
        pytest.skip(f"{busy_step} is not called after the paid turn on this path")
    assert seen["error"] is None, (
        f"the answer was sent, but while saving the result the ledger was busy ({busy_step}) and the one-off agent "
        f"ended with an error instead of waiting: {type(seen['error']).__name__}: {seen['error']}"
    )
    assert seat.store.cursor("beta") >= seat.question.id, "the paid turn's result was not written down"
