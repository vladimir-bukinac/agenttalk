"""A new request is still owed after the recipient withdraws a different request."""

import json
import os
import re
import random
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest

from agenttalk import __version__, attention, cli, intents, supervisor, threads, web
from agenttalk.store import Store
from agenttalk.wrapper import loop, obligations, recv_api, run


RID = "q-reused"


@pytest.fixture(params=[("alice", "dave"), ("dave", "alice")], ids=["alice-asks", "dave-asks"])
def history(tmp_path, request, capsys):
    sender, old_recipient = request.param
    store = Store(tmp_path)
    store.init(["alice", "carol", "dave"])

    def run(*args):
        return cli.main(["--root", str(store.root), *args])

    assert (
        run(
            "send",
            "--from",
            "carol",
            "--to",
            old_recipient,
            "--kind",
            "question",
            "--meta",
            f"request_id={RID}",
            "-m",
            "older question",
            "--quiet",
        )
        == 0
    )
    assert run("rescind", "--from", "carol", "--to-request", RID, "-m", "withdrawn", "--quiet") == 0

    def send_new(kind):
        if kind == "task":
            store.set_role(sender, "lead")
            store.write_health("carol", {"agenttalk_version": __version__})
            args = ("task", "--from", sender, "--to", "carol")
        else:
            args = ("send", "--from", sender, "--to", "carol", "--kind", kind)
        assert run(*args, "--meta", f"request_id={RID}", "-m", "new request", "--quiet") == 0
        message = next(m for m in store.valid_messages() if m.sender == sender and m.kind == kind)
        capsys.readouterr()
        assert run("check", "--for", "carol", "--to-request", RID, "--json") == 0
        assert json.loads(capsys.readouterr().out)["state"] == "current"
        return message

    return store, sender, send_new


@pytest.mark.parametrize("kind", ["question", "review-request", "task", "proposal"])
def test_fresh_request_is_visible_as_owed(history, kind):
    store, sender, send_new = history
    send_new(kind)
    rows = threads.derive_threads(store.valid_messages(), agent="carol", cursor=store.cursor("carol"))
    assert any(row.request_id == RID and row.opener_sender == sender and row.state == "owed-inbound" for row in rows)


@pytest.mark.parametrize("kind", ["question", "review-request", "task", "proposal"])
def test_sync_shows_fresh_request_as_waiting(history, kind, capsys):
    store, sender, send_new = history
    send_new(kind)
    assert cli.main(["--root", str(store.root), "sync", "--for", "carol", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert any(
        row["request_id"] == RID and row["peer"] == sender and row["state"] == "owed-inbound"
        for row in result["threads"]
    )


@pytest.fixture(params=["question", "review-request", "task", "proposal"])
def mixed_history(tmp_path, request, capsys):
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    kind = request.param
    if kind == "task":
        store.write_health("carol", {"agenttalk_version": __version__})

    def run(*args):
        assert cli.main(["--root", str(store.root), *args]) == 0

    def prepare(order):
        for sender in order:
            if kind == "task":
                store.set_role(sender, "lead")
            args = (
                ["task", "--from", sender, "--to", "carol"]
                if kind == "task"
                else ["send", "--from", sender, "--to", "carol", "--kind", kind]
            )
            run(*args, "--meta", f"request_id={RID}", "-m", sender + " work", "--quiet")
        old = next(m for m in store.valid_messages() if m.sender == "alice" and m.kind == kind)
        new = next(m for m in store.valid_messages() if m.sender == "bob" and m.kind == kind)
        run("rescind", "--from", "alice", "--to-request", RID, "-m", "withdrawn", "--quiet")
        capsys.readouterr()
        return store, old, new

    return prepare


@pytest.mark.parametrize("order", [("alice", "bob"), ("bob", "alice")], ids=["withdrawn-first", "current-first"])
def test_withdrawn_and_current_inbound_records_have_separate_terminal_states(mixed_history, order):
    store, old, new = mixed_history(order)
    rows = threads.derive_threads(store.valid_messages(), agent="carol", cursor=store.cursor("carol"))
    assert any(row.opener_sender == "alice" and row.state == "closed-superseded" for row in rows)
    assert any(row.opener_sender == "bob" and row.state == "owed-inbound" for row in rows)
    records = recv_api.poll(store, "carol", scoped_request_id=RID)["records"]
    by_id = {record["id"]: record for record in records}
    assert loop.is_terminal_control(by_id[old.id])
    assert not loop.is_terminal_control(by_id[new.id])


@pytest.mark.parametrize("order", [("alice", "bob"), ("bob", "alice")], ids=["withdrawn-first", "current-first"])
def test_one_shot_skips_withdrawn_and_drives_current(mixed_history, order):
    store, old, new = mixed_history(order)
    driven = []
    turns = loop.run_loop(
        store,
        "carol",
        lambda rec: driven.append(rec["id"]) or True,
        only_request_id=RID,
        max_turns=1,
        max_polls=10,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        manage_waiting=False,
    )
    assert turns == 1
    assert driven == [new.id]
    assert old.id not in driven


def test_question_asked_back_stays_in_the_earlier_exchange_when_sender_also_asked_elsewhere(tmp_path):
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    for sender, recipient in (("bob", "carol"), ("alice", "bob"), ("bob", "alice")):
        store.send(sender=sender, recipient=recipient, kind="question", body="question", meta={"request_id": RID})
    rows = threads.derive_threads(store.valid_messages(), agent="alice", cursor=store.cursor("alice"))
    assert any(row.opener_sender == "alice" and row.state == "reply-waiting" for row in rows)


@pytest.mark.parametrize("mixed_history", ["question"], indirect=True)
def test_continuous_loop_skips_a_terminal_record(mixed_history, monkeypatch):
    store, old, new = mixed_history(("alice", "bob"))
    next_record = recv_api.next_record
    monkeypatch.setattr(recv_api, "next_record", lambda s, a: next_record(s, a, scoped_request_id=RID))
    driven = []
    turns = loop.run_loop(
        store,
        "carol",
        lambda rec: driven.append(rec["id"]) or True,
        max_turns=1,
        max_polls=10,
        clock=lambda: 0.0,
        sleep=lambda _: None,
        manage_waiting=False,
    )
    assert turns == 1
    assert driven == [new.id]
    assert old.id not in driven


def test_no_record_waits_for_all_inbound_requests(mixed_history):
    store, _, _ = mixed_history(("alice", "bob"))
    store.advance_cursor("carol", store.valid_messages()[-1].id)
    env = recv_api.poll(store, "carol", scoped_request_id=RID)
    assert env["record"] is None
    assert not env["scoped"]["closed"]
    assert (
        cli.main(
            ["--root", str(store.root), "rescind", "--from", "bob", "--to-request", RID, "-m", "withdrawn", "--quiet"]
        )
        == 0
    )
    store.advance_cursor("carol", store.valid_messages()[-1].id)
    env = recv_api.poll(store, "carol", scoped_request_id=RID)
    assert env["record"] is None
    assert env["scoped"]["closed"]


@pytest.mark.parametrize("mixed_history", ["question"], indirect=True)
@pytest.mark.parametrize("withdraw_all", [False, True])
def test_one_shot_empty_wait_stops_only_after_all_received_work_closes(mixed_history, withdraw_all):
    store, _, _ = mixed_history(("alice", "bob"))
    if withdraw_all:
        assert (
            cli.main(
                [
                    "--root",
                    str(store.root),
                    "rescind",
                    "--from",
                    "bob",
                    "--to-request",
                    RID,
                    "-m",
                    "withdrawn",
                    "--quiet",
                ]
            )
            == 0
        )
    store.advance_cursor("carol", store.valid_messages()[-1].id)
    sleeps = []
    turns = loop.run_loop(
        store,
        "carol",
        lambda _: pytest.fail("nothing should be delivered"),
        only_request_id=RID,
        max_polls=2,
        clock=lambda: 0.0,
        sleep=sleeps.append,
        manage_waiting=False,
    )
    assert turns == 0
    assert bool(sleeps) is not withdraw_all


@pytest.mark.parametrize("mixed_history", ["question"], indirect=True)
def test_unattributed_message_keeps_shared_state(mixed_history):
    store, _, _ = mixed_history(("alice", "bob"))
    store.add_agent("dave")
    orphan = store.send(sender="dave", recipient="carol", kind="message", body="unrelated", meta={"request_id": RID})
    env = recv_api.poll(store, "carol", scoped_request_id=RID)
    record = next(record for record in env["records"] if record["id"] == orphan.id)
    assert (record["scoped"]["closed"], record["scoped"]["superseded"]) == (
        env["scoped"]["closed"],
        env["scoped"]["superseded"],
    )


@pytest.mark.parametrize("mixed_history", ["review-request", "task", "proposal"], indirect=True)
def test_check_keeps_original_output_for_withdrawn_work(mixed_history, capsys):
    store, _, _ = mixed_history(("alice", "bob"))
    code = cli.main(["--root", str(store.root), "check", "--for", "carol", "--to-request", RID, "--json"])
    result = json.loads(capsys.readouterr().out)
    assert code == 3 and result["state"] == "superseded"
    assert "superseded_reason" not in result


@pytest.mark.parametrize("seed", range(16))
def test_check_export_comparison_history(tmp_path, capsys, seed):
    """Emit a normalized check transcript for comparison with the supplied base."""
    rng = random.Random(seed)  # noqa: S311 - reproducible test ordering
    people = ["alice", "bob", "carol"]
    store = Store(tmp_path)
    store.init(people)
    kinds = ["question", "review-request", "task", "proposal"]
    routes = [(a, b) for a in people for b in people if a != b]
    rng.shuffle(routes)
    for sender, recipient in routes[:3]:
        store.send(sender=sender, recipient=recipient, kind=rng.choice(kinds), body="work", meta={"request_id": RID})
    if seed % 3:
        sender = routes[0][0]
        code = cli.main(
            ["--root", str(store.root), "rescind", "--from", sender, "--to-request", RID, "-m", "withdrawn", "--quiet"]
        )
        assert code == 0
    capsys.readouterr()
    history = store.valid_messages()
    substitutions = [(m.id, f"<id-{i}>") for i, m in enumerate(history)]
    substitutions += [(m.ts, f"<time-{i}>") for i, m in enumerate(history)]
    results = []
    for agent in people:
        for options in ([], ["--json"], ["--json", "--epoch"]):
            code = cli.main(["--root", str(store.root), "check", "--for", agent, "--to-request", RID, *options])
            captured = capsys.readouterr()
            output = captured.out + captured.err
            for original, replacement in substitutions:
                output = output.replace(original, replacement)
            results.append([code, output])
    reference = json.loads((Path(__file__).parent / "data" / "1234-check-base.json").read_text(encoding="utf-8"))
    assert results == reference[str(seed)]


@pytest.mark.parametrize("mixed_history", ["question"], indirect=True)
@pytest.mark.parametrize("withdraw_all", [False, True])
def test_one_shot_exit_diagnostic_uses_shared_empty_state(mixed_history, monkeypatch, capsys, withdraw_all):
    store, _, _ = mixed_history(("alice", "bob"))
    if withdraw_all:
        assert (
            cli.main(
                [
                    "--root",
                    str(store.root),
                    "rescind",
                    "--from",
                    "bob",
                    "--to-request",
                    RID,
                    "-m",
                    "withdrawn",
                    "--quiet",
                ]
            )
            == 0
        )
    store.advance_cursor("carol", store.valid_messages()[-1].id)
    capsys.readouterr()
    monkeypatch.setattr(loop, "run_loop", lambda *args, **kwargs: 0)

    code = cli._wrap_loop_mode(
        store,
        "carol",
        cli="codex",
        base_argv=[],
        sender="carol",
        min_interval=0.1,
        render=False,
        one_shot_request_id=RID,
        lifecycle_log=Mock(),
    )
    diagnostic = capsys.readouterr().err
    assert code == 1
    assert ("thread closed/superseded" in diagnostic) == withdraw_all


@pytest.mark.parametrize("mixed_history", ["review-request"], indirect=True)
@pytest.mark.parametrize("blocker_active", [False, True], ids=["withdrawn-head", "active-head"])
def test_supervisor_only_skips_terminal_heads_for_its_review(mixed_history, monkeypatch, blocker_active):
    store, old, new = mixed_history(("alice", "bob"))
    digest = "0" * 64
    monkeypatch.setattr(
        supervisor.eph, "validate_effective_launch_binding", lambda _: {"review_request_sha256": digest}
    )
    monkeypatch.setattr(supervisor.eph, "effective_review_request_digest", lambda _: digest)
    if blocker_active:
        real_poll = recv_api.poll

        def poll_with_active_head(*args, **kwargs):
            envelope = real_poll(*args, **kwargs)
            head = next(record for record in envelope["records"] if record["id"] == old.id)
            head["scoped"]["closed"] = head["scoped"]["superseded"] = False
            return envelope

        monkeypatch.setattr(recv_api, "poll", poll_with_active_head)
    marker = {"request_id": RID, "agent": "carol", "requested_by": "bob", "review_request_msg_id": new.id}
    entry = {"agent": "carol", "requested_by": "bob", "review_request_id": new.id, "effective_launch_binding": {}}
    state = {"ephemeral_reviewers": {"active": {RID: entry}}}
    result = supervisor.active_ephemeral_one_shot_deliveries(store, state, {RID: marker})[RID]
    assert result["status"] == ("unavailable" if blocker_active else "deliverable")


@pytest.mark.parametrize("kind", ["question", "review-request", "task", "proposal"])
def test_scoped_wrapper_does_not_discard_fresh_request(history, kind):
    store, _, send_new = history
    message = send_new(kind)
    envelope = recv_api.poll(store, "carol", scoped_request_id=RID)
    record = envelope["record"]
    assert record is not None and record["id"] == message.id
    assert not loop.is_terminal_control(record), record["scoped"]


# Labels describe the supplied export; every case uses the same check-based assertion.
CONTROL_SEEDS = {3, 4, 5, 7, 11, 13, 14, 19, 20, 21, 22, 23, 29, 30, 35, 36, 37, 40}


@pytest.mark.parametrize(
    "seed",
    [pytest.param(seed, id=f"{'control' if seed in CONTROL_SEEDS else 'defect'}-seed-{seed:02}") for seed in range(42)],
)
def test_seeded_orders_agree_with_check(tmp_path, capsys, seed):
    rng = random.Random(seed)  # noqa: S311 - reproducible test ordering
    people = ["alice", "bob", "carol"]
    rng.shuffle(people)
    recipient, old_recipient, sender = people
    kind = rng.choice(["question", "review-request", "task", "proposal"])
    if seed < 24:
        histories = [["old", "withdraw", "new"], ["old", "new", "withdraw"], ["new", "old"]]
    elif seed < 36:
        histories = [["old", "answer", "new"], ["old", "new", "answer"], ["new", "old", "answer"]]
    else:
        histories = [["old", "new"], ["new", "old"]]
    order = rng.choice(histories)

    store = Store(tmp_path)
    store.init(people)
    if kind == "task":
        store.set_role(sender, "lead")
        store.write_health(recipient, {"agenttalk_version": __version__})
    new_id = None
    old_id = None
    for event in order:
        if event == "old":
            args = [
                "send",
                "--from",
                recipient,
                "--to",
                old_recipient,
                "--kind",
                "question",
                "--meta",
                f"request_id={RID}",
                "-m",
                "older",
                "--quiet",
            ]
        elif event == "new":
            args = (
                ["task", "--from", sender, "--to", recipient]
                if kind == "task"
                else ["send", "--from", sender, "--to", recipient, "--kind", kind]
            )
            args.extend(["--meta", f"request_id={RID}", "-m", "new", "--quiet"])
        elif event == "withdraw":
            args = ["rescind", "--from", recipient, "--to-request", RID, "-m", "withdrawn", "--quiet"]
        else:
            args = ["reply", "--from", old_recipient, "--to-id", old_id, "-m", "answer", "--quiet"]
        assert cli.main(["--root", str(store.root), *args]) == 0, (seed, order, event)
        if event == "old":
            old_id = next(m.id for m in store.valid_messages() if m.sender == recipient and m.kind == "question")
        if event == "new":
            new_id = next(m.id for m in store.valid_messages() if m.sender == sender and m.kind == kind)
    capsys.readouterr()
    exit_code = cli.main(["--root", str(store.root), "check", "--for", recipient, "--to-request", RID, "--json"])
    verdict = json.loads(capsys.readouterr().out)["state"]
    assert (verdict, exit_code) in [("current", 0), ("superseded", 3)]
    rows = threads.derive_threads(store.valid_messages(), agent=recipient, cursor=store.cursor(recipient))
    waiting = any(row.request_id == RID and row.opener_sender == sender and row.state == "owed-inbound" for row in rows)
    records = recv_api.poll(store, recipient, scoped_request_id=RID)["records"]
    record = next((record for record in records if record["id"] == new_id), None)
    assert record is not None
    active = not loop.is_terminal_control(record)
    assert (waiting, active) == (verdict == "current", verdict == "current"), (seed, order, kind, verdict)


@pytest.mark.parametrize("kind", ["question", "review-request", "task", "proposal"])
def test_control_genuinely_withdrawn_request_stays_terminal(tmp_path, capsys, kind):
    store = Store(tmp_path)
    store.init(["alice", "bob"])
    if kind == "task":
        store.set_role("alice", "lead")
        store.write_health("bob", {"agenttalk_version": __version__})
        args = ["task", "--from", "alice", "--to", "bob"]
    else:
        args = ["send", "--from", "alice", "--to", "bob", "--kind", kind]
    args.extend(["--meta", f"request_id={RID}", "-m", "work", "--quiet"])
    assert cli.main(["--root", str(store.root), *args]) == 0
    assert (
        cli.main(
            ["--root", str(store.root), "rescind", "--from", "alice", "--to-request", RID, "-m", "withdrawn", "--quiet"]
        )
        == 0
    )
    capsys.readouterr()
    code = cli.main(["--root", str(store.root), "check", "--for", "bob", "--to-request", RID, "--json"])
    assert code == 3 and json.loads(capsys.readouterr().out)["state"] == "superseded"
    rows = threads.derive_threads(store.valid_messages(), agent="bob", cursor=store.cursor("bob"))
    assert not any(row.request_id == RID and row.state == "owed-inbound" for row in rows)
    record = recv_api.poll(store, "bob", scoped_request_id=RID)["record"]
    assert record is not None and loop.is_terminal_control(record)


@pytest.mark.parametrize("kind", ["task", "review-request"])
def test_each_replaced_work_row_keeps_its_own_reply_id(tmp_path, capsys, kind):
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol", "dave"])
    tags = {
        "work_item": "issue-1",
        "stage": "build" if kind == "task" else "read",
        "work_cycle": "2",
        "work_round": "3",
    }
    old = store.send(sender="alice", recipient="carol", kind=kind, body="old", meta={"request_id": RID, **tags})
    replacement = store.send(
        sender="alice",
        recipient="carol",
        kind=kind,
        body="replacement",
        meta={"request_id": "q-new", "supersedes": RID, **tags},
    )
    question = store.send(sender="bob", recipient="carol", kind="question", body="question", meta={"request_id": RID})
    capsys.readouterr()
    assert cli.main(["--root", str(store.root), "sync", "--for", "carol", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["threads"]
    hints = {(row["request_id"], row["peer"]): row["hint"] for row in rows if row["state"] == "owed-inbound"}
    for key, message in [((RID, "alice"), old), (("q-new", "alice"), replacement), ((RID, "bob"), question)]:
        command = hints[key].split("   #")[0].split()  # the command names who answers and where the text goes (#1363)
        assert command[command.index("--to-id") + 1] == message.id, hints[key]


# --- fix round (review of 707108ea): one sender's unrelated requests to two seats are two exchanges ----------------


def operator_history(tmp_path, kind, bob_asks=True):
    """Bob asks Alice; Carol sends Bob an unrelated request, then asks Alice for the operator, all under one number."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    store.set_role("alice", "lead")
    store.set_operator_facing("alice")
    if bob_asks:
        store.send(sender="bob", recipient="alice", kind="question", body="ordinary", meta={"request_id": RID})
    unrelated = store.send(sender="carol", recipient="bob", kind=kind, body="unrelated", meta={"request_id": RID})
    question = store.send(
        sender="carol",
        recipient="alice",
        kind="question",
        body="operator question",
        meta={"request_id": RID, "needs_operator": "true"},
    )
    return store, unrelated, question


# On e36ba86c the first three kinds worked and the rebased head lost the question; the "question" case was lost on
# both, since the old grouping also put one asker's questions to two seats into one part.
@pytest.mark.parametrize("kind", ["review-request", "task", "proposal", "question"])
def test_unrelated_request_to_another_seat_does_not_hide_a_later_operator_question(tmp_path, capsys, kind):
    store, unrelated, question = operator_history(tmp_path, kind)
    messages = store.valid_messages()
    alice_rows = [t for t in threads.derive_threads(messages, agent="alice", cursor="\uffff") if t.request_id == RID]
    assert ("carol", "pending") in [(t.opener_sender, t.operator_state) for t in alice_rows]
    pending = threads.pending_operator_questions(store, messages)
    assert [(t.opener_sender, t.opener_recipient) for t in pending if t.request_id == RID] == [("carol", "alice")]

    capsys.readouterr()
    args = ["relay", "operator-answer", "--from", "alice", "--to-request", RID, "--to-id", question.id]
    assert cli.main(["--root", str(store.root), *args, "-m", "answer from the human", "--quiet"]) == 0
    answers = [m for m in store.valid_messages() if (m.meta or {}).get("operator_answer")]
    assert [(m.recipient, m.meta.get("in_reply_to")) for m in answers] == [("carol", question.id)]
    assert sorted(threads.waiting_answers(store.valid_messages(), "alice", RID)) == ["bob"]  # Bob still waits
    assert unrelated.id not in {m.meta.get("in_reply_to") for m in answers}


# Old gap, also on e36ba86c: with Carol as the only asker the whole number was one exchange, led by the request to Bob.
@pytest.mark.parametrize("kind", ["review-request", "task", "proposal", "question"])
def test_one_asker_with_work_for_two_seats_keeps_both_exchanges(tmp_path, capsys, kind):
    store, unrelated, question = operator_history(tmp_path, kind, bob_asks=False)
    messages = store.valid_messages()
    alice_rows = [t for t in threads.derive_threads(messages, agent="alice", cursor="\uffff") if t.request_id == RID]
    assert [(t.opener_sender, t.operator_state) for t in alice_rows] == [("carol", "pending")]
    bob_rows = [t for t in threads.derive_threads(messages, agent="bob", cursor="\uffff") if t.request_id == RID]
    assert [(t.opener_sender, t.opener_kind, t.state) for t in bob_rows] == [("carol", kind, "owed-inbound")]
    pending = threads.pending_operator_questions(store, messages)
    assert [(t.opener_sender, t.opener_recipient) for t in pending if t.request_id == RID] == [("carol", "alice")]

    capsys.readouterr()
    args = ["relay", "operator-answer", "--from", "alice", "--to-request", RID, "--to-id", question.id]
    assert cli.main(["--root", str(store.root), *args, "-m", "answer from the human", "--quiet"]) == 0
    answers = [m for m in store.valid_messages() if (m.meta or {}).get("operator_answer")]
    assert [(m.recipient, m.meta.get("in_reply_to")) for m in answers] == [("carol", question.id)]
    bob_rows = [
        t for t in threads.derive_threads(store.valid_messages(), agent="bob", cursor="\uffff") if t.request_id == RID
    ]
    assert [(t.opener_sender, t.state) for t in bob_rows] == [("carol", "owed-inbound")]  # Bob still owes Carol


@pytest.mark.parametrize("kind", ["review-request", "task", "proposal", "question"])
def test_the_unrelated_request_stays_owed_to_its_own_seat(tmp_path, kind):
    """The other half of the same history: Bob still owes Carol the request (what #1234 adds; not on e36ba86c)."""
    store, unrelated, _ = operator_history(tmp_path, kind)
    rows = [
        t for t in threads.derive_threads(store.valid_messages(), agent="bob", cursor="\uffff") if t.request_id == RID
    ]
    assert any(t.opener_sender == "carol" and t.opener_kind == kind and t.state == "owed-inbound" for t in rows)


def test_reverse_direction_request_is_not_a_question_asked_back(tmp_path):
    """Alice sends Bob a task; Bob sends Alice a separate review request under the number. That review is Alice's to do,
    and stays live when Alice withdraws the task (an old gap, also on e36ba86c)."""
    store = Store(tmp_path)
    store.init(["alice", "bob"])
    store.send(sender="alice", recipient="bob", kind="task", body="alice work", meta={"request_id": RID})
    review = store.send(sender="bob", recipient="alice", kind="review-request", body="review", meta={"request_id": RID})
    rows = threads.derive_threads(store.valid_messages(), agent="alice", cursor="\uffff")
    assert any(
        t.opener_sender == "bob" and t.opener_kind == "review-request" and t.state == "owed-inbound" for t in rows
    )
    store.send(sender="alice", recipient="bob", kind="rescind", body="withdrawn", meta={"request_id": RID})
    rows = threads.derive_threads(store.valid_messages(), agent="alice", cursor="\uffff")
    assert any(t.opener_sender == "alice" and t.state == "closed-superseded" for t in rows)
    assert any(t.opener_sender == "bob" and t.state == "owed-inbound" for t in rows)
    records = {r["id"]: r for r in recv_api.poll(store, "alice", scoped_request_id=RID)["records"]}
    assert not loop.is_terminal_control(records[review.id])


def test_follow_up_question_asked_back_still_belongs_to_the_earlier_task(tmp_path):
    """Control for the rule above: a question Bob asks back about Alice's task stays in Alice's exchange."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    store.send(sender="alice", recipient="bob", kind="task", body="alice work", meta={"request_id": RID})
    store.send(sender="carol", recipient="alice", kind="question", body="other", meta={"request_id": RID})
    store.send(sender="bob", recipient="alice", kind="question", body="which file?", meta={"request_id": RID})
    rows = threads.derive_threads(store.valid_messages(), agent="alice", cursor="\uffff")
    assert sorted((t.opener_sender, t.opener_kind) for t in rows if t.request_id == RID) == [
        ("alice", "task"),
        ("carol", "question"),
    ]


@pytest.mark.xfail(strict=True, reason="old gap, also on e36ba86c: a marked question asked back is not relayed by id")
def test_operator_question_asked_back_about_a_task_can_be_relayed_by_id(tmp_path, capsys):
    """Alice gives Bob a task; Bob asks Alice back for the operator. The relay takes only the asker's own requests, so
    Bob's question, which belongs to Alice's exchange, is refused. Kept here so that the gap stays visible."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    store.set_role("alice", "lead")
    store.set_operator_facing("alice")
    store.send(sender="alice", recipient="bob", kind="task", body="alice work", meta={"request_id": RID})
    meta = {"request_id": RID, "needs_operator": "true"}
    question = store.send(sender="bob", recipient="alice", kind="question", body="bob asks", meta=meta)
    store.send(sender="carol", recipient="alice", kind="question", body="carol asks", meta=meta)
    capsys.readouterr()
    args = ["relay", "operator-answer", "--from", "alice", "--to-request", RID, "--to-id", question.id]
    assert cli.main(["--root", str(store.root), *args, "-m", "answer", "--quiet"]) == 0


# --- fix round (review of 0f26be83): a group question after direct work to one member stays one group -------------


def direct_then_group(tmp_path, direct_kind, group_kind):
    """Carol sends Bob direct work, then one group request to Bob and Alice, under one number."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    store.send(sender="carol", recipient="bob", kind=direct_kind, body="direct", meta={"request_id": RID})
    meta = {"request_id": RID, "broadcast_id": "b-mixed"}
    copies = {
        to: store.send(sender="carol", recipient=to, kind=group_kind, body="group", meta=meta)
        for to in ("bob", "alice")
    }
    return store, copies


def carol_rows(store):
    return [
        t for t in threads.derive_threads(store.valid_messages(), agent="carol", cursor="\uffff") if t.request_id == RID
    ]


@pytest.mark.parametrize("direct_kind", ["task", "review-request", "proposal"])
def test_one_answer_does_not_close_a_group_question_after_direct_work(tmp_path, direct_kind):
    store, _ = direct_then_group(tmp_path, direct_kind, "question")
    assert [t.state for t in carol_rows(store) if t.is_broadcast] == ["open-outbound"]
    store.send(sender="bob", recipient="carol", kind="message", body="bob answers", meta={"request_id": RID})
    rows = carol_rows(store)
    assert [t.state for t in rows if t.is_broadcast] == ["open-outbound"]  # Alice has not answered
    assert not any(t.state == "closed" for t in rows)
    assert RID not in threads.terminal_responses(store.valid_messages(), "carol")
    alice = threads.derive_threads(store.valid_messages(), agent="alice", cursor="\uffff")
    assert any(t.request_id == RID and t.state == "owed-inbound" for t in alice)


@pytest.mark.xfail(strict=True, reason="old gap, also on 63a65af3: one result per number and sender closes it")
def test_one_answer_does_not_close_a_group_task_after_direct_work(tmp_path):
    """A group task after a direct task to Bob: Bob's answer to Bob's group copy must not end the request for Carol.

    Tracked as #1315: one answer finishes mixed direct and group work."""
    store, copies = direct_then_group(tmp_path, "task", "task")
    meta = {"request_id": RID, "in_reply_to": copies["bob"].id, "status": "done"}
    store.send(sender="bob", recipient="carol", kind="task-response", body="done", meta=meta)
    assert not any(t.state == "closed" for t in carol_rows(store))
    assert RID not in threads.terminal_responses(store.valid_messages(), "carol")


# --- fix round (review of 3eb55b70): an answer linked to one exchange counts only for that exchange ----------------

ANSWER = {
    "question": ("message", {}),
    "task": ("task-response", {"status": "done"}),
    "review-request": ("review-result", {"status": "approved"}),
    "proposal": ("proposal-response", {"status": "accepted"}),
}


# A direct question beside the asker's own group question is one exchange with it, as in r4: one answer counts for both
# (the maintainers' decision on #1234). test_1234_asked_back.py keeps that case; these tests keep the other work.
WORK = ["task", "review-request", "proposal"]


def direct_rows(store, agent):
    rows = threads.derive_threads(store.valid_messages(), agent=agent, cursor="\uffff")
    return [(t.state, t.last_msg_id) for t in rows if t.request_id == RID and not t.is_broadcast]


@pytest.mark.parametrize("direct_kind", WORK)
def test_an_answer_linked_to_the_group_copy_leaves_the_direct_work_as_it_was(tmp_path, direct_kind):
    store, copies = direct_then_group(tmp_path, direct_kind, "question")
    before = {agent: direct_rows(store, agent) for agent in ("carol", "bob")}
    assert before["carol"] and before["bob"]
    meta = {"request_id": RID, "in_reply_to": copies["bob"].id}
    store.send(sender="bob", recipient="carol", kind="message", body="group answer", meta=meta)
    assert {agent: direct_rows(store, agent) for agent in ("carol", "bob")} == before
    meta = {"request_id": RID, "in_reply_to": copies["alice"].id}
    store.send(sender="alice", recipient="carol", kind="message", body="group answer", meta=meta)
    assert [t.state for t in carol_rows(store) if t.is_broadcast] == ["closed"]  # the link still counts for its group
    assert RID in threads.terminal_responses(store.valid_messages(), "carol")


@pytest.mark.parametrize("direct_kind", WORK)
def test_an_answer_linked_to_the_direct_work_does_not_answer_the_group_question(tmp_path, direct_kind):
    store, copies = direct_then_group(tmp_path, direct_kind, "question")
    direct = next(m for m in store.valid_messages() if m.kind == direct_kind and m.body == "direct")
    kind, extra = ANSWER[direct_kind]
    store.send(
        sender="bob",
        recipient="carol",
        kind=kind,
        body="direct answer",
        meta={"request_id": RID, "in_reply_to": direct.id, **extra},
    )
    assert [state for state, _ in direct_rows(store, "carol")] == ["closed"]  # the link still counts for its work
    meta = {"request_id": RID, "in_reply_to": copies["alice"].id}
    store.send(sender="alice", recipient="carol", kind="message", body="group answer", meta=meta)
    group = [t for t in carol_rows(store) if t.is_broadcast]
    assert [(t.state, t.pending) for t in group] == [("open-outbound", ["bob"])]  # Bob has not answered the group
    assert RID not in threads.terminal_responses(store.valid_messages(), "carol")


@pytest.mark.parametrize("direct_kind", WORK)
@pytest.mark.parametrize("direct_first", [True, False], ids=["direct-before-group", "direct-after-group"])
def test_only_direct_work_sent_before_the_group_question_keeps_its_answer_apart(tmp_path, direct_kind, direct_first):
    """Direct work sent after the group question asks it again: an answer linked to that work counts for the group."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    meta = {"request_id": RID, "broadcast_id": "b-mixed"}

    def group():
        return {
            to: store.send(sender="carol", recipient=to, kind="question", body="group", meta=meta)
            for to in ("bob", "alice")
        }

    copies = group() if not direct_first else None
    direct = store.send(sender="carol", recipient="bob", kind=direct_kind, body="direct", meta={"request_id": RID})
    copies = copies or group()
    kind, extra = ANSWER[direct_kind]
    store.send(
        sender="bob",
        recipient="carol",
        kind=kind,
        body="direct answer",
        meta={"request_id": RID, "in_reply_to": direct.id, **extra},
    )
    meta = {"request_id": RID, "in_reply_to": copies["alice"].id}
    store.send(sender="alice", recipient="carol", kind="message", body="group answer", meta=meta)
    complete = RID in threads.terminal_responses(store.valid_messages(), "carol")
    assert complete is not direct_first
    assert [t.state for t in carol_rows(store) if t.is_broadcast] == ["open-outbound" if direct_first else "closed"]


# --- fix round (review of 6f893f38): an answer linked through clarifications belongs to the work it follows -------


def clarify(store, target, times):
    """Carol sends Bob ``times`` clarifications, each linked to the one before, the first to ``target``."""
    for n in range(times):
        target = store.send(
            sender="carol",
            recipient="bob",
            kind="message",
            body=f"clarification {n}",
            meta={"request_id": RID, "in_reply_to": target.id},
        )
    return target


@pytest.mark.parametrize("direct_kind", WORK)
@pytest.mark.parametrize("times", [1, 2], ids=["one-clarification", "two-clarifications"])
def test_an_answer_linked_through_clarifications_of_direct_work_does_not_answer_the_group(tmp_path, direct_kind, times):
    store, copies = direct_then_group(tmp_path, direct_kind, "question")
    direct = next(m for m in store.valid_messages() if m.kind == direct_kind and m.body == "direct")
    last = clarify(store, direct, times)
    kind, extra = ANSWER[direct_kind]
    meta = {"request_id": RID, "in_reply_to": last.id, **extra}
    store.send(sender="bob", recipient="carol", kind=kind, body="direct answer", meta=meta)
    meta = {"request_id": RID, "in_reply_to": copies["alice"].id}
    store.send(sender="alice", recipient="carol", kind="message", body="group answer", meta=meta)
    assert [(t.state, t.pending) for t in carol_rows(store) if t.is_broadcast] == [("open-outbound", ["bob"])]
    assert RID not in threads.terminal_responses(store.valid_messages(), "carol")


@pytest.mark.parametrize("direct_kind", ["question", "task", "review-request", "proposal"])
def test_an_answer_linked_through_a_clarification_of_the_group_copy_answers_the_group(tmp_path, direct_kind):
    store, copies = direct_then_group(tmp_path, direct_kind, "question")
    last = clarify(store, copies["bob"], 1)
    before = {agent: direct_rows(store, agent) for agent in ("carol", "bob")}
    meta = {"request_id": RID, "in_reply_to": last.id}
    store.send(sender="bob", recipient="carol", kind="message", body="group answer", meta=meta)
    assert {agent: direct_rows(store, agent) for agent in ("carol", "bob")} == before
    meta = {"request_id": RID, "in_reply_to": copies["alice"].id}
    store.send(sender="alice", recipient="carol", kind="message", body="group answer", meta=meta)
    assert [t.state for t in carol_rows(store) if t.is_broadcast] == ["closed"]
    assert RID in threads.terminal_responses(store.valid_messages(), "carol")


# --- fix round (maintainers' reader on 400e7c8c): a reply by number goes to what is still owed to that asker ------

SAID = re.compile(r"--to-id (\S+)")


def owed_table(tmp_path, direct_first, marked):
    """Carol asks Bob directly and the group (Bob and Alice), in either order, under one number."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    extra = {"needs_operator": "true"} if marked else {}

    def direct():
        return store.send(
            sender="carol", recipient="bob", kind="question", body="direct", meta={"request_id": RID, **extra}
        )

    def group():
        meta = {"request_id": RID, "broadcast_id": "b-mixed", **extra}
        return store.send(sender="carol", recipient="bob", kind="question", body="group", meta=meta), store.send(
            sender="carol", recipient="alice", kind="question", body="group", meta=meta
        )

    if direct_first:
        question = direct()
        copy, _ = group()
    else:
        copy, _ = group()
        question = direct()
    return store, {"direct": question, "group": copy}


@pytest.mark.parametrize("marked", [False, True], ids=["plain", "operator-marked"])
@pytest.mark.parametrize("answered", ["none", "direct", "group", "both"])
@pytest.mark.parametrize("direct_first", [True, False], ids=["direct-first", "group-first"])
@pytest.mark.parametrize("via", ["by-number", "dashboard-by-number", "suggested-command"])
def test_a_reply_by_number_goes_to_what_is_still_owed_to_that_asker(
    tmp_path, capsys, direct_first, answered, marked, via
):
    """Carol's direct question and her group question are one exchange, as in r4 (the maintainers' decision): one answer
    from Bob counts for both, and the number goes to the direct question. Each case was run on r4 (b6c709a6) and its
    result copied here by hand. Only two open operator questions refuse the number (#1319)."""
    store, sent = owed_table(tmp_path, direct_first, marked)
    for name in {"none": [], "both": ["direct", "group"]}.get(answered, [answered]):
        args = ["reply", "--from", "bob", "--to-id", sent[name].id, "-m", f"answer to {name}", "--quiet"]
        assert cli.main(["--root", str(store.root), *args]) == 0
    owed = [sent["direct"].id] if answered == "none" else []
    refused = [sent["direct"].id, sent["group"].id] if marked and direct_first and answered == "none" else []
    capsys.readouterr()
    if via == "suggested-command":
        assert cli.main(["--root", str(store.root), "sync", "--for", "bob", "--json"]) == 0
        hints = [row["hint"] for row in json.loads(capsys.readouterr().out)["threads"] if row["request_id"] == RID]
        assert sorted(id_ for hint in hints for id_ in SAID.findall(hint)) == sorted(owed)
        return
    if via == "dashboard-by-number":  # its answer names no message, so it counts for each exchange, as in 0.108.0
        store.set_role("bob", "lead")
        intent = store.write_intent("reply", {"to_request": RID, "body": "by number"})
        intents.drain_intents(store, pid=123, max_per_tick=1)
        assert store.read_intent(intent["intent_id"])["state"] == Store.INTENT_APPLIED
        last = store.valid_messages()[-1]
        assert (last.recipient, last.body, "in_reply_to" in last.meta) == ("carol", "by number", False)
        rows = threads.derive_threads(store.valid_messages(), agent="bob", cursor="\uffff")
        assert [t.state for t in rows if t.request_id == RID and t.state == "owed-inbound"] == []
        return
    code = cli.main(["--root", str(store.root), "reply", "--from", "bob", "--to-request", RID, "-m", "by number"])
    said = capsys.readouterr().err
    if refused:
        assert code == 2 and sorted(SAID.findall(said)) == sorted(refused)
        assert "2 operator questions are open under this number, so name the one" in said
        return
    assert code == 0, said
    last = store.valid_messages()[-1]
    assert (last.body, last.meta["in_reply_to"]) == ("by number", sent["direct"].id)


def test_an_operator_question_answered_through_a_clarification_has_no_card_left(tmp_path):
    """Bob asks for the operator, Alice asks why, Bob explains, Alice answers the explanation by its id."""
    store = Store(tmp_path)
    store.init(["alice", "bob"])
    store.set_role("alice", "lead")
    store.set_operator_facing("alice")
    question = store.send(
        sender="bob", recipient="alice", kind="question", body="ask", meta={"request_id": RID, "needs_operator": "true"}
    )
    why = store.send(
        sender="alice",
        recipient="bob",
        kind="question",
        body="why?",
        meta={"request_id": RID, "in_reply_to": question.id},
    )
    explained = store.send(
        sender="bob", recipient="alice", kind="message", body="because", meta={"request_id": RID, "in_reply_to": why.id}
    )
    store.send(
        sender="alice",
        recipient="bob",
        kind="message",
        body="answer",
        meta={"request_id": RID, "in_reply_to": explained.id},
    )
    messages = store.valid_messages()
    rows = [t for t in threads.derive_threads(messages, agent="alice", cursor="\uffff") if t.request_id == RID]
    assert [t.state for t in rows] == ["closed"]
    assert threads.operator_question_status(messages, "alice", question.id) == "answered"
    assert attention.operator_question_rows(store, messages, "alice", None) == []


def test_a_question_asked_back_in_the_replier_s_own_exchange_is_still_owed_too(tmp_path, capsys):
    """Dave asks Carol; Carol asks Dave for a review, Dave needs more and asks back: Carol owes Dave two answers."""
    store = Store(tmp_path)
    store.init(["carol", "dave"])
    asked = store.send(sender="dave", recipient="carol", kind="question", body="direct", meta={"request_id": RID})
    review = store.send(
        sender="carol", recipient="dave", kind="review-request", body="review", meta={"request_id": RID}
    )
    meta = {"request_id": RID, "status": "needs-info", "in_reply_to": review.id}  # the shape of random history 56
    info = store.send(sender="dave", recipient="carol", kind="review-result", body="which one?", meta=meta)
    store.send(sender="dave", recipient="carol", kind="question", body="which file?", meta={"request_id": RID})
    assert cli.main(["--root", str(store.root), "ack", "--for", "carol"]) == 0  # everything read
    capsys.readouterr()
    assert cli.main(["--root", str(store.root), "sync", "--for", "carol", "--json"]) == 0
    hints = [row["hint"] for row in json.loads(capsys.readouterr().out)["threads"] if row["request_id"] == RID]
    assert sorted(id_ for hint in hints for id_ in SAID.findall(hint)) == [asked.id, info.id]
    code = cli.main(["--root", str(store.root), "reply", "--from", "carol", "--to-request", RID, "-m", "by number"])
    assert code == 2 and sorted(SAID.findall(capsys.readouterr().err)) == [asked.id, info.id]


# --- fix round (review of b3564ea2): with two askers, the refusal lists what is still owed in each exchange --------

# Carol asks Bob directly and the group, Bob answers some of it by id, then Alice asks Bob too. Written out by hand from
# a run on r4 (b6c709a6), not taken from threads.still_owed: what Bob still owes, by name. Carol's two questions are one
# exchange, as in r4 (the maintainers' decision), so one answer from Bob to either of them ends it.
TWO_ASKERS = {
    (direct_first, answered): ["direct", "alice"] if answered == "none" else ["alice"]
    for direct_first in (True, False)
    for answered in ("none", "direct", "group", "both")
}


@pytest.mark.parametrize("answered", ["none", "direct", "group", "both"])
@pytest.mark.parametrize("direct_first", [True, False], ids=["direct-first", "group-first"])
@pytest.mark.parametrize("via", ["by-number", "suggested-command"])
def test_with_two_askers_each_command_names_what_is_still_owed(tmp_path, capsys, direct_first, answered, via):
    store, sent = owed_table(tmp_path, direct_first, False)
    for name in {"none": [], "both": ["direct", "group"]}.get(answered, [answered]):
        args = ["reply", "--from", "bob", "--to-id", sent[name].id, "-m", f"answer to {name}", "--quiet"]
        assert cli.main(["--root", str(store.root), *args]) == 0
    sent["alice"] = store.send(sender="alice", recipient="bob", kind="question", body="mine", meta={"request_id": RID})
    owed = {sent[name].id: "alice" if name == "alice" else "carol" for name in TWO_ASKERS[direct_first, answered]}
    capsys.readouterr()
    if via == "suggested-command":
        assert cli.main(["--root", str(store.root), "sync", "--for", "bob", "--json"]) == 0
        hints = [row["hint"] for row in json.loads(capsys.readouterr().out)["threads"] if row["request_id"] == RID]
        assert sorted(id_ for hint in hints for id_ in SAID.findall(hint)) == sorted(owed)
        return
    code = cli.main(["--root", str(store.root), "reply", "--from", "bob", "--to-request", RID, "-m", "by number"])
    said = capsys.readouterr().err
    if len(owed) == 1:  # Carol is owed nothing more: Alice is the only asker left
        assert code == 0, said
        assert store.valid_messages()[-1].meta["in_reply_to"] == sent["alice"].id
        return
    assert code == 2 and sorted(SAID.findall(said)) == sorted(owed)
    for id_, who in owed.items():  # each command stands under the asker it answers
        assert f"  from {who}:\n  agenttalk reply --to-id {id_}" in said


# --- the maintainers' decision on 26 December: work sent back on a question is a line of its own ------------------

SENT_BACK = {
    "task": ("task-response", {"status": "done"}),
    "review-request": ("review-result", {"status": "approved"}),
    "proposal": ("proposal-response", {"status": "accepted"}),
}


def alice_lines(store, cursor):
    """Alice's lines under RID as (what, state): her question, and the work Bob sent back."""
    rows = threads.derive_threads(store.valid_messages(), agent="alice", cursor=cursor)
    return sorted(
        ("question" if t.opener_sender == "alice" else t.opener_kind, t.state) for t in rows if t.request_id == RID
    )


@pytest.mark.parametrize("how", ["direct", "group"])
@pytest.mark.parametrize("kind", list(SENT_BACK))
def test_work_sent_back_on_a_question_is_owed_on_its_own_line_and_never_closes_the_question(tmp_path, kind, how):
    """Alice asks Bob, Bob sends work back: her question says read first, then waiting; one more line says she owes the
    work, until she answers it; answering it never closes her question."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    group = {"broadcast_id": "b-back"} if how == "group" else {}
    for to in ("bob", "carol") if group else ("bob",):
        store.send(sender="alice", recipient=to, kind="question", body="ask", meta={"request_id": RID, **group})
    read = store.valid_messages()[-1].id
    back = store.send(sender="bob", recipient="alice", kind=kind, body="back", meta={"request_id": RID})
    assert alice_lines(store, read) == sorted([("question", "reply-waiting"), (kind, "owed-inbound")])
    assert alice_lines(store, back.id) == sorted([("question", "open-outbound"), (kind, "owed-inbound")])
    answer, extra = SENT_BACK[kind]
    done = store.send(
        sender="alice",
        recipient="bob",
        kind=answer,
        body="done",
        meta={"request_id": RID, "in_reply_to": back.id, **extra},
    )
    assert alice_lines(store, done.id) == sorted([("question", "open-outbound"), (kind, "closed")])
    assert RID not in threads.terminal_responses(store.valid_messages(), "alice")


def dashboard_lines(store):
    """The dashboard's open lines under RID as (kind, who started it, the other side, state)."""
    rows = web._derive_root_thread_sets(store, store.valid_messages(), ["alice", "bob", "carol"], None).active
    return sorted(
        (d["opener_kind"], d.get("opener"), d.get("opener_peer"), d["state"]) for d in rows if d["request_id"] == RID
    )


@pytest.mark.parametrize("how", ["direct", "group", "group, both send back"])
@pytest.mark.parametrize("kind", list(SENT_BACK))
def test_the_dashboard_shows_each_piece_of_work_sent_back_on_its_own_line_under_its_sender(tmp_path, kind, how):
    """As in threads, the dashboard shows one line per exchange: each piece of work sent back on Alice's question is a
    line of its own, labelled with the member who sent it, and answering one leaves the other open."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    group = {"broadcast_id": "b-back"} if how != "direct" else {}
    for to in ("bob", "carol") if group else ("bob",):
        store.send(sender="alice", recipient=to, kind="question", body="ask", meta={"request_id": RID, **group})
    senders = ("bob", "carol") if how == "group, both send back" else ("bob",)
    back = {
        s: store.send(sender=s, recipient="alice", kind=kind, body="back", meta={"request_id": RID}) for s in senders
    }
    lines = dashboard_lines(store)
    assert [line for line in lines if line[0] == kind] == [(kind, s, "alice", "owed-inbound") for s in senders]
    assert [line[1] for line in lines if line[0] == "question"] == ["alice"]
    answer, extra = SENT_BACK[kind]
    meta = {"request_id": RID, "in_reply_to": back["bob"].id, **extra}
    done = store.send(sender="alice", recipient="bob", kind=answer, body="done", meta=meta)
    for agent in ("alice", "bob", "carol"):
        store.set_cursor(agent, done.id)
    rest = [line for line in dashboard_lines(store) if line[0] == kind]
    assert rest == [(kind, s, "alice", "owed-inbound") for s in senders if s != "bob"]


def proposals_back(store, *, accept_before_carol=False):
    """Alice asks Bob and Carol one group question; both send her a proposal and she accepts only Bob's."""
    store.init(["alice", "bob", "carol"])
    for to in ("bob", "carol"):
        store.send(
            sender="alice", recipient=to, kind="question", body="ask", meta={"request_id": RID, "broadcast_id": "b"}
        )
    back = {"bob": store.send(sender="bob", recipient="alice", kind="proposal", body="b", meta={"request_id": RID})}
    meta = {"request_id": RID, "in_reply_to": back["bob"].id, "status": "accepted"}
    if not accept_before_carol:
        back["carol"] = store.send(
            sender="carol", recipient="alice", kind="proposal", body="c", meta={"request_id": RID}
        )
    accept = store.send(sender="alice", recipient="bob", kind="proposal-response", body="yes", meta=meta)
    if accept_before_carol:
        back["carol"] = store.send(
            sender="carol", recipient="alice", kind="proposal", body="c", meta={"request_id": RID}
        )
    for agent in ("alice", "bob", "carol"):
        store.set_cursor(agent, store.valid_messages()[-1].id)
    sets = web._derive_root_thread_sets(store, store.valid_messages(), ["alice", "bob", "carol"], None)
    return back, accept, sets


def test_a_decision_on_one_exchange_is_shown_only_on_that_exchanges_line(tmp_path):
    """Review round 3: Alice accepts Bob's proposal only. Carol's proposal is still owed and Alice's question is still
    open, so neither line carries Bob's decision; Bob's line is closed. Each work line names its own exchange."""
    back, _, sets = proposals_back(Store(tmp_path))
    active = {(d["opener_kind"], d.get("opener")): d for d in sets.active if d["request_id"] == RID}
    assert set(active) == {("proposal", "carol"), ("question", "alice")}
    assert "verdict" not in active["proposal", "carol"] and "verdict" not in active["question", "alice"]
    assert active["proposal", "carol"]["exchange_id"] == back["carol"].id
    closed = [d for d in sets.terminal if d["request_id"] == RID]
    assert [(d["opener"], d["exchange_id"], d.get("verdict")) for d in closed] == [("bob", back["bob"].id, "accepted")]


def test_a_closed_exchange_shows_the_time_of_its_own_last_message(tmp_path):
    """Carol's proposal comes after Alice accepted Bob's: Bob's closed line keeps the time of the acceptance."""
    _, accept, sets = proposals_back(Store(tmp_path), accept_before_carol=True)
    assert [d["last_ts"] for d in sets.terminal if d["request_id"] == RID] == [accept.ts]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required to run the console's selection")
def test_the_console_selects_and_labels_one_line_of_a_number_by_its_exchange(tmp_path):
    """Two work lines under one number are told apart by their exchange: opening Carol's selects only hers and the
    conversation header takes her line, not Bob's; opening Bob's closed line takes his."""
    back, _, sets = proposals_back(Store(tmp_path))
    source = (Path(web.__file__).parent / "web_static" / "console.js").read_text(encoding="utf-8")
    assert source.count("openThread(t.request_id, t.question_id, t.exchange_id)") == 2  # both lists pass it on click

    def cut(name, end):
        begin = source.index(f"  function {name}(")
        return source[begin : source.index(end, begin) + len(end)]

    script = (
        "var state={sessionRid:RID,sessionQuestion:null,sessionExchange:CAROL}, ROOT={threads:ACTIVE},"
        " archivedState={root:'r',items:CLOSED};"
        "function currentRoot(){return ROOT;} function currentRootId(){return 'r';}"
        + cut("isSelectedLine", "\n  }\n")
        + cut("findThreadMeta", "    return first;\n  }\n")
        + cut("verdictInfo", "\n  }\n")
        + cut("threadChip", "\n  }\n")
        + cut("terminalChip", "\n  }\n")
        + "var chosen=ACTIVE.concat(CLOSED).filter(isSelectedLine).map(function(t){return t.exchange_id;});"
        "if(JSON.stringify(chosen)!==JSON.stringify([CAROL])) throw Error('selected '+JSON.stringify(chosen));"
        "if(findThreadMeta(RID).exchange_id!==CAROL) throw Error('header is not Carol line');"
        "state.sessionExchange=BOB; if(findThreadMeta(RID).exchange_id!==BOB) throw Error('header is not Bob line');"
        "var chips=ACTIVE.concat(CLOSED).map(function(t){var c=threadChip(t)||terminalChip(t);"
        " return (t.exchange_id||t.opener_kind)+':'+(c?c.label:'-');});"  # the conversation list's chip per line
        "if(chips.indexOf(BOB+':accepted')<0||chips.indexOf(CAROL+':-')<0) throw Error('chips '+JSON.stringify(chips));"
    )
    for name, value in {
        "RID": RID,
        "CAROL": back["carol"].id,
        "BOB": back["bob"].id,
        "ACTIVE": [d for d in sets.active if d["request_id"] == RID],
        "CLOSED": [d for d in sets.terminal if d["request_id"] == RID],
    }.items():
        script = script.replace(name, json.dumps(value))
    env = {"PROBE_SECRET": "made-up-secret", **({"SystemRoot": "C:\\Windows"} if os.name == "nt" else {})}
    proc = subprocess.run([shutil.which("node"), "-e", script], capture_output=True, text=True, env=env, check=False)
    assert proc.returncode == 0, proc.stderr


# --- second round, on second-r2: a checked seat knows the refusal "answers are still owed" --------------------------


def test_a_reply_by_number_refused_while_two_answers_are_owed_is_a_known_refusal(tmp_path, capsys):
    """Carol sends Bob a task, a direct question and a group question under one number: two exchanges, and Bob owes
    Carol an answer in each. The wrapper must know this refusal, or a checked seat that tried the number would stop
    (#1257)."""
    store = Store(tmp_path)
    store.init(["alice", "bob", "carol"])
    store.send(sender="carol", recipient="bob", kind="task", body="work", meta={"request_id": RID})
    store.send(sender="carol", recipient="bob", kind="question", body="direct", meta={"request_id": RID})
    for to in ("alice", "bob"):
        meta = {"request_id": RID, "broadcast_id": "b-owed"}
        store.send(sender="carol", recipient=to, kind="question", body="group", meta=meta)
    capsys.readouterr()
    args = ["reply", "--from", "bob", "--to-request", RID, "-m", "by number"]
    assert cli.main(["--root", str(store.root), *args]) == 2
    said = capsys.readouterr().err
    assert said.startswith(f"agenttalk reply: --to-request {RID}: 2 answers are still owed to carol under that "), said
    bus = run.classify_bus_execution("agenttalk " + " ".join(args), said, 2)
    assert bus["refusal"] == {"command": "reply", "kind": "answers_owed"}, bus
    assert "--to-id" in obligations.REFUSED_WRITE_REASONS["answers_owed"]
