from pathlib import Path

from agenttalk.wrapper.obligations import DetectionCommitGate, PolicySnapshot, _new_ledger
from test_1204_breaker import _restart, _trip
from test_owed_action_detection import _store


def test_disabling_gate_clears_breaker_hold_across_restart(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    _trip(store)
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"
    # Readable settings that switch the gate off; missing settings keep the warning (#1204).
    off = PolicySnapshot.from_mapping(
        {"schema_version": 1, "agents": {"beta": {"grade": "detection", "enabled": False}}}, "beta"
    )
    gate = DetectionCommitGate(store, "beta", off, fence="wrapper-1")
    assert gate.status()["status"] == "INACTIVE"
    assert store.read_config_blocked_hold("beta") is None
    _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta") is None


def test_fresh_ledger_clears_breaker_hold_across_restart(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    gate = _trip(store)
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"
    gate._write(_new_ledger())
    result = gate.status()
    assert result["status"] == "ACTIVE (detection-grade)"
    assert result["breaker"] == {}
    assert store.read_config_blocked_hold("beta") is None
    _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta") is None


def test_absent_ledger_clears_breaker_hold_across_restart(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    gate = _trip(store)
    gate.path.unlink()
    gate.epoch_anchor_path.unlink()
    assert gate.status()["breaker"] == {}
    assert store.read_config_blocked_hold("beta") is None
    _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta") is None


def test_reconciliation_does_not_erase_a_new_launch_hold(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    gate = _trip(store)
    original = type(store).clear_config_blocked_hold

    def launch_before_clear(self, agent, *args, **kwargs):
        self.write_config_blocked_hold(agent, summary="new launch problem")
        return original(self, agent, *args, **kwargs)

    monkeypatch.setattr(type(store), "clear_config_blocked_hold", launch_before_clear)
    gate._clear_compliance_breaker_hold()
    assert store.read_config_blocked_hold("beta")["summary"] == "new launch problem"
