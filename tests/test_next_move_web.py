"""The pilot appears through the same real builders as the dashboard."""

from datetime import datetime, timedelta
import json
import shutil
import subprocess
import time

import pytest

from agenttalk import attention, health, overview, supervisor, web


def _task(store):
    return store.send(
        sender="alpha", recipient="beta", kind="task", body="work", subject="fix login", meta={"request_id": "r1"}
    )


def _fixed(monkeypatch, message):
    from agenttalk import next_move

    now = datetime.fromisoformat(message.ts.replace("Z", "+00:00")) + timedelta(seconds=7200)
    monkeypatch.setattr(next_move, "_now", lambda: now)


def test_pilot_items_are_low_advisory_and_defer_only(store, monkeypatch):
    message = _task(store)
    _fixed(monkeypatch, message)
    from agenttalk import next_move

    valid, problems = store.validated_messages_with_problems()
    items = attention.next_move_items(next_move.collect(store, valid_messages=valid, problems=problems))
    assert len(items) == 1
    item = items[0]
    assert item["source"] == "next_move" and item["elapsed_check"] is True
    assert item["advisory"] is True
    assert attention.allowed_action_for_source("defer", item["source"], advisory=True)
    assert not attention.allowed_action_for_source("dismiss", item["source"], advisory=True)
    wire = overview.gather(store, label="test")["attention"]["items"]
    assert any(row.get("source") == "next_move" and row["severity"] == "low" for row in wire)


def test_existing_attention_output_is_unchanged_beside_pilot_items(store, monkeypatch):
    handoff = _task(store)
    config = store.load_config()
    config["operator_facing"] = "alpha"
    store.config_path.write_text(json.dumps(config), encoding="utf-8")
    store.send(
        sender="beta",
        recipient="alpha",
        kind="question",
        body="decision",
        subject="decision needed",
        meta={"request_id": "e1", "needs_operator": "true"},
    )
    from agenttalk import next_move

    start = datetime.fromisoformat(handoff.ts.replace("Z", "+00:00"))
    monkeypatch.setattr(next_move, "_now", lambda: start)
    before = overview.gather(store, label="test")
    monkeypatch.setattr(next_move, "_now", lambda: start + timedelta(seconds=7200))
    after = overview.gather(store, label="test")
    old = before["attention"]["items"]
    assert any(item.get("source") == "escalation" for item in old)
    kept = [item for item in after["attention"]["items"] if item.get("source") != "next_move"]
    assert len(old) == len(kept)
    for previous, current in zip(old, kept, strict=True):
        assert set(previous) == set(current)
        assert {k: v for k, v in previous.items() if k != "age_seconds"} == {
            k: v for k, v in current.items() if k != "age_seconds"
        }
        assert current["age_seconds"] >= previous["age_seconds"]
    assert any(item.get("source") == "next_move" for item in after["attention"]["items"])
    assert set(before["attention"]) == set(after["attention"])
    assert set(json.loads(json.dumps(before))) == set(json.loads(json.dumps(after)))


def test_pilot_items_do_not_increase_the_active_needs_you_count(store, monkeypatch):
    handoff = _task(store)
    store.add_agent("gamma")
    store.send(
        sender="alpha", recipient="gamma", kind="task", body="second", subject="another task", meta={"request_id": "r2"}
    )
    config = store.load_config()
    config["operator_facing"] = "alpha"
    store.config_path.write_text(json.dumps(config), encoding="utf-8")
    store.send(
        sender="beta",
        recipient="alpha",
        kind="question",
        body="decision",
        subject="decision needed",
        meta={"request_id": "e1", "needs_operator": "true"},
    )
    _fixed(monkeypatch, handoff)
    data = overview.gather(store, label="test")
    pilot = [item for item in data["attention"]["items"] if item.get("elapsed_check") is True]
    assert len(pilot) == 2
    assert any(item.get("source") == "escalation" for item in data["attention"]["items"])
    assert data["attention"]["active_count"] == 1
    assert "1 item needing attention" in overview.render(data, width=400)


def test_one_scan_is_shared_and_scan_busy_still_propagates(store, monkeypatch):
    handoff = _task(store)
    _fixed(monkeypatch, handoff)
    config = {
        "root": str(store.root),
        "launch_grace_seconds": 30,
        "stuck_after_seconds": 60,
        "agents": {
            "alpha": {"auto_restart": True, "wrapped": True, "cli": "codex", "allow_low_stuck_after": True},
            "beta": {"auto_restart": True, "wrapped": True, "cli": "claude"},
        },
    }
    (store.dir / "supervisor.json").write_text(json.dumps(config), encoding="utf-8")
    store.write_waiting(
        "alpha",
        {"agent": "alpha", "mode": "wrapper-loop", "wait_token": "generation-1", "wrapper_generation": "generation-1"},
    )
    store.write_heartbeat("alpha")
    for agent, state, reason in (
        ("alpha", health.STATE_IDLE_WAITING, "wrapper_idle"),
        ("beta", health.STATE_CRASHED_OR_EXITED, "wrapper_child_exited"),
    ):
        store.write_health(
            agent,
            health.build_snapshot(
                agent=agent,
                cli="codex",
                mode="wrapper-loop",
                state=state,
                updated_at=handoff.ts,
                since=handoff.ts,
                reason_code=reason,
            ),
        )
    store.write_awaiting(
        "alpha",
        {
            "schema_version": 1,
            "agent": "alpha",
            "request_id": "r1",
            "wrapper_generation": "generation-1",
            "wait_token": "await-r1",
            "started_at": handoff.ts,
            "source": "send",
        },
    )
    first_poll = time.time()
    for now in (first_poll, first_poll + 0.01):
        report = supervisor.build_report(store, now_epoch=now, supervisor_config=config, state={})
        plan = supervisor.plan_actions(report, {}, config, now_epoch=now, snapshot=[])
        supervisor.record_coordination_availability_observation(store, report, plan, config, now_epoch=now)

    class CountingStore(type(store)):
        scans = 0

        def validated_messages_with_problems(self, **kwargs):
            self.scans += 1
            return super().validated_messages_with_problems(**kwargs)

    counted = CountingStore(store.root)
    payload = overview.gather(counted, label="test")
    assert counted.scans == 1
    assert any(item.get("source") == "next_move" for item in payload["attention"]["items"])
    assert any(item.get("source") == "coordination_stall" for item in payload["attention"]["items"])
    sem = web._scan_semaphore(counted)
    acquired = 0
    try:
        while sem.acquire(blocking=False):
            acquired += 1
        assert acquired > 0
        with pytest.raises(web.ScanBusy):
            web.build_attention(web.RootDescriptor(store=counted, label="test"))
    finally:
        for _ in range(acquired):
            sem.release()


@pytest.mark.parametrize("kind", ["timed", "unknown", "outside", "history", "setting"])
def test_every_pilot_item_kind_reaches_both_screens_through_the_real_collector(store, monkeypatch, tmp_path, kind):
    message = _task(store)
    _fixed(monkeypatch, message)
    if kind == "unknown":
        path = store.messages_dir / f"{message.id}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["ts"] = "not-a-time"
        path.write_text(json.dumps(raw), encoding="utf-8")
    elif kind == "history":
        (store.messages_dir / f"{message.id}.json").unlink()
    elif kind == "setting":
        config = store.load_config()
        config["overdue"] = {"next_move_seconds": 0}
        store.config_path.write_text(json.dumps(config), encoding="utf-8")
    elif kind == "outside":
        path = store.messages_dir / f"{message.id}.json"
        raw = json.loads(path.read_text(encoding="utf-8"))
        raw["meta"].update({"broadcast_id": "r1", "audience": "all"})
        path.write_text(json.dumps(raw), encoding="utf-8")
    data = overview.gather(store, label="test")
    entries = [item for item in data["attention"]["items"] if item.get("source") == "next_move"]
    assert len(entries) == 1
    entry = entries[0]
    assert entry["elapsed_check"] is True
    assert (entry["source_label"], entry["severity"]) == ("ELAPSED CHECK", "low")
    expected = {
        "timed": 'elapsed time requiring a check (limit 30m): beta\'s move on "fix login"',
        "unknown": 'elapsed time unknown: beta\'s move on "fix login"',
        "outside": "outside coverage: 1 open moves not timed by this pilot (1 broadcast)",
        "history": "elapsed-time checks incomplete: history unreadable",
        "setting": "elapsed-time checks incomplete: setting invalid",
    }
    assert entry["title"] == expected[kind]
    text = overview.render(data, width=400)
    if kind == "timed":
        assert f"  [low] {expected[kind]} (beta), 2 h" in text
    elif kind in ("unknown", "history", "setting"):
        (line,) = [line for line in text.splitlines() if expected[kind] in line]
        assert not line.endswith(", unknown age") and not line.endswith(", 2 h")
    else:
        assert expected[kind] in text
    encoded_items = json.loads(json.dumps(data))["attention"]["items"]
    assert any(item.get("elapsed_check") is True and item["title"] == expected[kind] for item in encoded_items)
    if kind == "timed":
        assert entry["age_seconds"] == 7200
    assert entry["age_unknown"] is (kind == "unknown")
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is not on PATH; Python wire and overview checks passed")
    payload = tmp_path / "payload.json"
    payload.write_text(json.dumps({"row": {"name": "beta"}, "items": entries}), encoding="utf-8")
    result = subprocess.run(
        [node, "tests/console2_real_payload.mjs", str(payload)], check=True, capture_output=True, text=True
    )
    view = json.loads(result.stdout)
    assert view["greeting"] == "Nothing needs you, but 1 thing needs a check."
    assert any(row["title"] == entry["title"] for row in view["aside"])


def test_a_send_during_a_dashboard_scan_does_not_wait_for_it(store, monkeypatch):
    """#1019 lead decision: the shared checked traversal is unlocked, so a send never waits for a dashboard scan."""
    import threading

    _task(store)
    scanning, release = threading.Event(), threading.Event()
    real_snapshot = store._validated_message_snapshot

    def slow_checked_snapshot(*args, **kwargs):
        if kwargs.get("collect_problems"):
            scanning.set()
            release.wait(30)
        return real_snapshot(*args, **kwargs)

    monkeypatch.setattr(store, "_validated_message_snapshot", slow_checked_snapshot)
    dashboard = threading.Thread(target=web.build_attention, args=(web.RootDescriptor(store=store, label="test"),))
    sent = []
    sender = threading.Thread(target=lambda: sent.append(store.send(sender="beta", recipient="alpha", body="hi")))
    dashboard.start()
    try:
        assert scanning.wait(30), "the dashboard never reached its checked scan"
        sender.start()
        sender.join(5)
        assert sent, "the send waited for the dashboard's scan"
    finally:
        release.set()
        dashboard.join(30)
        if sender.ident is not None:
            sender.join(30)


@pytest.mark.parametrize("cause", ["archived", "missing"])
def test_archived_messages_raise_no_history_line(store, monkeypatch, cause):
    """#1019 lead decision: two archived messages are not unreadable history on the dashboard or the overview;
    a truly missing message file still is (the paired control)."""
    older = [store.send(sender="beta", recipient="alpha", body=f"old {n}") for n in range(2)]
    message = _task(store)
    _fixed(monkeypatch, message)
    if cause == "archived":
        assert len(store.archive_messages_below(message.id)) == 2
    else:
        (store.messages_dir / f"{older[0].id}.json").unlink()
    history = "elapsed-time checks incomplete: history unreadable"
    data = overview.gather(store, label="test")
    titles = [item["title"] for item in data["attention"]["items"] if item.get("source") == "next_move"]
    text = overview.render(data, width=400)
    if cause == "archived":
        assert history not in titles and history not in text
        assert 'elapsed time requiring a check (limit 30m): beta\'s move on "fix login"' in titles
    else:
        assert history in titles and history in text
