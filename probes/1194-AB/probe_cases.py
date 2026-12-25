"""Probe the five stopped cases on 64d1fa37: what happens, who hears, does a restart help. Not a real test."""

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from agenttalk import cli, threads
from agenttalk.wrapper import loop, obligations, usage_park
from test_owed_action_detection import _gate, _record_delivery_exhaustion, _store

OUT = Path("probe-cases.jsonl")


def _trip(store):
    gate = _gate(store)
    for index in range(3):
        _record_delivery_exhaustion(store, gate, request_id=f"q-trip-{index}", compliance_dominant=True)
    return gate


def _put_back(store, gate, breaker):
    with store._exclusive_lock(gate.path.with_suffix(".lock"), timeout=10):
        ledger = gate._load()
        ledger["breakers"]["beta"] = deepcopy(breaker)
        gate._write(ledger)


def _status(store, capsys):
    capsys.readouterr()
    cli.main(["--root", str(store.root), "status", "--json"])
    data = json.loads(capsys.readouterr().out)
    agents = data.get("agents") or data.get("roster") or data
    beta = agents.get("beta") if isinstance(agents, dict) else [a for a in agents if a.get("name") == "beta"]
    return beta


def _gate_status(store, capsys):
    capsys.readouterr()
    code = cli.main(["--root", str(store.root), "commit-gate", "--for", "beta", "--json", "status"])
    return code, capsys.readouterr().out[:3000]


def _facts(store, gate, question, calls, capsys, rid):
    msgs = store.valid_messages()
    extra = [(m.sender, m.recipient, m.kind, (m.body or "")[:120]) for m in msgs
             if m.id > question.id and not (m.sender == "beta" and (m.meta or {}).get("in_reply_to") == question.id)]
    try:
        delivery = gate.delivery_status(rid, "alpha")
    except Exception as exc:  # noqa: BLE001
        delivery = f"error {exc!r}"
    return {
        "calls": len(calls),
        "cursor_at_question": store.cursor("beta") == question.id,
        "delivery": delivery,
        "attempt": store.attempt_record("beta", question.id),
        "park_file": store.usage_limit_park_path("beta").exists(),
        "other_messages": extra,
        "answered": [m.body for m in msgs if m.sender == "beta" and (m.meta or {}).get("in_reply_to") == question.id],
        "status_beta": _status(store, capsys),
        "commit_gate_status": _gate_status(store, capsys),
        "obligation": {k: v for k, v in next((o for o in gate._load()["obligations"].values()
                                              if isinstance(o, dict) and o.get("key", {}).get("inbound_id") == question.id), {}).items()
                       if k in ("state", "terminal_state", "paid_dispatches_total", "operation_infra_retry_inflight", "retry_barriers", "obligation_class")}
                      | {"reservations": {n: r.get("state") for n, r in next((o for o in gate._load()["obligations"].values()
                                              if isinstance(o, dict) and o.get("key", {}).get("inbound_id") == question.id), {}).get("reservations", {}).items()}},
    }


def _answer(tmp_path, record):
    action = record["owed_action"]
    Path(action["draft_path"]).write_text("Proceed", encoding="utf-8")
    assert cli.main(["--root", str(tmp_path), *action["argv"][3:], "--quiet"]) == 0


CASES = ["retry", "restart", "interrupted_resume", "usage_resume", "config_reprobe"]


@pytest.mark.parametrize("marked", [True, False], ids=["marked", "plain"])
@pytest.mark.parametrize("case", CASES)
def test_probe(tmp_path, monkeypatch, capsys, case, marked):
    store = _store(tmp_path)
    store.set_operator_facing("beta")
    gate = _trip(store)
    tripped = deepcopy(gate._load()["breakers"]["beta"])
    gate.reset_compliance_breaker(actor="beta", reason="test setup")
    rid = "esc-probe"
    meta = {"request_id": rid, **({"needs_operator": "true"} if marked else {})}
    question = store.send(sender="alpha", recipient="beta", kind="question", body="Choose", meta=meta)
    calls = []
    state = {"answer": False}
    log = {"case": case, "marked": marked, "steps": []}

    def drive(record):
        calls.append(record["id"])
        if state["answer"]:
            _answer(tmp_path, record)
            return loop.DriveOutcome(ok=True)
        if case in ("usage_resume", "config_reprobe"):
            return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_INFRA, limit_fact=usage_park.FACT_USAGE_LIMIT,
                                     limit_window="five_hour", limit_provider="claude")
        if case == "retry":
            _put_back(store, gate, tripped)
        return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_INFRA, interrupted=case == "interrupted_resume",
                                 interruption_kind="turn_watchdog" if case == "interrupted_resume" else None)

    def run(g, polls, **kw):
        try:
            rc = loop.run_loop(store, "beta", drive, commit_gate=g, clock=lambda: 0.0, sleep=lambda _: None,
                               max_turns=1, max_polls=polls, **kw)
            return rc
        except Exception as exc:  # noqa: BLE001
            return f"raised {type(exc).__name__}: {exc}"

    park = case in ("usage_resume", "config_reprobe")
    if park:
        gate = _gate(store, fence="gen-1")
    kw = {"usage_limit_park": True, "wrapper_generation": "gen-1"} if park else {"manage_waiting": False}
    if case == "config_reprobe":
        at = "2026-08-25T00:00:00Z"
        store.record_attempt_start("beta", {"id": question.id}, attempt_id="a0a0a0a0a0a0", at=at)
        store.record_attempt_result("beta", question.id, failure_class=loop.CLASS_CONFIG_BLOCKED,
                                    summary=loop.NEVER_STARTED_REMEDY, at=at, never_started_first_at=at,
                                    never_started_consecutive=2, promoted_by_generation="gen-1")
        log["steps"].append(("prepared never-started record", _facts(store, gate, question, calls, capsys, rid)))
    else:
        polls = 5 if case == "retry" else 1
        log["steps"].append(("first run (not stopped, failing turn)" if case != "retry"
                             else "first run (turn fails, stop put back during it)",
                             run(gate, polls, **kw), _facts(store, gate, question, calls, capsys, rid)))
    if case != "retry":
        _put_back(store, gate, tripped)
        if park:
            gate = _gate(store, fence="gen-2")
            kw = {"usage_limit_park": True, "wrapper_generation": "gen-2"}
        log["steps"].append(("stopped run", run(gate, 5, **kw), _facts(store, gate, question, calls, capsys, rid)))
    gate.reset_compliance_breaker(actor="beta", reason="repaired")
    state["answer"] = True
    log["steps"].append(("after the stop clears, same wrapper", run(gate, 5, **kw),
                         _facts(store, gate, question, calls, capsys, rid)))
    if park:
        from datetime import datetime, timedelta, timezone
        later = (datetime.now(timezone.utc) + timedelta(hours=6)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        try:
            rc = loop.run_loop(store, "beta", drive, commit_gate=gate, clock=lambda: 1e9, sleep=lambda _: None,
                               now_iso=lambda: later, max_turns=1, max_polls=5, **kw)
        except Exception as exc:  # noqa: BLE001
            rc = f"raised {exc!r}"
        log["steps"].append(("same wrapper, six hours later", rc, _facts(store, gate, question, calls, capsys, rid)))
    monkeypatch.setattr(obligations, "_process_liveness", lambda _: obligations.PROC_DEAD)
    fresh = _gate(store, fence="gen-3", producer_alive=lambda *_: False)
    kw2 = {"usage_limit_park": True, "wrapper_generation": "gen-3"} if park else {"manage_waiting": False}
    log["steps"].append(("restarted wrapper", run(fresh, 20, **kw2), _facts(store, fresh, question, calls, capsys, rid)))
    with OUT.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(log, default=str) + "\n")
    print(json.dumps(log, default=str), file=sys.stderr)
