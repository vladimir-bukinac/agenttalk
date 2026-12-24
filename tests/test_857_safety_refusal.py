"""#857: after a provider safety refusal (exactly cyber_policy in the seat's own Codex session file, this
turn only) the request is set aside at once as a dead letter, the lead is told in plain words, and a
person decides with the existing requeue command."""

import json
import time
from datetime import datetime, timezone

import pytest

from agenttalk import cli
from agenttalk.wrapper.obligations import DetectionCommitGate
from test_879_safety import GOOD_TURN, SEAT, make_store, notices, serve
from test_usage_park_loop import Clock, Spawner, T0

# Made-up provider words: none of them may reach the notice.
PROVIDER_TEXT = "Provider words 8c1f: this request was flagged"


def refused_turn():
    return [
        {"type": "thread.started", "thread_id": "t-1"},
        {"type": "turn.started"},
        {"type": "error", "message": PROVIDER_TEXT},
        {"type": "turn.failed", "error": {"message": PROVIDER_TEXT}},
    ]


def stamp(seconds_ago=0.0):
    when = datetime.fromtimestamp(time.time() - seconds_ago, tz=timezone.utc)
    return when.isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Codex(Spawner):
    """Like Codex, writes each turn's end record to the session file of its thread before it answers."""

    def __init__(self, home, *steps, code="cyber_policy", thread="t-1", seconds_ago=0.0, writes=1):
        super().__init__(*steps)
        self.home, self.code, self.thread, self.seconds_ago, self.writes = home, code, thread, seconds_ago, writes

    def __call__(self, argv, stdin):
        if self.calls < self.writes:
            day = self.home / "sessions" / "2026" / "12" / "24"
            day.mkdir(parents=True, exist_ok=True)
            path = day / f"rollout-2026-12-24T15-00-00-{self.thread}.jsonl"
            lines = (
                []
                if path.exists()
                else [{"timestamp": stamp(), "type": "session_meta", "payload": {"id": self.thread}}]
            )
            error = None if self.code is None else {"codex_error_info": self.code}
            lines.append(
                {
                    "timestamp": stamp(self.seconds_ago),
                    "type": "event_msg",
                    "payload": {"type": "task_complete", "last_agent_message": None, "error": error},
                }
            )
            with path.open("a", encoding="utf-8") as fh:
                fh.writelines(json.dumps(line) + "\n" for line in lines)
        return super().__call__(argv, stdin)


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "codex-home"
    monkeypatch.setenv("CODEX_HOME", str(path))
    return path


@pytest.mark.parametrize("resumed", [False, True], ids=["fresh", "resumed"])
def test_a_safety_refusal_is_set_aside_at_once_and_a_person_decides(tmp_path, home, resumed):
    from agenttalk.wrapper import session

    store, clock = make_store(tmp_path / "store", "one", "two"), Clock(T0)
    first = store.messages_for(SEAT)[0].id
    state = session.SessionState(cli="codex", codex_thread_id="t-1" if resumed else None)
    codex = Codex(home, refused_turn(), GOOD_TURN)
    serve(store, codex, clock, polls=20, state=state)
    assert codex.calls == 2  # one try for each task, never a second
    assert [d["message_id"] for d in store.list_dead_letters(SEAT)] == [first]
    assert store.cursor(SEAT) == store.messages_for(SEAT)[-1].id  # the next task was done
    told = [m.body for m in notices(store)]
    assert len(told) == 1
    assert "refused this request for safety reasons" in told[0]
    assert f"agenttalk dead-letter show --agent {SEAT} --id {first}" in told[0]
    assert f"agenttalk dead-letter requeue --agent {SEAT} --id {first}" in told[0]
    assert f"agenttalk session fresh --for {SEAT} --reason" in told[0]
    assert PROVIDER_TEXT not in told[0] and "8c1f" not in told[0]
    assert (
        cli.main(
            [
                "--root",
                str(tmp_path / "store"),
                "dead-letter",
                "requeue",
                "--from",
                "claude",
                "--agent",
                SEAT,
                "--id",
                first,
            ]
        )
        == 0
    )
    again = Codex(home, GOOD_TURN, writes=0)
    serve(store, again, clock, polls=12, state=state, generation="g2")
    assert again.calls == 1  # the person's one new turn
    assert store.dead_lettered_count(SEAT) == 1


@pytest.mark.parametrize("case", ["no-file", "no-code", "other-code", "old-record", "other-thread"])
def test_without_the_exact_code_from_this_turn_the_seat_behaves_as_today(tmp_path, home, case):
    store, clock = make_store(tmp_path / "store", "one", "two"), Clock(T0)
    options = {
        "no-file": {"writes": 0},
        "no-code": {"code": None},
        "other-code": {"code": "bad_request"},
        "old-record": {"seconds_ago": 3600.0},
        "other-thread": {"thread": "t-2"},
    }[case]
    codex = Codex(home, refused_turn(), GOOD_TURN, **options)
    serve(store, codex, clock, polls=20)
    assert codex.calls == 3  # the refused task was tried again
    assert store.dead_lettered_count(SEAT) == 0
    assert store.cursor(SEAT) == store.messages_for(SEAT)[-1].id


def test_a_checked_seat_also_sets_the_refused_request_aside_at_once(tmp_path, home, monkeypatch):
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    store, clock = make_store(tmp_path / "store", "one", "two"), Clock(T0)
    first = store.messages_for(SEAT)[0].id
    gate = DetectionCommitGate.from_environment(store, SEAT, fence="g1")
    codex = Codex(home, refused_turn(), GOOD_TURN)
    serve(store, codex, clock, polls=20, gate=gate)
    assert codex.calls == 2
    assert [d["message_id"] for d in store.list_dead_letters(SEAT)] == [first]
