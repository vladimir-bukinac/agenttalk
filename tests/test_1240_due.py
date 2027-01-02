import pytest

import agenttalk.store as store_mod
from agenttalk import cli, lead_loop_cadence
from agenttalk.store import PROC_ALIVE, Store
from agenttalk.wrapper import loop
from agenttalk.wrapper.obligations import DETECTION_GRADE, DetectionCommitGate, PolicySnapshot


@pytest.mark.parametrize(
    "setting,trip,unreadable,expected",
    [
        ("active", True, False, False),
        ("none", True, False, True),
        ("disabled", True, False, True),
        ("none", False, True, False),
        ("disabled", False, True, False),
        ("active", False, False, True),
    ],
)
def test_due_cadence_checks_own_stop_and_policy(tmp_path, monkeypatch, setting, trip, unreadable, expected):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_managed_lead_loop("lead")
    settings = {"schema_version": 1, "agents": {"lead": {"grade": DETECTION_GRADE}}}
    if setting == "disabled":
        settings["agents"]["lead"]["enabled"] = False
    policy = (
        PolicySnapshot.from_environment("lead") if setting == "none" else PolicySnapshot.from_mapping(settings, "lead")
    )
    gate = DetectionCommitGate(store, "lead", policy, fence="test")
    ledger = gate._load()
    gate._breaker_state(ledger)["tripped"] = trip
    gate._write(ledger)
    if unreadable:
        gate.path.write_text("{broken", encoding="utf-8")
    message = store.send(sender="lead", recipient="worker", kind="question", body="waiting", meta={"request_id": "r"})
    before = gate.path.read_bytes()
    monkeypatch.setattr(store_mod, "_process_liveness", lambda pid: PROC_ALIVE)
    monkeypatch.setattr(DetectionCommitGate, "from_environment", lambda *a, **k: gate)
    monkeypatch.setattr(lead_loop_cadence, "cadence_due", lambda *a, **k: True)
    results = []

    def capture(store, agent, drive, **kw):
        results.append(kw["cadence"]())
        return 0

    monkeypatch.setattr(loop, "run_loop", capture)
    cli._wrap_loop_mode(
        store,
        "lead",
        cli="codex",
        base_argv=["python", "-c", "pass"],
        sender="lead",
        min_interval=5.0,
        render=False,
        lead_loop=True,
    )
    assert results[0].ran is expected
    assert gate.path.read_bytes() == before
    assert [m.id for m in store.messages_for("worker")].count(message.id) == 1


def test_cadence_does_not_read_gate_until_due(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_managed_lead_loop("lead")
    gate = DetectionCommitGate(store, "lead", PolicySnapshot.inactive(agent="lead"), fence="test")
    monkeypatch.setattr(store_mod, "_process_liveness", lambda pid: PROC_ALIVE)
    monkeypatch.setattr(DetectionCommitGate, "from_environment", lambda *a, **k: gate)
    monkeypatch.setattr(lead_loop_cadence, "cadence_due", lambda *a, **k: False)
    monkeypatch.setattr(gate, "_load", lambda **kw: pytest.fail("not due: gate must not be read"))
    monkeypatch.setattr(gate, "status", lambda: pytest.fail("full status must not be read"))
    results = []
    monkeypatch.setattr(loop, "run_loop", lambda store, agent, drive, **kw: results.append(kw["cadence"]()) or 0)
    cli._wrap_loop_mode(
        store,
        "lead",
        cli="codex",
        base_argv=["python", "-c", "pass"],
        sender="lead",
        min_interval=5.0,
        render=False,
        lead_loop=True,
    )
    assert results[0].ran is False


@pytest.mark.parametrize("anchor_exists,expected", [(False, True), (True, False)])
def test_due_cadence_handles_absent_ledger(tmp_path, monkeypatch, anchor_exists, expected):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_managed_lead_loop("lead")
    gate = DetectionCommitGate(store, "lead", PolicySnapshot.inactive(agent="lead"), fence="test")
    if anchor_exists:
        gate.epoch_anchor_path.parent.mkdir(parents=True, exist_ok=True)
        gate.epoch_anchor_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(store_mod, "_process_liveness", lambda pid: PROC_ALIVE)
    monkeypatch.setattr(DetectionCommitGate, "from_environment", lambda *a, **k: gate)
    monkeypatch.setattr(lead_loop_cadence, "cadence_due", lambda *a, **k: True)
    results = []
    monkeypatch.setattr(loop, "run_loop", lambda store, agent, drive, **kw: results.append(kw["cadence"]()) or 0)
    cli._wrap_loop_mode(
        store,
        "lead",
        cli="codex",
        base_argv=["python", "-c", "pass"],
        sender="lead",
        min_interval=5.0,
        render=False,
        lead_loop=True,
    )
    assert results[0].ran is expected
    assert not gate.path.exists()


def test_stopped_then_cleared_then_stopped_prints_twice(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_managed_lead_loop("lead")
    policy = PolicySnapshot.from_mapping({"schema_version": 1, "agents": {"lead": {"grade": DETECTION_GRADE}}}, "lead")
    gate = DetectionCommitGate(store, "lead", policy, fence="test")
    ledger = gate._load()
    breaker = gate._breaker_state(ledger)
    breaker["tripped"] = True
    gate._write(ledger)
    monkeypatch.setattr(store_mod, "_process_liveness", lambda pid: PROC_ALIVE)
    monkeypatch.setattr(DetectionCommitGate, "from_environment", lambda *a, **k: gate)
    monkeypatch.setattr(lead_loop_cadence, "cadence_due", lambda *a, **k: True)
    outcomes = []

    def capture(store, agent, drive, **kw):
        hook = kw["cadence"]
        outcomes.extend([hook().ran, hook().ran])
        breaker["tripped"] = False
        gate._write(ledger)
        outcomes.append(hook().ran)
        breaker["tripped"] = True
        gate._write(ledger)
        outcomes.append(hook().ran)
        gate.path.write_text("{broken", encoding="utf-8")
        outcomes.extend([hook().ran, hook().ran])
        return 0

    monkeypatch.setattr(loop, "run_loop", capture)
    cli._wrap_loop_mode(
        store,
        "lead",
        cli="codex",
        base_argv=["python", "-c", "pass"],
        sender="lead",
        min_interval=5.0,
        render=False,
        lead_loop=True,
    )
    assert outcomes == [False, False, True, False, False, False]
    err = capsys.readouterr().err
    assert err.count("planned turns wait") == 3
    assert err.count("cannot read the stop record") == 1


@pytest.mark.parametrize("disabled", [False, True])
def test_inactive_policy_with_old_trip_does_not_block_idle_cadence(tmp_path, disabled):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    settings = {"schema_version": 1, "agents": {"lead": {"grade": DETECTION_GRADE, "enabled": False}}}
    policy = PolicySnapshot.from_mapping(settings, "lead") if disabled else PolicySnapshot.from_environment("lead")
    gate = DetectionCommitGate(store, "lead", policy, fence="test")
    ledger = gate._load()
    gate._breaker_state(ledger)["tripped"] = True
    gate._write(ledger)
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
