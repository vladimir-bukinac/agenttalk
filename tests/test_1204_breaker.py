from pathlib import Path
from threading import Event, Thread

import pytest

from agenttalk import attention, cli, web
from agenttalk.wrapper import recv_api, run
from agenttalk.wrapper.obligations import ResolverState
from test_owed_action_detection import _gate, _record_delivery_exhaustion, _store


def _trip(store):
    gate = _gate(store)
    for index in range(3):
        _record_delivery_exhaustion(store, gate, request_id=f"q-1204-{index}", compliance_dominant=True)
    return gate


def _alerts(store):
    return [m for m in store.valid_messages() if (m.meta or {}).get("compliance_breaker_agent") == "beta"]


def test_self_addressed_warning_goes_to_other_lead_once(tmp_path: Path):
    store = _store(tmp_path)
    store.set_operator_facing("beta")
    store.set_role("lead", "lead")
    gate = _trip(store)
    gate.status()
    gate.status()
    alerts = _alerts(store)
    assert len(alerts) == 1
    assert alerts[0].recipient == "lead"
    record = next(r for r in recv_api.records(store, "lead") if r["id"] == alerts[0].id)
    lead_gate = _gate(store, agent="lead")
    assert lead_gate.admit_or_finalize(record).state == ResolverState.NOT_OWED
    assert lead_gate.status().get("breaker", {}).get("tripped") is not True


def test_normal_warning_route_stays_unchanged(tmp_path: Path):
    store = _store(tmp_path)
    store.set_role("gamma", "lead")
    _trip(store)
    assert [m.recipient for m in _alerts(store)] == ["lead"]


def test_ambiguous_leads_leave_warning_pending(tmp_path: Path):
    store = _store(tmp_path)
    store.set_operator_facing("beta")
    config = store.load_config()
    config["roles"] = {"lead": "lead", "gamma": "lead"}
    store._write_config(config)
    gate = _trip(store)
    assert _alerts(store) == []
    store.set_role("lead", "lead")
    gate.status()
    assert [m.recipient for m in _alerts(store)] == ["lead"]


def test_routed_warning_keeps_recipient_on_retry(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    store.set_operator_facing("beta")
    store.set_role("lead", "lead")
    publish = store.send_operation

    def unavailable(*args, **kwargs):
        raise OSError("temporarily unavailable")

    monkeypatch.setattr(store, "send_operation", unavailable)
    gate = _trip(store)
    assert _alerts(store) == []
    monkeypatch.setattr(store, "send_operation", publish)
    store.set_operator_facing("gamma")
    store.set_role("gamma", "lead")
    gate.status()
    gate.status()
    assert [m.recipient for m in _alerts(store)] == ["lead"]


@pytest.mark.parametrize("self_is_lead", [False, True])
def test_self_addressed_warning_waits_for_another_lead(tmp_path: Path, self_is_lead: bool):
    store = _store(tmp_path)
    store.set_operator_facing("beta")
    if self_is_lead:
        store.set_role("beta", "lead")
    gate = _trip(store)
    assert _alerts(store) == []
    store.set_role("lead", "lead")
    gate.status()
    assert [m.recipient for m in _alerts(store)] == ["lead"]


def _restart(monkeypatch, store):
    monkeypatch.setattr(run, "preflight_launch_runtime", lambda argv, *_: run.LaunchPreflightResult(list(argv)))
    monkeypatch.setattr(cli, "_wrap_loop_mode", lambda *args, **kwargs: 0)
    assert (
        cli.main(["--root", str(store.root), "wrap", "--for", "beta", "--cli", "codex", "--loop", "--", "codex.exe"])
        == 0
    )


def test_breaker_hold_survives_wrapper_restart(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    gate = _trip(store)
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"
    _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"
    items = cli._collect_attention_items(store, for_agent="lead", roster=["alpha", "beta", "lead", "gamma"])
    assert any(
        item.get("source") == attention.SOURCE_CONFIG_BLOCKED and "beta" in item.get("title", "") for item in items
    )
    item = next(
        item
        for item in items
        if item.get("source") == attention.SOURCE_CONFIG_BLOCKED and "beta" in item.get("title", "")
    )
    assert "Repeated failed turns" in item["why_it_matters"]
    web_items = web._collect_web_attention_items(store, ["alpha", "beta", "lead", "gamma"], "lead")
    assert any(
        other.get("title") == item["title"] and other.get("why_it_matters") == item["why_it_matters"]
        for other in web_items
    )
    gate.reset_compliance_breaker(actor="lead", reason="repaired")
    assert store.read_config_blocked_hold("beta") is None


def test_normal_launch_hold_is_cleared(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    store.write_config_blocked_hold("beta", summary="old launch problem")
    _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta") is None


def test_launch_does_not_erase_new_breaker_hold(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    store.write_config_blocked_hold("beta", summary="old launch problem")
    original = type(store).clear_config_blocked_hold

    def trip_before_clear(self, agent, *args, **kwargs):
        self.write_config_blocked_hold(agent, summary="owed_action_compliance_breaker")
        return original(self, agent, *args, **kwargs)

    monkeypatch.setattr(type(store), "clear_config_blocked_hold", trip_before_clear)
    _restart(monkeypatch, store)
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"


def test_hold_write_waits_for_startup_clear(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    store.write_config_blocked_hold("beta", summary="old launch problem")
    store_type = type(store)
    original_clear = store_type.clear_config_blocked_hold
    original_read = store_type.read_config_blocked_hold
    started = Event()
    finished = Event()
    armed = False
    threads = []

    def writer():
        started.set()
        store_type(store.root).write_config_blocked_hold("beta", summary="owed_action_compliance_breaker")
        finished.set()

    def observed_read(self, agent):
        hold = original_read(self, agent)
        if armed:
            thread = Thread(target=writer)
            threads.append(thread)
            thread.start()
            assert started.wait(5)
            assert not finished.wait(0.2)
        return hold

    def observed_clear(self, agent, *args, **kwargs):
        nonlocal armed
        armed = True
        try:
            return original_clear(self, agent, *args, **kwargs)
        finally:
            armed = False

    monkeypatch.setattr(store_type, "read_config_blocked_hold", observed_read)
    monkeypatch.setattr(store_type, "clear_config_blocked_hold", observed_clear)
    _restart(monkeypatch, store)
    assert len(threads) == 1
    threads[0].join(5)
    assert finished.is_set()
    assert store.read_config_blocked_hold("beta")["summary"] == "owed_action_compliance_breaker"


def test_breaker_attention_explains_the_hold():
    item = attention.config_blocked_items([{"agent": "beta", "summary": "owed_action_compliance_breaker"}])[0]
    assert "stopped" in item["title"]
    assert "commit-gate" in item["why_it_matters"]
    assert "owed_action_compliance_breaker" not in item["why_it_matters"]
    ordinary = attention.config_blocked_items([{"agent": "beta", "summary": "launch problem"}])[0]
    assert ordinary["title"] == "config-blocked hold: beta"
    assert ordinary["why_it_matters"] == "launch problem"
