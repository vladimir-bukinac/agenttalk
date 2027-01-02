import pytest

from agenttalk.store import Store
from agenttalk.wrapper import loop
from agenttalk.wrapper.obligations import DETECTION_GRADE, DetectionCommitGate, PolicySnapshot


@pytest.mark.parametrize(
    "status,reason",
    [
        ({"breaker": {"tripped": True}}, "compliance breaker tripped"),
        ({"breaker": {"config_blocked": True}}, "compliance breaker tripped"),
        ({"ledger_error": "ledger cannot be read"}, "ledger cannot be read"),
        ({"ledger_error": ""}, "cannot read the stop record"),
    ],
)
def test_idle_loop_leaves_stop_check_to_cadence_without_losing_message(tmp_path, capsys, status, reason):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    msg = store.send(sender="lead", recipient="worker", kind="question", body="waiting", meta={"request_id": "r"})
    before = store.cursor("lead")
    calls = []

    class Gate:
        def status(self):
            return status

    def cadence():
        calls.append("turn")
        return loop.CadenceResult(ran=True, ok=True, drove_turn=True)

    loop.run_loop(
        store,
        "lead",
        lambda _: True,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        max_polls=3,
        cadence=cadence,
        commit_gate=Gate(),
    )
    assert calls == ["turn", "turn", "turn"]
    assert capsys.readouterr().err == ""
    assert store.cursor("lead") == before
    assert [m.id for m in store.messages_for("worker")].count(msg.id) == 1


def test_cadence_resumes_after_the_stop_clears(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    calls = []

    class Gate:
        def status(self):
            return {"breaker": {}}

    def cadence():
        calls.append("turn")
        return loop.CadenceResult(ran=True, ok=True, drove_turn=True)

    loop.run_loop(
        store,
        "lead",
        lambda _: True,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        max_polls=1,
        cadence=cadence,
        commit_gate=Gate(),
    )
    assert calls == ["turn"]


def test_idle_loop_does_not_request_full_gate_status(tmp_path, capsys):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    calls = []

    class Gate:
        def status(self):
            raise OSError("record unavailable")

    loop.run_loop(
        store,
        "lead",
        lambda _: True,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        max_polls=3,
        cadence=lambda: calls.append("turn"),
        commit_gate=Gate(),
    )
    assert calls == ["turn", "turn", "turn"]
    assert capsys.readouterr().err == ""


def test_idle_loop_calls_cadence_with_a_real_breaker(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_operator_facing("lead")
    policy = PolicySnapshot.from_mapping({"schema_version": 1, "agents": {"lead": {"grade": DETECTION_GRADE}}}, "lead")
    gate = DetectionCommitGate(store, "lead", policy, fence="test")
    ledger = gate._load()
    breaker = gate._breaker_state(ledger)
    breaker["tripped"] = True
    breaker["config_blocked"] = True
    gate._write(ledger)
    msg = store.send(sender="lead", recipient="worker", kind="question", body="waiting", meta={"request_id": "r"})
    calls = []

    def cadence():
        calls.append("turn")
        return loop.CadenceResult(ran=True, ok=True, drove_turn=True)

    loop.run_loop(
        store,
        "lead",
        lambda _: True,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        max_polls=1,
        cadence=cadence,
        commit_gate=gate,
    )
    assert calls == ["turn"]
    assert [m.id for m in store.messages_for("worker")].count(msg.id) == 1
    gate.reset_compliance_breaker(actor="lead", reason="repaired")
    loop.run_loop(
        store,
        "lead",
        lambda _: True,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        max_polls=1,
        cadence=cadence,
        commit_gate=gate,
    )
    assert calls == ["turn", "turn"]
    assert [m.id for m in store.messages_for("worker")].count(msg.id) == 1
