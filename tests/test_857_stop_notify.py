"""#857: after a provider safety refusal the seat stops, tells the operator, and a person decides.

The refusal is read only from Codex's own session file. The files here are made up; the record has exactly the
shape of the real one (Codex 0.153.4), with only its texts, names and times replaced.
"""

import contextlib
import copy
import json
import os
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from agenttalk import attention, cli, doctor, overview, supervisor
from agenttalk.wrapper import loop, run, session, usage_park
from agenttalk.wrapper.health import WrapperHealthWriter
from agenttalk.wrapper.obligations import DetectionCommitGate, Resolution, ResolverState
from test_879_safety import GOOD_TURN, SEAT, dead_letters, limit_turn, make_store, notices
from test_usage_park_loop import Clock, Spawner, T0

THREAD = "t-1"
SAID = "This content was flagged for possible cybersecurity risk."
REFUSED_TURN = limit_turn(SAID)
RECORD = {
    "timestamp": "",
    "ordinal": 2349,
    "type": "event_msg",
    "payload": {
        "type": "task_complete",
        "turn_id": "TURN-1",
        "last_agent_message": None,
        "error": {"message": SAID, "codex_error_info": "cyber_policy"},
        "started_at": 1789111051,
        "completed_at": 1789111534,
        "duration_ms": 483054,
        "time_to_first_token_ms": 7706,
    },
}


def stamp(offset=0.0):
    at = datetime.fromtimestamp(time.time() + offset, timezone.utc)
    return at.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def record(offset=0.0, **payload):
    made = copy.deepcopy(RECORD)
    made["timestamp"] = stamp(offset)
    made["payload"].update(payload)
    return made


def coded(value):
    return lambda: [record(error={"message": SAID, "codex_error_info": value})]


def changed(**top):
    return lambda: [{**record(), **top}]


class Codex(Spawner):
    """A stand-in for the program: each launch appends its turn's records to a session file, then prints its turn."""

    def __init__(self, home, *steps, writes=lambda: [record()], thread=THREAD, on_launch=None):
        super().__init__(*steps)
        self.folder = home / "sessions" / "2026" / "12" / "16"
        self.writes, self.thread, self.on_launch, self.prompts = writes, thread, on_launch, []

    def __call__(self, argv, stdin):
        self.prompts.append(" ".join(map(str, argv)) + str(stdin))
        if self.on_launch:
            self.on_launch()
        lines = self.writes()
        if lines is not None:
            self.folder.mkdir(parents=True, exist_ok=True)
            with open(self.folder / f"rollout-2026-12-16T05-00-00-{self.thread}.jsonl", "a", encoding="utf-8") as out:
                out.writelines((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines)
        return super().__call__(argv, stdin)


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex-home"))
    monkeypatch.delenv("AGENTTALK_WRAPPER_GENERATION", raising=False)  # these tests may run inside a seat's own turn
    return tmp_path / "codex-home"


def serve(
    store, spawner, clock, *, polls=10, generation="g1", park=True, state=None, cli_name="codex", persist=None, **more
):
    """The real drive, loop, health writer and notifier; only the program and the clock are fakes."""
    emit = cli._dead_letter_notifier(store, SEAT)
    health = WrapperHealthWriter(store, SEAT, cli_name, mode="wrapper-loop")
    drive = run.make_drive(
        store,
        SEAT,
        cli_name,
        state or session.SessionState(cli=cli_name),
        [cli_name],
        spawn=spawner,
        clock=clock.now,
        render=False,
        usage_limit_park=park,
        health_writer=health,
        rejoin_for=cli._interruption_rejoin_for(store, SEAT, 3),
        persist=persist,
    )
    return loop.run_loop(
        store,
        SEAT,
        drive,
        clock=clock.now,
        sleep=clock.sleep,
        now_iso=clock.iso,
        max_polls=polls,
        wrapper_generation=generation,
        usage_limit_park=park,
        on_health_parked=health.parked,
        on_escalate=lambda info: emit(info, disposed=False),
        on_dead_letter=lambda info: emit(info, disposed=True),
        **more,
    )


def first(store):
    return store.messages_for(SEAT)[0].id


def held(store):
    view = store.usage_limit_park_view(SEAT)
    return view is not None and view["kind"] == "refused" and view["message_id"] == first(store)


def commands(text):
    """The commands in the notice, as a person would copy them: (send it again, close it)."""
    found = re.findall(r": agenttalk (ack --for \S+ --id [\w.-]+(?: --retry)?) \(", text)
    assert len(found) == 2 and found[0].endswith(" --retry") and not found[1].endswith(" --retry")
    return [one.split() for one in found]


def do(store, words):
    return cli.main(["--root", str(store.root), *words])


# ---------------------------------------------------------------- the hold


@pytest.mark.parametrize("resumed", [False, True], ids=["fresh", "resumed"])
@pytest.mark.parametrize("park", [True, False], ids=["limit-wait-on", "limit-wait-off"])
def test_a_refusal_stops_the_seat_until_a_person_acts(tmp_path, home, resumed, park):
    store, clock = make_store(tmp_path, "one", "two"), Clock(T0)
    state = session.SessionState(cli="codex", codex_thread_id=THREAD if resumed else None)
    spawner = Codex(home, REFUSED_TURN)
    for restart in range(5):  # neither a restart nor time sends it again
        serve(store, spawner, clock, polls=20, generation=f"g{restart}", park=park, state=state)
        clock.t += 7 * 86400
    assert spawner.calls == 1
    assert held(store) and store.cursor(SEAT) == "" and store.dead_lettered_count(SEAT) == 0
    assert [m.body for m in store.messages_for(SEAT)] == ["one", "two"]
    assert len(notices(store)) == 1
    assert state.codex_thread_id == THREAD and state.resume_available  # the conversation is kept too


def test_refusals_never_use_up_the_tries_of_a_message(tmp_path, home):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    # Words that count as a bad message, in a continued conversation that does not print its name again.
    worded = limit_turn("This request was blocked by our safety policy.")[1:]
    spawner, state = Codex(home, worded), session.SessionState(cli="codex", codex_thread_id=THREAD)
    for tries in range(1, 31):  # more than any limit for dead letters
        serve(store, spawner, clock, polls=3, state=state)
        assert spawner.calls == tries and held(store)
        assert do(store, ["ack", "--for", SEAT, "--id", first(store), "--retry"]) == 0
    rec = store.attempt_record(SEAT, first(store))
    assert usage_park.disposal_attempts(rec) == 0 and store.dead_lettered_count(SEAT) == 0
    assert rec["ambiguous_failures"] == rec["infra_failures"] == rec["poison_eligible_failures"] == 0
    assert state.codex_thread_id == THREAD and state.resume_available


def test_the_hold_is_the_same_with_the_reply_policy_in_place(tmp_path, home, monkeypatch):
    """Every real seat runs with this gate; by default it only watches."""
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    store, clock, spawner = make_store(tmp_path, "one"), Clock(T0), Codex(home, REFUSED_TURN)
    for generation in ("g1", "g2"):
        gate = DetectionCommitGate.from_environment(store, SEAT, fence=generation)
        serve(store, spawner, clock, polls=20, generation=generation, commit_gate=gate)
    assert spawner.calls == 1 and held(store) and len(notices(store)) == 1


def answered_and_refused(tmp_path, home, monkeypatch):
    """One turn that sends its finished reply and is refused afterwards, under the gate every real seat has."""
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    store = make_store(tmp_path)
    asked = store.send(sender="claude", recipient=SEAT, kind="question", body="one", meta={"request_id": "rq-1"})

    def answer():
        meta = {"in_reply_to": asked.id, "request_id": "rq-1"}
        store.send(sender=SEAT, recipient="claude", kind="message", body="my answer", meta=meta)

    spawner, clock = Codex(home, REFUSED_TURN, on_launch=answer), Clock(T0)
    for generation in ("g1", "g2"):  # the second start finds the reply in the store
        gate = DetectionCommitGate.from_environment(store, SEAT, fence=generation)
        serve(store, spawner, clock, generation=generation, commit_gate=gate)
    return store, spawner, clock


def held_notices(store):
    return [m for m in notices(store) if m.subject.startswith("held for a person")]


def answers(store):
    return [m.body for m in store.messages_for("claude") if (m.meta or {}).get("in_reply_to")]


def test_a_finished_reply_does_not_end_a_refused_request(tmp_path, home, monkeypatch):
    store, spawner, _clock = answered_and_refused(tmp_path, home, monkeypatch)
    assert spawner.calls == 1 and held(store) and store.cursor(SEAT) == ""
    assert len(held_notices(store)) == 1 and answers(store) == ["my answer"]


def test_sending_it_again_ends_the_request_when_its_reply_is_there(tmp_path, home, monkeypatch):
    store, _spawner, clock = answered_and_refused(tmp_path, home, monkeypatch)
    assert do(store, ["ack", "--for", SEAT, "--id", first(store), "--retry"]) == 0
    good = Codex(home, GOOD_TURN, writes=lambda: [])
    gate = DetectionCommitGate.from_environment(store, SEAT, fence="g3")
    serve(store, good, clock, generation="g3", commit_gate=gate)
    assert good.calls == 0  # the request has its answer: a turn would only send a second one
    assert store.cursor(SEAT) == first(store) and answers(store) == ["my answer"] and len(held_notices(store)) == 1


@pytest.mark.parametrize("resumed", [False, True], ids=["fresh", "resumed"])
@pytest.mark.parametrize("said", ["error: refused", "Access is denied."], ids=["failed", "denied"])
def test_a_refusal_wins_over_another_failure_in_the_same_turn(tmp_path, home, said, resumed):
    """A refused turn that also had a failed agenttalk command is held for the refusal, not for that command."""
    store = make_store(tmp_path, "one")
    bus = {
        "type": "item.completed",
        "item": {
            "id": "i1",
            "type": "command_execution",
            "command": "agenttalk reply --from beta -m done",
            "aggregated_output": said,
            "exit_code": 2,
            "status": "failed",
        },
    }
    spawner = Codex(home, [*REFUSED_TURN[:2], bus, *REFUSED_TURN[2:]])
    state = session.SessionState(cli="codex", codex_thread_id=THREAD if resumed else None)
    serve(store, spawner, Clock(T0), polls=20, state=state)
    assert spawner.calls == 1 and held(store)
    assert [m.subject for m in notices(store)] == ["held for a person: provider safety refusal"]


# ---------------------------------------------------------------- what does not count

BIG = "x" * (run._CODEX_TAIL_BYTES if hasattr(run, "_CODEX_TAIL_BYTES") else 1 << 18)
UNCLEAR = {
    "no-file": lambda: None,
    "empty-file": list,
    "older-than-the-turn": lambda: [record(-5)],
    "no-time": changed(timestamp=None),
    "time-without-zone": changed(timestamp="2099-12-16T05:00:00.000"),
    "allowance-code": coded("usage_limit_exceeded"),
    "other-case": coded("Cyber_Policy"),
    "longer-code": coded("cyber_policy_v2"),
    "code-as-list": coded(["cyber_policy"]),
    "code-as-object": coded({"cyber_policy": {}}),
    "code-as-number": coded(1),
    "no-code": lambda: [record(error={"message": "cyber_policy"})],
    "no-error": lambda: [record(error=None)],
    "error-as-text": lambda: [record(error="cyber_policy")],
    "payload-as-list": changed(payload=["task_complete", "cyber_policy"]),
    "other-record-type": changed(type="response_item"),
    "other-event": lambda: [record(type="error", turn_id="task_complete")],
    "too-large": lambda: [record(last_agent_message=BIG)],
    "far-from-the-end": lambda: [record(), {"type": "response_item", "payload": {"text": BIG}}],
    "cut-off-record": lambda: [json.dumps(record())[:-9]],
    "a-later-end-without-it": lambda: [record(), record(error=None)],
    "only-quoted": lambda: [
        {"timestamp": stamp(), "type": "response_item", "payload": {"type": "message", "text": json.dumps(record())}}
    ],
}


def what_happened(store, spawner):
    rec = store.attempt_record(SEAT, first(store)) or {}
    kept = {k: v for k, v in rec.items() if not k.endswith(("_at", "attempt_id")) and k not in ("id", "cursor_before")}
    return (
        spawner.calls,
        kept,
        len(dead_letters(store)),
        bool(store.cursor(SEAT)),
        [m.subject for m in notices(store)],
    )


def outcome_of(root, home, **codex):
    root.mkdir()
    store, spawner = make_store(root, "one"), Codex(home, REFUSED_TURN, **codex)
    serve(store, spawner, Clock(T0), polls=8)
    assert not held(store)
    return what_happened(store, spawner)


@pytest.mark.parametrize("case", UNCLEAR)
def test_anything_unclear_is_handled_as_before(tmp_path, home, case):
    seen = outcome_of(tmp_path / "case", home, writes=UNCLEAR[case])
    assert seen == outcome_of(tmp_path / "plain", tmp_path / "nowhere", writes=lambda: None)
    assert seen[0] == 8  # tried again at every poll


def test_another_conversations_file_is_never_read(tmp_path, home, monkeypatch):
    opened, real = [], open

    def spy(path, *args, **kw):
        opened.append(str(path))
        return real(path, *args, **kw)

    monkeypatch.setattr(run, "open", spy, raising=False)
    assert outcome_of(tmp_path / "case", home, thread="t-2")[0] == 8
    assert not [path for path in opened if "rollout-" in path]


def test_the_file_is_read_only_after_a_failed_turn(tmp_path, home):
    store, spawner = make_store(tmp_path, "one"), Codex(home, GOOD_TURN)
    serve(store, spawner, Clock(T0))
    assert spawner.calls == 1 and store.cursor(SEAT) == first(store) and not notices(store)


def test_a_claude_seat_never_reads_it(tmp_path, home):
    store = make_store(tmp_path, "one")
    failed = [{"type": "result", "subtype": "error_during_execution", "is_error": True, "result": SAID}]
    spawner = Codex(home, failed)
    serve(
        store,
        spawner,
        Clock(T0),
        polls=6,
        cli_name="claude",
        state=session.SessionState(cli="claude", claude_session_id="sid-1", codex_thread_id=THREAD),
    )
    assert spawner.calls == 6 and not held(store)


def test_a_long_conversation_is_still_recognised(tmp_path, home):
    store = make_store(tmp_path, "one")
    older = {"timestamp": stamp(), "type": "response_item", "payload": {"text": BIG}}
    spawner = Codex(home, REFUSED_TURN, writes=lambda: [older, record(-60, error=None), record()])
    serve(store, spawner, Clock(T0))
    assert spawner.calls == 1 and held(store)


# ---------------------------------------------------------------- not covered: handled as before


def test_a_one_time_launch_is_handled_as_before(tmp_path, home):
    store = make_store(tmp_path)
    store.send(sender="claude", recipient=SEAT, kind="question", body="one", meta={"request_id": "rq-1"})
    spawner = Codex(home, REFUSED_TURN)
    serve(store, spawner, Clock(T0), polls=5, only_request_id="rq-1")
    assert spawner.calls == 5 and not notices(store)


# ---------------------------------------------------------------- the person's side


def test_the_notice_says_what_happened_and_holds_both_commands(tmp_path, home):
    store, clock = make_store(tmp_path), Clock(T0)
    store.send(sender="claude", recipient=SEAT, kind="question", subject="check the login", body="one")
    serve(store, Codex(home, REFUSED_TURN), clock)
    (notice,) = notices(store)
    for part in (
        SEAT,
        "refused",
        "safety reasons",
        "cyber_policy",
        first(store),
        "from claude",
        "a person",
        "restart",
    ):
        assert part in notice.body, part
    assert SAID not in notice.body  # never the provider's own text
    assert "check the login" not in notice.subject + notice.body  # and not the words of the refused request
    again, close = commands(notice.body)
    assert again == ["ack", "--for", SEAT, "--id", first(store), "--retry"] and close == again[:-1]


def test_the_advice_is_for_a_person_and_starts_with_the_request(tmp_path, home, capsys):
    store = make_store(tmp_path, "one")
    serve(store, Codex(home, REFUSED_TURN), Clock(T0))
    body = notices(store)[0].body
    order = [body.index(part) for part in ("look at the request", "caused the refusal", "--retry", "close it")]
    assert order == sorted(order)
    with pytest.raises(SystemExit):
        cli.main(["ack", "--help"])
    for text in (body, " ".join(capsys.readouterr().out.split())):
        assert "person decides" in text and "agent must not" in text


def test_send_it_again_gives_one_more_try(tmp_path, home):
    store, clock, state = make_store(tmp_path, "one", "two"), Clock(T0), session.SessionState(cli="codex")
    refused = Codex(home, REFUSED_TURN)
    serve(store, refused, clock, state=state)
    again, _close = commands(notices(store)[0].body)
    assert do(store, again) == 0
    serve(store, refused, clock, polls=20, state=state)
    assert refused.calls == 2 and held(store)  # refused again: held again, said again
    assert len(notices(store)) == 2
    assert do(store, again) == 0
    good = Codex(home, GOOD_TURN, writes=lambda: [record(error=None)])
    serve(store, good, clock, polls=20, state=state)
    assert good.calls == 2 and store.cursor(SEAT) == store.messages_for(SEAT)[-1].id
    assert store.dead_lettered_count(SEAT) == 0 and len(notices(store)) == 2


class Killed(BaseException):
    """The wrapper goes away in the middle of a turn."""


def killed():
    raise Killed


NETWORK = "stream disconnected before completion: error sending request"
ENDINGS = {
    "refused": {},
    "other-failure": {"writes": lambda: [record(error=None)]},
    "network": {"writes": lambda: [record(error=None)], "steps": limit_turn(NETWORK)},
    "allowance-used-up": {"writes": coded("usage_limit_exceeded"), "steps": limit_turn()},
    "killed": {"on_launch": killed},
}


@pytest.mark.parametrize("park", [True, False], ids=["limit-wait-on", "limit-wait-off"])
@pytest.mark.parametrize("ending", ENDINGS)
def test_one_call_gives_exactly_one_turn_however_it_ends(tmp_path, home, ending, park):
    # The clock agrees with the records' times: the first refusal is older than the allowed turn, so not its end.
    store, clock, state = make_store(tmp_path, "one", "two"), Clock(time.time()), session.SessionState(cli="codex")
    serve(store, Codex(home, REFUSED_TURN), clock, park=park, state=state)
    again = ["ack", "--for", SEAT, "--id", first(store), "--retry"]
    assert do(store, again) == 0
    assert do(store, again) == 1  # the call is not used yet: a second one does not add a try
    options = dict(ENDINGS[ending])
    spawner = Codex(home, options.pop("steps", REFUSED_TURN), **options)
    for generation in ("g2", "g3", "g4"):
        with contextlib.suppress(Killed):
            serve(store, spawner, clock, polls=20, generation=generation, park=park, state=state)
        clock.t += 7 * 86400
    assert len(spawner.prompts) == 1 and held(store)
    assert store.cursor(SEAT) == "" and store.dead_lettered_count(SEAT) == 0
    second = notices(store)[1:]
    assert [m.subject for m in second] == ["held for a person: provider safety refusal"]
    assert ("This time" in second[0].body) == (ending != "refused")
    assert ("it was the network" in second[0].body) == (ending == "network")
    assert NETWORK not in second[0].body  # never the provider's own text


def test_the_one_turn_is_used_up_in_the_saved_state_before_it_starts(tmp_path, home):
    """The computer stops in the middle of the allowed turn: what is on the disk at that moment decides."""
    store, clock, stopped = make_store(tmp_path, "one"), Clock(T0), tmp_path / "after-the-stop"
    serve(store, Codex(home, REFUSED_TURN), clock)
    assert do(store, ["ack", "--for", SEAT, "--id", first(store), "--retry"]) == 0
    assert store.attempt_record(SEAT, first(store))["send_again"] is True

    def stop():
        shutil.copytree(store.root, stopped)

    serve(store, Codex(home, REFUSED_TURN, on_launch=stop), clock)
    after = type(store)(stopped)
    saved = after.attempt_record(SEAT, first(after))
    assert saved["in_progress"] and "send_again" not in saved
    spawner = Codex(home, GOOD_TURN, writes=lambda: [])
    for generation in ("g2", "g3"):
        serve(after, spawner, clock, polls=20, generation=generation)
        clock.t += 7 * 86400
    assert spawner.prompts == [] and held(after) and after.cursor(SEAT) == ""
    assert len(notices(after)) == 2


def test_a_stopped_turn_is_not_blamed_on_the_network_fault_before_it(tmp_path, home):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    for ending in ("network", "killed"):
        assert do(store, ["ack", "--for", SEAT, "--id", first(store), "--retry"]) == 0
        options = dict(ENDINGS[ending])
        spawner = Codex(home, options.pop("steps", REFUSED_TURN), **options)
        for generation in ("g2", "g3"):
            with contextlib.suppress(Killed):
                serve(store, spawner, clock, generation=f"{ending}-{generation}")
    _refused, network, stopped = [m.body for m in notices(store)]
    assert "it was the network" in network and "ended in another way" in stopped


def test_a_second_call_while_the_turn_runs_is_refused(tmp_path, home):
    store, clock, codes = make_store(tmp_path, "one"), Clock(T0), []
    serve(store, Codex(home, REFUSED_TURN), clock)
    again = ["ack", "--for", SEAT, "--id", first(store), "--retry"]
    assert do(store, again) == 0
    spawner = Codex(home, REFUSED_TURN, on_launch=lambda: codes.append(do(store, again)))
    serve(store, spawner, clock, polls=20)
    assert codes == [1] and spawner.calls == 1 and held(store)


def test_the_next_notice_counts_the_refusals_and_the_tries(tmp_path, home, monkeypatch):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    monkeypatch.setattr(cli, "_iso_now", clock.iso)
    again, expected = ["ack", "--for", SEAT, "--id", first(store), "--retry"], []
    for _tries in range(3):
        refused = usage_park.format_epoch(clock.t)
        serve(store, Codex(home, REFUSED_TURN), clock, polls=1)
        clock.t += 3600
        expected.append((refused, usage_park.format_epoch(clock.t)))
        assert do(store, again) == 0
        clock.t += 3600
    one, two, three = [m.body for m in notices(store)]
    assert "sent again" not in one
    (r1, s1), (r2, s2), (r3, _) = expected
    assert f"refused 2 time(s) ({r1}, {r2}) and sent again 1 time(s) ({s1})" in two
    assert f"refused 3 time(s) ({r1}, {r2}, {r3}) and sent again 2 time(s) ({s1}, {s2})" in three


def test_a_managed_lead_loop_seat_lets_only_the_close_command_through(tmp_path, home, capsys):
    store, clock = make_store(tmp_path, "one", "two"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    store.set_managed_lead_loop(SEAT)
    assert store.acquire_lead_loop_lease(SEAT, owner_pid=os.getpid())
    again, close = commands(notices(store)[0].body)
    last = store.messages_for(SEAT)[-1].id
    before = store.attempt_record(SEAT, first(store))
    thread = [*close, "--to-request", "rq-1"]
    for other in (again, thread, ["ack", "--for", SEAT], ["ack", "--for", SEAT, "--id", last]):
        assert do(store, other) == 7 and store.cursor(SEAT) == ""  # its mailbox stays its own
    assert store.attempt_record(SEAT, first(store)) == before
    assert do(store, close) == 0 and store.cursor(SEAT) == first(store)
    assert do(store, ["ack", "--for", SEAT, "--id", last]) == 7


def test_close_it_moves_on_to_the_next_request(tmp_path, home):
    store, clock = make_store(tmp_path, "one", "two"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    again, close = commands(notices(store)[0].body)
    assert do(store, close) == 0
    assert do(store, again) == 1  # closed is closed
    good = Codex(home, GOOD_TURN, writes=lambda: [])
    serve(store, good, clock)
    assert good.calls == 1 and "two" in good.prompts[0]
    assert store.cursor(SEAT) == store.messages_for(SEAT)[-1].id and store.dead_lettered_count(SEAT) == 0


@pytest.mark.parametrize("args", [["--id", "20260101-000000-000000-AAAA"], []], ids=["other-id", "no-id"])
def test_retry_touches_nothing_but_the_held_request(tmp_path, home, capsys, args):
    store = make_store(tmp_path, "one")
    serve(store, Codex(home, REFUSED_TURN), Clock(T0))
    before = store.attempt_record(SEAT, first(store))
    assert do(store, ["ack", "--for", SEAT, *args, "--retry"]) == 1
    assert "nothing was changed" in capsys.readouterr().err
    assert store.attempt_record(SEAT, first(store)) == before and store.cursor(SEAT) == ""


def test_retry_does_not_shorten_the_wait_for_an_allowance(tmp_path, home):
    store = make_store(tmp_path, "one")
    serve(store, Codex(home, limit_turn(), writes=coded("usage_limit_exceeded")), Clock(T0))
    before = store.attempt_record(SEAT, first(store))
    assert before["park_kind"] == "throttled"
    assert do(store, ["ack", "--for", SEAT, "--id", first(store), "--retry"]) == 1
    assert store.attempt_record(SEAT, first(store)) == before


def test_a_draft_is_kept_through_the_hold_and_the_next_try(tmp_path, home):
    store, clock, state = make_store(tmp_path, "one"), Clock(T0), session.SessionState(cli="codex")
    draft = store.state_dir / "reply-drafts" / SEAT / f"{first(store)}.md"
    serve(
        store,
        Codex(home, REFUSED_TURN, on_launch=lambda: draft.write_text("my answer", encoding="utf-8")),
        clock,
        polls=20,
        state=state,
    )
    assert draft.read_text(encoding="utf-8") == "my answer"
    assert do(store, ["ack", "--for", SEAT, "--id", first(store), "--retry"]) == 0
    seen, kept = [], draft.with_suffix(".interrupted.md")
    spawner = Codex(home, GOOD_TURN, writes=lambda: [], on_launch=lambda: seen.append(kept.read_text(encoding="utf-8")))
    serve(store, spawner, clock, state=state)
    assert seen == ["my answer"] and str(kept) in spawner.prompts[0]
    assert "refused by the AI provider" in spawner.prompts[0] and "not rejected" not in spawner.prompts[0]


# ---------------------------------------------------------------- the saved state (the maintainers' seven points)


RETRY = ["ack", "--for", SEAT, "--id"]


def allow(store):
    """A person lets the held request go on once more."""
    return do(store, [*RETRY, first(store), "--retry"])


class Unreadable:
    """Another program has the seat's attempt file open: the next ``times`` reads of it fail."""

    def __init__(self, monkeypatch):
        self.times, real = 0, Path.read_text

        def read_text(path, *args, **kwargs):
            if path.parent.name == "dead-letter-attempts" and self.times > 0:
                self.times -= 1
                raise PermissionError(13, "the file is in use", str(path))
            return real(path, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read_text)
        monkeypatch.setattr(time, "sleep", lambda _seconds: None)


def test_point_1_a_refusal_is_not_forgotten_when_saving_it_fails_once(tmp_path, home, monkeypatch):
    store, file = make_store(tmp_path, "one"), Unreadable(monkeypatch)
    spawner = Codex(home, REFUSED_TURN, on_launch=lambda: setattr(file, "times", 1))
    serve(store, spawner, Clock(T0), polls=20)
    assert spawner.calls == 1 and held(store) and len(notices(store)) == 1


def test_point_1_a_refusal_is_held_when_the_file_was_lost_during_the_turn(tmp_path, home):
    store = make_store(tmp_path, "one")
    spawner = Codex(home, REFUSED_TURN, on_launch=lambda: store._attempts_path(SEAT).unlink())
    serve(store, spawner, Clock(T0), polls=20)
    assert spawner.calls == 1 and held(store) and len(notices(store)) == 1


def test_point_1_the_wrapper_stops_when_the_refusal_cannot_be_saved(tmp_path, home, monkeypatch):
    store, file, clock = make_store(tmp_path, "one"), Unreadable(monkeypatch), Clock(T0)
    state = session.SessionState(cli="codex", codex_thread_id=THREAD)
    spawner = Codex(home, REFUSED_TURN, on_launch=lambda: setattr(file, "times", 10**6))
    with pytest.raises(OSError, match="could not be saved.*not started again"):
        serve(store, spawner, clock, polls=20, state=state)
    assert spawner.calls == 1 and file.times > 0
    file.times = 0  # the other program has let go: the next start finds the refusal, and starts nothing
    serve(store, spawner, clock, polls=20, state=state, generation="g2")
    assert spawner.calls == 1 and held(store) and len(notices(store)) == 1


@pytest.mark.parametrize("missed", ["record_no_admission_success", "finalize"])
def test_point_2_an_allowed_turn_that_went_well_is_only_saved_again(tmp_path, home, monkeypatch, missed):
    """A valid policy file that names no grade for this seat; one failed read while the success is saved."""
    policy = tmp_path / "policy.json"
    policy.write_text('{"schema_version": 1, "agents": {}}', encoding="utf-8")
    monkeypatch.setenv("AGENTTALK_COMMIT_GATE_POLICY", str(policy))
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    gate = DetectionCommitGate.from_environment(store, SEAT, fence="g1")
    serve(store, Codex(home, REFUSED_TURN), clock, commit_gate=gate)
    assert held(store) and allow(store) == 0
    real, seen = getattr(DetectionCommitGate, missed), []

    def once(self, *args, **kwargs):
        seen.append(store.attempt_record(SEAT, first(store)))
        if len(seen) == 1:
            return Resolution(ResolverState.BLOCKED, "the ledger could not be read")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(DetectionCommitGate, missed, once)
    good = Codex(home, GOOD_TURN, writes=lambda: [])
    serve(store, good, clock, polls=20, commit_gate=gate)
    assert good.calls == 1 and store.cursor(SEAT) == first(store) and len(notices(store)) == 1
    # While only the saving is repeated, the permission is used up and the request still counts as a refused one.
    assert len(seen) == 2 and "send_again" not in seen[1] and seen[1]["park_kind"] == "refused"


@pytest.mark.parametrize("turn", ["first", "resumed", "allowed"])
def test_point_3_a_refusal_is_found_after_a_crash_before_it_was_saved(tmp_path, home, turn):
    """The provider's record is there, the wrapper is gone before it noted the failure."""
    store, clock, saved = make_store(tmp_path, "one"), Clock(T0), []
    if turn == "allowed":
        serve(store, Codex(home, REFUSED_TURN), clock)
        assert allow(store) == 0

    class Dies(Codex):
        def __call__(self, argv, stdin):
            lines = super().__call__(argv, stdin)

            def printed():
                yield lines[0]  # the conversation's name; then the wrapper stops
                raise Killed

            return printed()

    thread = None if turn == "first" else THREAD
    before, spawner = session.SessionState(cli="codex", codex_thread_id=thread), Dies(home, REFUSED_TURN)
    with pytest.raises(Killed):
        serve(store, spawner, clock, state=before, persist=lambda st: saved.append(copy.deepcopy(st)))
    assert store.attempt_record(SEAT, first(store))["in_progress"]
    after = Codex(home, GOOD_TURN, writes=lambda: [])
    serve(store, after, clock, polls=20, state=saved[-1], generation="g2")
    assert spawner.calls == 1 and after.calls == 0 and held(store)
    refusals = 2 if turn == "allowed" else 1
    rec = store.attempt_record(SEAT, first(store))
    assert len(notices(store)) == len(rec["refused_at"]) == refusals and all(rec["refused_at"])


@pytest.mark.parametrize("fault", [OSError, RuntimeError])
def test_an_early_save_that_fails_neither_ends_nor_repeats_the_turn(tmp_path, home, capsys, fault):
    """An ordinary turn in a new conversation: saving its name early is only a help for a later crash."""
    store, good, saves = make_store(tmp_path, "one"), Codex(home, GOOD_TURN, writes=lambda: []), []

    def persist(state):
        saves.append(state.codex_thread_id)
        if len(saves) == 1:
            raise fault("the file is in use")

    serve(store, good, Clock(T0), polls=20, persist=persist)
    assert good.calls == 1 and store.cursor(SEAT) == first(store) and not notices(store)
    assert len(saves) >= 2 and set(saves) == {THREAD}  # noted, and saved again at the normal place
    assert "the file is in use" in capsys.readouterr().err


def test_point_4_a_replaced_wrapper_cannot_use_the_permission_a_second_time(tmp_path, home, monkeypatch):
    """Wrapper A stops just before it notes its start; B takes over and uses the permission; then A goes on."""
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    assert allow(store) == 0
    a, b, real = Codex(home, REFUSED_TURN), Codex(home, REFUSED_TURN), store.record_attempt_start

    def paused(*args, **kwargs):
        monkeypatch.setattr(store, "record_attempt_start", real)
        serve(store, b, Clock(T0), generation="g-b")
        return real(*args, **kwargs)

    monkeypatch.setattr(store, "record_attempt_start", paused)
    serve(store, a, clock, generation="g-a")
    assert (a.calls, b.calls) == (0, 1) and held(store)


def test_point_4_only_the_wrapper_that_owns_the_seat_uses_the_permission(tmp_path, home):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    assert allow(store) == 0
    run.claim_wrapper_ownership(store, SEAT, "g-new")
    old, new = Codex(home, REFUSED_TURN), Codex(home, REFUSED_TURN)
    serve(store, old, clock, generation="g-old")
    assert old.calls == 0 and store.attempt_record(SEAT, first(store))["send_again"] is True
    serve(store, new, clock, generation="g-new")
    assert new.calls == 1 and held(store)


def test_point_4_a_permission_is_not_lost_while_the_wrapper_writes(tmp_path, home, monkeypatch):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    real, person = store._write_attempts, threading.Thread(target=allow, args=(type(store)(store.root),))

    def slow(*args):
        person.start()  # the person calls between the wrapper's read and its write
        person.join(1)
        real(*args)

    monkeypatch.setattr(store, "_write_attempts", slow)
    store.mark_usage_notice(SEAT, first(store), routed=True, next_at_epoch=None)
    person.join(30)
    rec = store.attempt_record(SEAT, first(store))
    assert rec["send_again"] is True and rec["notice_tries"] == 2


@pytest.mark.parametrize("value", ["false", "true", 1], ids=["text-false", "text-true", "number"])
def test_point_5_only_exactly_true_is_a_permission(tmp_path, home, value):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    data = store.dead_letter_attempts(SEAT)
    data["messages"][first(store)]["send_again"] = value
    store._write_attempts(SEAT, data)
    spawner = Codex(home, REFUSED_TURN)
    serve(store, spawner, clock)
    assert spawner.calls == 0 and held(store)
    assert allow(store) == 0 and store.attempt_record(SEAT, first(store))["send_again"] is True


def test_point_5_a_file_that_cannot_be_read_for_a_moment_is_not_an_empty_one(tmp_path, home, monkeypatch):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    file, spawner = Unreadable(monkeypatch), Codex(home, REFUSED_TURN)
    file.times = 8
    serve(store, spawner, clock, generation="g2")
    assert file.times == 0 and spawner.calls == 0 and held(store) and len(notices(store)) == 1


def test_point_6_a_seat_cannot_allow_its_own_retry(tmp_path, home, monkeypatch, capsys):
    store, clock = make_store(tmp_path, "one"), Clock(T0)
    serve(store, Codex(home, REFUSED_TURN), clock)
    before = store.attempt_record(SEAT, first(store))
    with monkeypatch.context() as inside:
        inside.setenv("AGENTTALK_WRAPPER_GENERATION", "g1")  # a managed turn always has it
        assert allow(store) == 1
    assert "a person decides" in capsys.readouterr().err
    assert store.attempt_record(SEAT, first(store)) == before
    assert allow(store) == 0


def test_a_notice_that_reached_nobody_is_tried_once_more_at_the_next_start(tmp_path, home, monkeypatch):
    store, clock, tries = make_store(tmp_path, "one"), Clock(T0), []
    monkeypatch.setattr(cli, "_send_usage_limit_notice", lambda *_args: tries.append(1) and False)
    monkeypatch.setattr(clock, "sleep", lambda _seconds: setattr(clock, "t", clock.t + 600))  # ten minutes a look
    spawner = Codex(home, REFUSED_TURN)
    for start, expected in enumerate((4, 5, 6)):
        serve(store, spawner, clock, polls=20, generation=f"g{start}")
        clock.t += 86400
        assert len(tries) == expected
    assert spawner.calls == 1 and held(store)


# ---------------------------------------------------------------- where it shows


def test_status_health_and_the_other_screens_show_the_hold(tmp_path, home, capsys):
    store = make_store(tmp_path, "one")
    serve(store, Codex(home, REFUSED_TURN), Clock(T0))
    health = json.loads((store.state_dir / f"{SEAT}.health.json").read_text(encoding="utf-8"))
    assert health["reason_code"] == "provider_refusal_held"
    assert do(store, ["status"]) == 0
    assert "held_for_person(provider_refusal)" in capsys.readouterr().out
    view = store.usage_limit_park_view(SEAT)
    assert view["next_try_epoch"] is None and view["wake_epoch"] is None
    line = usage_park.park_text(view)
    assert "held for a person" in line and "limit" not in line and "tries again" not in line
    (item,) = attention.usage_limit_park_items([{**view, "agent": SEAT}])
    assert "by itself" in item["why_it_matters"] and "limit" not in item["title"] + item["why_it_matters"]
    assert commands(item["recommendation"])
    check = doctor._check_usage_limit_parks(store)
    assert check.status == "warn" and "held for a person" in check.details and "--retry" in check.fix
    assert "tries again by itself" not in check.fix
    assert supervisor._usage_limit_park_row(view)["kind"] == "refused"
    assert overview.usage_park.park_text(view) == line


def test_a_stopped_wrapper_is_still_shown_as_not_responding(tmp_path, home):
    store = make_store(tmp_path, "one")
    serve(store, Codex(home, REFUSED_TURN), Clock(T0))
    view = store.usage_limit_park_view(SEAT, now_epoch=time.time() + 3600)
    assert "wrapper not responding" in usage_park.park_text(view)
    assert cli._usage_limit_park_flag(view) == "held_for_person(provider_refusal,wrapper_not_responding)"
