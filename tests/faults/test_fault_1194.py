"""#1194 fault trial: the operator's contact passes on the operator's answer during a checked turn.

The contact agent is wrapped with the answer check (detection grade). An asker's question for the operator is open.
During the turn the contact passes the operator's answer on with `relay operator-answer`, the command agenttalk itself
teaches for this. The answer reaches the asker. It should count as the answer the turn owed: the turn is finished, the
question is not given again and the lead gets no failure notice.

The stand-in model runs the relay through the real CLI in process and hands its exit status and output back to the
wrapper as a Codex command item, so the whole loop runs: turn text, command, the check after the turn, the loop's
decision.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop, run, session
from agenttalk.wrapper.obligations import DETECTION_GRADE, DetectionCommitGate, PolicySnapshot


def _cli(root: Path, args: list[str]) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stderr(out), contextlib.redirect_stdout(out):
        try:
            code = cli.main(["--root", str(root), *args])
        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else 2
    return code, out.getvalue()


class RelayingModel:
    """A stand-in model that, in every turn, passes the operator's answer on for one question."""

    def __init__(self, store: Store, question) -> None:
        self.store = store
        self.question = question
        self.prompts: list[str] = []
        self.commands: list[tuple[list[str], int, str]] = []

    def spawn(self, argv, stdin):
        self.prompts.append(stdin or argv[-1])
        q = self.question
        args = [
            "relay",
            "operator-answer",
            "--from",
            q.recipient,
            "--to-request",
            q.meta["request_id"],
            "--to-id",
            q.id,
            "-m",
            "The operator says: blue.",
        ]
        code, output = _cli(self.store.root, args)
        self.commands.append((args, code, output))
        item = {
            "type": "command_execution",
            "command": "agenttalk " + " ".join(args),
            "exit_code": code,
            "status": "failed" if code else "completed",
            "aggregated_output": output,
        }
        events = [
            {"type": "thread.started", "thread_id": "t"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": item},
            {"type": "turn.completed"},
        ]
        return [json.dumps(e) for e in events]


def _checked_run(store: Store, model: RelayingModel, agent: str) -> DetectionCommitGate:
    store.write_waiting(
        agent, {"mode": "wrapper-loop", "wrapper_generation": "g", "wait_token": "g", "pid": os.getpid()}
    )
    policy = PolicySnapshot.from_mapping({"schema_version": 1, "agents": {agent: {"grade": DETECTION_GRADE}}}, agent)
    gate = DetectionCommitGate(store, agent, policy, fence="g")
    drive = run.make_drive(
        store,
        agent,
        "codex",
        session.SessionState(cli="codex"),
        ["codex"],
        spawn=model.spawn,
        clock=lambda: 0.0,
        render=False,
    )
    loop.run_loop(store, agent, drive, commit_gate=gate, clock=lambda: 0.0, sleep=lambda _d: None, max_polls=8)
    return gate


def test_an_operator_answer_passed_on_in_a_checked_turn_counts_as_the_answer(tmp_path: Path) -> None:
    store = Store(tmp_path)
    store.init(["worker", "liaison", "lead"])
    store.set_role("lead", "lead")
    store.set_operator_facing("liaison")
    question = store.send(
        sender="worker",
        recipient="liaison",
        kind="question",
        body="Which colour?",
        meta={"request_id": "esc-1", "needs_operator": "true"},
    )
    model = RelayingModel(store, question)

    gate = _checked_run(store, model, "liaison")

    answers = [m for m in store.valid_messages() if (m.meta or {}).get("operator_answer") == "true"]
    assert model.commands and model.commands[0][1] == 0, f"the relay itself should work: {model.commands[:1]}"
    assert len(answers) == 1 and answers[0].meta.get("in_reply_to") == question.id, "the asker should get one answer"
    status = gate.delivery_status("esc-1", "worker")
    assert status is None or status.get("state") != "delivery_failed", (
        "the operator's answer reached the asker, but the checked turn was still recorded as a failed delivery "
        f"({status.get('state')}: {status.get('reason') or status})"
    )
    assert len(model.prompts) == 1, f"the answered question was given to the agent again ({len(model.prompts)} turns)"
    notices = [m for m in store.valid_messages() if m.recipient == "lead"]
    assert not notices, f"the lead got a false alarm: {[m.body[:120] for m in notices]}"
