"""#498 cases 4 and 5: an unreadable stand-down record must not count as "no stand-downs yet".

The real wrapper loop on an invented store, with a stand-in drive (no AI program), as tests/test_parked_release.py
does. The damage is what a reader can meet: the record file cut in half.
"""

from pathlib import Path

import pytest

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper import loop


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    s = Store(tmp_path)
    s.init(["lead", "beta"])
    s.set_operator_facing("lead")
    return s


def _send(s: Store, body: str):
    return s.send(sender="lead", recipient="beta", body=body, kind="message", meta={})


def _release(root: Path) -> str:
    assert (
        cli.main(
            ["--root", str(root), "release", "--from", "lead", "--to", "beta", "--relay-human", "-m", "gateway window"]
        )
        == 0
    )
    return [m for m in Store(root).messages_for("beta") if m.kind == "release"][-1].id


class _Drive:
    def __init__(self, ok: bool) -> None:
        self.calls: list[str] = []
        self.ok = ok

    def __call__(self, rec):
        self.calls.append(rec["id"])
        if self.ok:
            return True
        return loop.DriveOutcome(ok=False, failure_class=loop.CLASS_CONFIG_BLOCKED, summary="gateway is held")


def _run(s: Store, drive, generation: str, max_polls: int) -> int:
    return loop.run_loop(
        s,
        "beta",
        drive,
        clock=lambda: 0.0,
        sleep=lambda d: None,
        max_polls=max_polls,
        k_poison=0,
        k_escalate=50,
        wrapper_generation=generation,
    )


def _cut_in_half(path: Path) -> None:
    data = path.read_bytes()
    path.write_bytes(data[: len(data) // 2])


def test_a_restarted_agent_is_not_stood_down_again_when_the_stand_down_record_is_damaged(store, tmp_path):
    """Case 5. The agent stood down for a release that waited behind a parked message. The operator starts it
    again, the parked message is resolved, and the release is reached. Its record says it was already obeyed, but
    the file is damaged. The agent must not stop a second time for the same release."""
    head = _send(store, "work")
    _run(store, _Drive(ok=False), "gen-a", 3)  # the head is parked
    rel = _release(tmp_path)
    _run(store, _Drive(ok=False), "gen-a", 50)  # stands down for the release
    assert store.stand_down_honoured("beta", rel), "The first stand-down was not set up."

    later = _send(store, "after")
    store.clear_attempt("beta", head.id)  # whatever resolved the park
    _cut_in_half(store._stand_down_path("beta"))
    drive = _Drive(ok=True)
    _run(store, drive, "gen-c", 12)

    assert later.id in drive.calls, (
        "The agent stopped a second time for a release it had already obeyed, because its record of earlier "
        f"stand-downs could not be read; the later message was not handled (handled: {drive.calls!r})."
    )


def test_a_damaged_stand_down_record_is_not_replaced_when_a_new_stand_down_is_recorded(store):
    """Case 4, the Codex developer's trial: writing a new stand-down over a record that cannot be read forgets
    every earlier one."""
    path = store._stand_down_path("beta")
    path.write_text("{damaged", encoding="utf-8")
    before = path.read_bytes()

    result = store.record_stand_down_honoured("beta", ["release-new"])

    assert not result and path.read_bytes() == before, (
        "A damaged stand-down history was overwritten, so an earlier stop can be repeated."
    )
