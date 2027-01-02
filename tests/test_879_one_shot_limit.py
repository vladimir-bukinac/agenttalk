import pytest

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop, run, session, usage_park
from test_usage_park_loop import Clock, Spawner, case1


CODEX_ERROR = (
    "You’ve hit your usage limit. Visit https://chatgpt.com/settings/usage to purchase more credits "
    "or try again at Nov 22nd, 2026 1:23 PM."
)
CODEX_EVENTS = [
    {"type": "turn.started"},
    {"type": "error", "message": CODEX_ERROR},
    {"type": "turn.failed", "error": {"message": CODEX_ERROR}},
]


def setup_store(tmp_path, same=False):
    store = Store(tmp_path)
    store.init(["lead", "beta", "alpha"])
    store.set_role("lead", "lead")
    asker = "lead" if same else "alpha"
    msg = store.send(sender=asker, recipient="beta", kind="question", body="question", meta={"request_id": "rq1"})
    return store, asker, msg


def run_one(store, drive, *, enabled=True, notices=None, polls=4):
    clock = Clock(1788900000)
    return loop.run_loop(  # no-gate: exercises the unchecked one-shot path
        store,
        "beta",
        drive,
        only_request_id="rq1",
        max_polls=polls,
        clock=clock.now,
        sleep=clock.sleep,
        heartbeat=lambda: None,
        usage_limit_park=enabled,
        on_one_shot_unsent=(notices if notices is not None else []).append,
    )


@pytest.mark.parametrize("provider,events", [("claude", case1), ("codex", lambda: CODEX_EVENTS)])
@pytest.mark.parametrize("same", [False, True])
def test_recognized_limit_ends_one_shot_and_next_start_can_answer(tmp_path, provider, events, same):
    store, asker, msg = setup_store(tmp_path, same)
    spawner = Spawner(events())
    clock = Clock(1788900000)
    state = session.SessionState(cli=provider, claude_session_id="sid-1" if provider == "claude" else None)
    drive = run.make_drive(
        store,
        "beta",
        provider,
        state,
        [provider],
        spawn=spawner,
        clock=clock.now,
        render=False,
        heartbeat=lambda: None,
        usage_limit_park=True,
        one_shot=True,
    )
    reasons = []
    assert run_one(store, drive, notices=reasons) == 0
    assert spawner.calls == 1
    assert reasons == ["usage_limit_one_shot"]
    assert store.thread_seen("beta", "rq1") != msg.id
    for recipient in {asker, "lead"}:
        notes = [m for m in store.messages_for(recipient) if m.kind == "note"]
        assert len(notes) == 1
        assert "beta" in notes[0].body and "rq1" in notes[0].body
        assert "allowance" in notes[0].body and "new start" in notes[0].body
        assert "request_id" not in notes[0].meta

    calls = []

    def answer(record):
        calls.append(record["id"])
        store.send(sender="beta", recipient=asker, kind="message", body="answer", meta={"request_id": "rq1"})
        return True

    assert run_one(store, answer) == 1
    assert calls == [msg.id]
    assert store.thread_seen("beta", "rq1") == msg.id


def test_notice_failure_is_logged_without_retried_model_call(tmp_path, monkeypatch, capsys):
    store, _, _ = setup_store(tmp_path)
    actual_send = store.send

    def send(**kw):
        if kw.get("kind") == "note" and kw.get("recipient") == "alpha":
            raise OSError("unavailable")
        return actual_send(**kw)

    monkeypatch.setattr(store, "send", send)
    calls = []

    def fail(record):
        calls.append(record["id"])
        return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_INFRA, limit_fact=usage_park.FACT_USAGE_LIMIT)

    run_one(store, fail)
    assert len(calls) == 1
    assert "alpha" in capsys.readouterr().err
    assert len([m for m in store.messages_for("lead") if m.kind == "note"]) == 1


def test_missing_lead_is_reported_and_asker_is_still_told(tmp_path, capsys):
    store = Store(tmp_path)
    store.init(["beta", "alpha"])
    store.send(sender="alpha", recipient="beta", kind="question", body="question", meta={"request_id": "rq1"})
    run_one(
        store,
        lambda record: loop.DriveOutcome(
            ok=False, failure_class=loop.CLASS_INFRA, limit_fact=usage_park.FACT_USAGE_LIMIT
        ),
    )
    assert "could not notify lead" in capsys.readouterr().err
    assert len([m for m in store.messages_for("alpha") if m.kind == "note"]) == 1


@pytest.mark.parametrize(
    "enabled,fact",
    [
        (False, usage_park.FACT_USAGE_LIMIT),
        (True, usage_park.FACT_OVERLOADED),
        (True, usage_park.FACT_THROTTLED),
        (True, None),
    ],
)
def test_switch_off_and_busy_service_keep_retrying(tmp_path, enabled, fact):
    store, _, _ = setup_store(tmp_path)
    calls = []

    def fail(record):
        calls.append(record["id"])
        return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_INFRA, limit_fact=fact)

    run_one(store, fail, enabled=enabled)
    assert len(calls) > 1


@pytest.mark.parametrize("provider,events", [("claude", case1), ("codex", lambda: CODEX_EVENTS)])
def test_real_stream_switch_off_keeps_retrying(tmp_path, monkeypatch, provider, events):
    monkeypatch.setenv("AGENTTALK_STOP_RETRIES_AT_LIMIT", "0")
    store, _, _ = setup_store(tmp_path)
    spawner = Spawner(events())
    clock = Clock(1788900000)
    state = session.SessionState(cli=provider, claude_session_id="sid-1" if provider == "claude" else None)
    drive = run.make_drive(
        store,
        "beta",
        provider,
        state,
        [provider],
        spawn=spawner,
        clock=clock.now,
        render=False,
        heartbeat=lambda: None,
        one_shot=True,
    )
    loop.run_loop(  # no-gate: exercises the unchecked one-shot path
        store,
        "beta",
        drive,
        only_request_id="rq1",
        max_polls=3,
        clock=clock.now,
        sleep=clock.sleep,
        heartbeat=lambda: None,
    )
    assert spawner.calls > 1
    assert not [m for m in store.messages_for("lead") if m.kind == "note"]


def test_real_overloaded_service_keeps_retrying(tmp_path):
    store, _, _ = setup_store(tmp_path)
    spawner = Spawner(
        [{"type": "result", "subtype": "error_during_execution", "is_error": True, "api_error_status": 529}]
    )
    clock = Clock(1788900000)
    state = session.SessionState(cli="claude", claude_session_id="sid-1")
    drive = run.make_drive(
        store,
        "beta",
        "claude",
        state,
        ["claude"],
        spawn=spawner,
        clock=clock.now,
        render=False,
        heartbeat=lambda: None,
        one_shot=True,
    )
    run_one(store, drive)
    assert spawner.calls > 1
    assert not [m for m in store.messages_for("lead") if m.kind == "note"]


def test_unrecognized_codex_limit_wording_keeps_retrying(tmp_path):
    store, _, _ = setup_store(tmp_path)
    unknown = "You've hit your usage limit. Some other wording."
    spawner = Spawner([{"type": "turn.started"}, {"type": "turn.failed", "error": {"message": unknown}}])
    clock = Clock(1788900000)
    drive = run.make_drive(
        store,
        "beta",
        "codex",
        session.SessionState(cli="codex"),
        ["codex"],
        spawn=spawner,
        clock=clock.now,
        render=False,
        heartbeat=lambda: None,
        one_shot=True,
    )
    run_one(store, drive)
    assert spawner.calls > 1


def test_cli_reports_specific_reason_and_leaves_request_unseen(tmp_path, monkeypatch):
    store, _, msg = setup_store(tmp_path)
    seen = []

    class Lifecycle:
        def runtime_transition(self, *args, **kwargs):
            pass

        def wrapper_exited(self, code, *, reason):
            seen.append((code, reason))

    def make_drive(*args, **kwargs):
        assert kwargs["one_shot"] is True
        return lambda record: loop.DriveOutcome(
            ok=False, failure_class=loop.CLASS_INFRA, limit_fact=usage_park.FACT_USAGE_LIMIT
        )

    monkeypatch.setattr(run, "make_drive", make_drive)
    rc = cli._wrap_loop_mode(
        store,
        "beta",
        cli="codex",
        base_argv=["codex"],
        sender="beta",
        min_interval=0,
        render=False,
        one_shot_request_id="rq1",
        lifecycle_log=Lifecycle(),
    )
    assert rc == 1 and seen[-1] == (1, "usage_limit_one_shot")
    assert store.thread_seen("beta", "rq1") != msg.id
