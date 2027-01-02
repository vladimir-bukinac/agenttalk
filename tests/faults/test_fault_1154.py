"""#1154 fault trial: one old, unsent reply draft makes the wrapper read the whole message history under the guard.

An agent left one reply draft behind (it was never sent). Its wrapper checks the reply-draft folder on every idle
heartbeat (about every 10 seconds) and tells the lead once. After that first notice, a repeated check should not read
the whole message history again while it holds the publication guard: every message anybody sends waits for that
guard, and on a store of 20,000 messages one full read takes seconds (measured in the 2026-12-21 comment).

The trial counts the full history reads that happen while the guard is held, in the second check. It uses the same
check the wrapper loop calls (ReminderScan.scan) and a small invented store; the count does not depend on its size.
"""

import contextlib
from pathlib import Path

import pytest

from agenttalk import reply_transport
from agenttalk.store import Store
from agenttalk.wrapper import unsent_drafts

AGENT = "builder"


def _count_full_reads_under_guard(store: Store, monkeypatch) -> dict:
    seen = {"held": 0, "full_reads_under_guard": 0, "full_reads": 0}
    real_lock = store._message_publication_lock
    real_snapshot = store._validated_message_snapshot

    @contextlib.contextmanager
    def counted_lock(*args, **kwargs):
        with real_lock(*args, **kwargs):
            seen["held"] += 1
            try:
                yield
            finally:
                seen["held"] -= 1

    def counted_snapshot(*args, **kwargs):
        if kwargs.get("since_id") is None:
            seen["full_reads"] += 1
            if seen["held"]:
                seen["full_reads_under_guard"] += 1
        return real_snapshot(*args, **kwargs)

    monkeypatch.setattr(store, "_message_publication_lock", counted_lock)
    monkeypatch.setattr(store, "_validated_message_snapshot", counted_snapshot)
    return seen


@pytest.mark.parametrize("kind", ["question", "task"])
def test_a_repeated_check_of_one_old_draft_does_not_reread_the_history_under_the_guard(
    tmp_path: Path, monkeypatch, kind: str
):
    store = Store(tmp_path)
    store.init(["lead", AGENT, "alpha"])
    store.set_operator_facing("lead")
    for index in range(30):
        store.send(sender="alpha", recipient="lead", body=f"ordinary message {index}")
    question = store.send(sender="alpha", recipient=AGENT, kind=kind, body="Old work", meta={"request_id": "q-old"})
    directory = reply_transport.reply_draft_dir(store, AGENT)
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{question.id}.md").write_text("an answer that was never sent", encoding="utf-8")

    scan = unsent_drafts.ReminderScan(store, AGENT)
    first_warnings, _ = scan.scan(current_id=None, wall=1000.0, monotonic=0.0)
    notices = [m for m in store.valid_messages() if (m.meta or {}).get("stray_reply_draft") == "true"]
    assert first_warnings and len(notices) == 1, f"setup: the lead should be told once ({first_warnings}, {notices})"

    seen = _count_full_reads_under_guard(store, monkeypatch)
    scan.scan(current_id=None, wall=1010.0, monotonic=10.0)  # the next idle heartbeat, 10 seconds later

    assert seen["full_reads_under_guard"] == 0, (
        "one old draft that was already reported made the wrapper read the whole message history "
        f"{seen['full_reads_under_guard']} times while holding the publication guard, in a single heartbeat "
        f"({seen['full_reads']} full reads in all); every send by any agent waits for these"
    )
