"""#1204 fault trial: a retried stop warning after the operator's contact changed.

Agent beta is stopped by its breaker (three failed answers in a row). The warning is addressed to the operator's
contact, gamma, and that address is written down before sending. The first send fails. Then the team changes the
contact role (to the lead, or removes it), and gamma is stopped by its own breaker too. When the warning is tried
again it should still go to gamma's inbox, as on the main branch before part 1 of #1204: gamma reads it once it runs
again, and the operator's list shows the stop in both cases. Before this fix, nothing was written at all.

The remaining corner named in the newest comment of #1204 (checked at b77bd1b8).
"""

from pathlib import Path

import pytest

from test_owed_action_detection import _gate, _record_delivery_exhaustion, _store


def _configure(store, *, contact, leads=("lead",)):
    cfg = store.load_config()
    cfg["operator_facing"] = contact
    cfg["roles"] = dict.fromkeys(leads, "lead")
    store._write_config(cfg)


def _alerts(store):
    return [m for m in store.valid_messages() if (m.meta or {}).get("compliance_breaker_alert_generation")]


def _stop_by_breaker(store, agent):
    gate = _gate(store, agent=agent)
    with store._exclusive_lock(gate.path.with_suffix(".lock"), timeout=10.0):
        ledger = gate._load()
        gate._breaker_state(ledger)["tripped"] = True
        gate._write(ledger)


@pytest.mark.parametrize("new_contact", ["lead", None], ids=["contact-changed", "contact-removed"])
def test_a_retried_stop_warning_still_reaches_the_contact_chosen_before_the_role_change(
    tmp_path: Path, monkeypatch, new_contact
):
    store = _store(tmp_path)
    _configure(store, contact="gamma")
    real_send = store.send_operation
    failed = []

    def first_alert_send_fails(*args, **kwargs):
        if (kwargs.get("meta") or {}).get("compliance_breaker_alert_generation") and not failed:
            failed.append(kwargs.get("recipient"))
            raise OSError("the message folder is busy (stand-in)")
        return real_send(*args, **kwargs)

    monkeypatch.setattr(store, "send_operation", first_alert_send_fails)
    gate = _gate(store)
    for index in range(3):
        _record_delivery_exhaustion(store, gate, request_id=f"warning-{index}", compliance_dominant=True)
    assert failed == ["gamma"], f"setup: the first warning should be addressed to gamma and fail, got {failed}"
    assert not _alerts(store)

    _configure(store, contact=new_contact)
    _stop_by_breaker(store, "gamma")
    gate._reconcile_compliance_breaker_alert()

    recipients = [m.recipient for m in _alerts(store) if m.sender == "beta"]
    assert recipients == ["gamma"], (
        "the stop warning about beta was addressed to gamma before the role change, but when it was tried again "
        f"nothing reached gamma's inbox (warnings sent: {recipients or 'none'})"
    )


def test_unchanged_contact_receives_warning(tmp_path: Path):
    store = _store(tmp_path)
    _configure(store, contact="gamma")
    gate = _gate(store)
    for index in range(3):
        _record_delivery_exhaustion(store, gate, request_id=f"warning-{index}", compliance_dominant=True)
    assert [m.recipient for m in _alerts(store) if m.sender == "beta"] == ["gamma"]


def test_pinned_fallback_lead_receives_retry_after_stopping(tmp_path: Path, monkeypatch):
    # Chosen behavior: the pinned lead reads its inbox after restarting. This differs from the 12-23 wording
    # "must not count as delivered to somebody who can read it"; the maintainers decide.
    store = _store(tmp_path)
    _configure(store, contact="beta")
    real_send = store.send_operation
    failed = []

    def fail_first_alert(*args, **kwargs):
        if (kwargs.get("meta") or {}).get("compliance_breaker_alert_generation") and not failed:
            failed.append(kwargs.get("recipient"))
            raise OSError("stand-in send failure")
        return real_send(*args, **kwargs)

    monkeypatch.setattr(store, "send_operation", fail_first_alert)
    gate = _gate(store)
    for index in range(3):
        _record_delivery_exhaustion(store, gate, request_id=f"warning-{index}", compliance_dominant=True)
    assert failed == ["lead"]
    assert not _alerts(store)
    _stop_by_breaker(store, "lead")
    gate._reconcile_compliance_breaker_alert()
    assert [m.recipient for m in _alerts(store) if m.sender == "beta"] == ["lead"]


def test_damaged_saved_recipient_does_not_send_to_stopped_fallback(tmp_path: Path, monkeypatch):
    store = _store(tmp_path)
    _configure(store, contact="beta")
    real_send = store.send_operation
    failed = []

    def fail_first_alert(*args, **kwargs):
        if (kwargs.get("meta") or {}).get("compliance_breaker_alert_generation") and not failed:
            failed.append(kwargs.get("recipient"))
            raise OSError("stand-in send failure")
        return real_send(*args, **kwargs)

    monkeypatch.setattr(store, "send_operation", fail_first_alert)
    gate = _gate(store)
    for index in range(3):
        _record_delivery_exhaustion(store, gate, request_id=f"warning-{index}", compliance_dominant=True)
    assert failed == ["lead"]
    assert not _alerts(store)
    with store._exclusive_lock(gate.path.with_suffix(".lock"), timeout=10.0):
        ledger = gate._load()
        breaker = gate._breaker_state(ledger)
        breaker["alerts"][str(breaker["generation"])]["recipient"] = 123
        gate._write(ledger)
    _stop_by_breaker(store, "lead")
    assert not gate._reconcile_compliance_breaker_alert()
    assert not _alerts(store)
    with store._exclusive_lock(gate.path.with_suffix(".lock"), timeout=10.0):
        breaker = gate._breaker_state(gate._load())
        assert breaker["alerts"][str(breaker["generation"])]["state"] == "pending"
