"""Probe task-copy redelivery on the pinned master, with local drivers only."""

import pytest

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop
from agenttalk.wrapper.obligations import DetectionCommitGate


@pytest.mark.parametrize("case", ["same", "copy", "other_anchor", "reask"])
def test_task_redelivery_and_controls(tmp_path, monkeypatch, case):
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    store = Store(tmp_path)
    store.init(["alpha", "beta"])
    store.set_role("alpha", "lead")
    store.write_health("beta", {"state": "running", "agenttalk_version": "0.88.0"})
    meta = {"request_id": "rq-1016-probe"}
    first = store.send(sender="alpha", recipient="beta", kind="task", body="Do the work.", meta=meta)
    second = None
    if case == "copy":
        second = store.send(sender="alpha", recipient="beta", kind="task", body="Do the work.", meta=meta)
    if case == "other_anchor":
        second = store.send(sender="alpha", recipient="beta", kind="message", body="Another message", meta=meta)
    gate = DetectionCommitGate.from_environment(store, "beta", fence="wrapper-test")
    seen, answers = [], []

    def drive(record):
        seen.append((record["id"], record["cursor"]["before"], record["cursor"]["after"]))
        if len(seen) == 1:
            anchor = second.id if case == "other_anchor" else first.id
            rc = cli.main(
                [
                    "--root",
                    str(tmp_path),
                    "reply",
                    "--from",
                    "beta",
                    "--to-id",
                    anchor,
                    "--kind",
                    "task-response",
                    "--meta",
                    "status=done",
                    "--meta",
                    "verdict=done",
                    "--message",
                    "done",
                    "--quiet",
                ]
            )
            assert rc == 0
            answers.extend(m for m in store.valid_messages() if m.sender == "beta" and m.kind == "task-response")
            assert len(answers) == 1 and answers[0].meta["in_reply_to"] == anchor
            if case in {"same", "other_anchor"}:
                return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_INFRA, summary="after confirmed answer")
        return loop.DriveOutcome(ok=True)

    if case == "reask":
        loop.run_loop(store, "beta", drive, commit_gate=gate, sleep=lambda _: None, max_turns=1)
        second = store.send(sender="alpha", recipient="beta", kind="task", body="Do the work again.", meta=meta)
    loop.run_loop(store, "beta", drive, commit_gate=gate, sleep=lambda _: None, max_polls=2)
    assert answers and seen[0] == (first.id, "", first.id)
    ordered, durable = store.publication_ordered_messages_with_durability()
    assert durable, "publication history must prove the order"
    positions = {message.id: index for index, message in enumerate(ordered)}
    assert positions[first.id] < positions[answers[0].id]
    print(f"case={case} first={first.id} second={second.id if second else None} answer={answers[0].id} seen={seen}")
    if case == "same":
        assert len(seen) == 1
    elif case == "copy":
        assert positions[first.id] < positions[second.id] < positions[answers[0].id]
        assert len(seen) == 1, f"pre-answer copy was delivered after answer: {seen}"
    elif case == "other_anchor":
        assert len(seen) >= 2 and seen[1][0] == first.id
    else:
        assert positions[answers[0].id] < positions[second.id] and seen[1][0] == second.id and len(seen) == 2
