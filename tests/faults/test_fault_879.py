"""#879 fault trial: a one-off Codex agent whose allowance is used up keeps asking Codex.

A long-running Codex agent that reads Codex's own "You've hit your usage limit ... try again at ..." sentence asks
once, keeps its order and waits (tests/test_879_safety.py). A one-off agent (started for one request with `agenttalk
wrap --one-shot --to-request <id>`) should do the same: one call, then stop and keep the order for later, because
every further call is refused by the provider and may count against the account. On a495d8e4 it calls Codex again and
again in the same run, with a pause of at most 2 seconds between calls, until the run's time limit.

The stand-in for Codex answers every call with the exact words Codex wrote on 9 December 2026. The clock and sleep are
fakes, so no real time passes; the run gets the same bounds as the real one-off start in cli.py (one turn, 30
minutes).
"""

import json

from agenttalk.store import Store
from agenttalk.wrapper import loop, run, session

SEAT = "beta"
REAL = (
    "You've hit your usage limit. Visit https://chatgpt.com/settings/usage to purchase more credits "
    "or try again at Dec 12th, 2026 10:23 AM."
)
T0 = 1788900000.0  # 2026-09-08, before the reset time Codex names


class FakeClock:
    def __init__(self, t: float) -> None:
        self.t = t
        self.sleeps: list[float] = []

    def now(self) -> float:
        return self.t

    def sleep(self, delay: float) -> None:
        self.sleeps.append(delay)
        self.t += delay


class OutOfAllowanceCodex:
    """A stand-in for `codex exec --json`: every call ends with Codex's usage-limit error.

    After ``enough`` calls it moves the fake clock past the run's 30-minute limit, so the trial ends quickly.
    """

    def __init__(self, clock: FakeClock, enough: int = 10) -> None:
        self.clock = clock
        self.enough = enough
        self.calls = 0
        self.first_call_at: float | None = None
        self.seconds_used = 0.0

    def __call__(self, argv, stdin):
        self.calls += 1
        if self.first_call_at is None:
            self.first_call_at = self.clock.t
        self.seconds_used = self.clock.t - self.first_call_at
        if self.calls >= self.enough:
            self.clock.t += 3600.0
        events = [
            {"type": "thread.started", "thread_id": "t-1"},
            {"type": "turn.started"},
            {"type": "error", "message": REAL},
            {"type": "turn.failed", "error": {"message": REAL}},
        ]
        return [json.dumps(e) for e in events]


def test_a_one_off_codex_agent_out_of_allowance_asks_codex_once_and_keeps_the_order(tmp_path) -> None:
    store = Store(tmp_path)
    store.init(["claude", SEAT])
    store.set_operator_facing("claude")
    store.send(sender="claude", recipient=SEAT, kind="question", body="Review this.", meta={"request_id": "q-1"})
    clock = FakeClock(T0)
    codex = OutOfAllowanceCodex(clock)
    state = session.SessionState(cli="codex")
    drive = run.make_drive(
        store,
        SEAT,
        "codex",
        state,
        ["codex"],
        spawn=codex,
        clock=clock.now,
        render=False,
        heartbeat=lambda: None,
        usage_limit_park=True,
    )
    loop.run_loop(
        store,
        SEAT,
        drive,
        max_turns=1,
        only_request_id="q-1",
        max_wall=1800.0,
        max_polls=1000,
        clock=clock.now,
        sleep=clock.sleep,
        usage_limit_park=True,
    )

    assert codex.calls == 1, (
        f"Codex said the allowance is used up until Dec 12th, but the one-off agent asked Codex again and again: "
        f"{codex.calls} calls within {codex.seconds_used:.0f} seconds of one run (the trial stops counting there)"
    )
    assert store.dead_lettered_count(SEAT) == 0, "the order was given up instead of kept"
