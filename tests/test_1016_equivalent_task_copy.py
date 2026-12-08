"""#1016: the wrapper skips an equivalent copy of a task that was published before a valid final answer.

Two validated tasks between the same two seats, for the same request, with the same subject, body and metadata (only
the message id, the time and the five signature fields may differ; metadata compared type-sensitively) are one piece
of work when publication order proves both came before the answer and no requester rescind lies between them. Then an
answer anchored to either copy covers the other. Anything else runs as before: a changed copy, a requeued copy, an
identical re-ask after the answer, another seat pair, unproven order, a rescind between them.

A delivery is a call of the seat's assistant (the wrapper's drive); the tests count those calls by message id, apart
from the seat's cursor.
"""

import copy
import json
import re
from pathlib import Path

import pytest

from agenttalk import cli, signing, threads
from agenttalk.store import Store
from agenttalk.wrapper import loop, recv_api
from agenttalk.wrapper.obligations import DetectionCommitGate

RID = "rq-1016"


def _store(root: Path) -> Store:
    store = Store(root)
    store.init(["alpha", "beta", "gamma"])
    store.set_role("alpha", "lead")
    for seat in ("beta", "gamma"):
        store.set_role(seat, "builder")
        store.write_health(seat, {"state": "running", "agenttalk_version": "0.88.0"})
    return store


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    return _store(tmp_path / "store")


def run(store, *args):
    try:
        return cli.main(["--root", str(store.root), *args])
    except SystemExit as exc:
        return int(exc.code or 0)


def task(store, rid=RID):
    """A task as `agenttalk task` publishes it."""
    assert (
        run(store, "task", "--from", "alpha", "--to", "beta", "--meta", f"request_id={rid}", "-m", "Do it.", "--quiet")
        == 0
    )
    return [m for m in store.valid_messages() if m.kind == "task"][-1]


# What the store writes itself on every copy (the vendor map and the signature), never given by a sender.
OWNED = ("assignee_model_vendors", "signature", "signature_version", "signature_alg", "key_id", "signed_at")


def again(store, first, *, sender=None, subject=None, body=None, meta=None):
    """Another copy of ``first``, published as it is, or with the given parts changed. The store writes the parts it
    owns again, as it did for ``first``."""
    given = {key: value for key, value in copy.deepcopy(first.meta).items() if key not in OWNED}
    return store.send(
        sender=sender or first.sender,
        recipient=first.recipient,
        kind="task",
        subject=first.subject if subject is None else subject,
        body=first.body if body is None else body,
        meta=given if meta is None else meta,
    )


def answer(store, anchor, seat="beta", rid=RID, kind="task-response", **meta):
    """The seat's final answer to alpha, anchored to ``anchor`` (a message id, or any value for a malformed anchor)."""
    meta = {"in_reply_to": anchor, "status": "done", **meta} | ({"request_id": rid} if rid else {})
    return store.send(sender=seat, recipient="alpha", kind=kind, body="done", meta=meta)


def rescind(store, sender="alpha", **meta):
    return store.send(sender=sender, recipient="beta", kind="rescind", body="stop", meta={"request_id": RID, **meta})


def delivered(store, seat="beta", gate=None, calls=None, **limits):
    """Every message the wrapper handed to the seat's assistant, in order (its child calls)."""
    gate = gate or DetectionCommitGate.from_environment(store, seat, fence="wrapper-test")
    calls = [] if calls is None else calls

    def drive(record):
        calls.append(record["id"])
        return loop.DriveOutcome(ok=True)

    loop.run_loop(store, seat, drive, commit_gate=gate, sleep=lambda _: None, **(limits or {"max_polls": 8}))
    return calls


# --------------------------------------------------------------------------------------------- one piece of work
@pytest.mark.parametrize("how", ["--to-id the first copy", "--to-id the second copy", "--to-request"])
def test_an_identical_copy_published_before_the_answer_is_not_delivered_again(store, how):
    first, second = task(store), task(store)  # two `agenttalk task` calls: the same work twice
    target = {"--to-id the first copy": ["--to-id", first.id], "--to-id the second copy": ["--to-id", second.id]}
    reply = ["reply", "--from", "beta", *target.get(how, ["--to-request", RID]), "--kind", "task-response"]
    assert run(store, *reply, "--meta", "status=done", "-m", "done", "--quiet") == 0
    anchored = [m for m in store.valid_messages() if m.kind == "task-response"][0].meta["in_reply_to"]
    assert anchored == {"--to-id the first copy": first.id, "--to-id the second copy": second.id}.get(how, anchored)
    assert anchored in (first.id, second.id)  # --to-request picks one of the copies
    assert delivered(store) == []  # either copy's answer covers the other
    assert store.cursor("beta") == second.id


def test_a_signed_copy_pair_is_one_piece_of_work(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    monkeypatch.setenv("AGENTTALK_HMAC_KEY_FILE", str(tmp_path / "k.key"))
    store = _store(tmp_path / "store")
    signing.init_key(store.project_id())
    assert store.signing_enforced()
    first = task(store)
    second = again(store, first)
    assert first.meta["signature"] != second.meta["signature"]  # signed separately: only those fields differ
    answer(store, first.id)
    assert delivered(store) == []


def test_identical_broadcast_copies_are_one_piece_of_work_and_never_cover_another_member(store):
    fan_out = ["broadcast", "--from", "alpha", "--to-role", "builder", "--kind", "task", "--meta", f"request_id={RID}"]
    for _ in range(2):  # the same request twice: the copies carry the same frozen metadata
        assert run(store, *fan_out, "-m", "Do it.", "--quiet") == 0
    copies = {
        seat: [m for m in store.valid_messages() if m.kind == "task" and m.recipient == seat]
        for seat in ("beta", "gamma")
    }
    assert len(copies["beta"]) == 2 and copies["beta"][0].meta == copies["beta"][1].meta
    answer(store, copies["beta"][0].id)
    assert delivered(store) == []
    assert copies["gamma"][0].id in delivered(store, "gamma")  # beta's answer is not gamma's


# --------------------------------------------------------------------------------------------- the copy runs
BASE = {
    "request_id": RID,
    "flag": 1,
    "nested": {"n": 1, "list": [1, "a"]},
    "audience": "builder",
    "broadcast_id": RID,
    "note": "kept",
}


def _changed(**parts):
    meta = copy.deepcopy(BASE)
    for key, value in parts.items():
        if value is None and key in meta:
            del meta[key]
        else:
            meta[key] = value
    return meta


CHANGED = {
    "a changed body": {"body": "Do the work again."},
    "a changed subject": {"subject": "now"},
    "an added metadata key": {"meta": _changed(extra="1")},
    "a missing metadata key": {"meta": _changed(note=None)},
    "null instead of a value": {"meta": {**_changed(), "note": None}},
    "true instead of 1": {"meta": _changed(flag=True)},
    "a nested true instead of 1": {"meta": _changed(nested={"n": True, "list": [1, "a"]})},
    "a nested list changed": {"meta": _changed(nested={"n": 1, "list": [True, "a"]})},
    "a fresh broadcast id": {"meta": _changed(broadcast_id="bc-other")},
    "a changed audience": {"meta": _changed(audience="all")},
    "another sender": {"sender": "gamma"},
    "requeued_from on the later copy": {"meta": _changed(requeued_from="x")},
    "requeued_again on the later copy": {"meta": _changed(requeued_again="")},
    "requeued_again_after on the later copy": {"meta": _changed(requeued_again_after=3)},
}


@pytest.mark.parametrize("change", list(CHANGED))
def test_a_changed_or_requeued_copy_before_the_answer_still_runs(store, change):
    first = store.send(sender="alpha", recipient="beta", kind="task", body="Do the work.", meta=copy.deepcopy(BASE))
    second = again(store, first, **CHANGED[change])
    answer(store, first.id)
    assert delivered(store) == [second.id]


def test_a_copy_with_a_changed_vendor_map_still_runs(store):
    """The store writes each copy's vendor map from the roster at send time: a change in between is a changed copy."""
    first = task(store)
    assert run(store, "roster", "set-model-vendor", "beta", "anthropic") == 0
    second = again(store, first)
    assert first.meta["assignee_model_vendors"] != second.meta["assignee_model_vendors"]
    answer(store, first.id)
    assert delivered(store) == [second.id]


@pytest.mark.parametrize("both", [False, True], ids=["on the answered copy", "the same marker on both copies"])
@pytest.mark.parametrize("marker", ["requeued_from", "requeued_again", "requeued_again_after"])
def test_a_requeue_marker_on_the_answered_copy_also_keeps_the_exact_path(store, marker, both):
    marked = {**copy.deepcopy(BASE), marker: ""}
    first = store.send(sender="alpha", recipient="beta", kind="task", body="Do the work.", meta=marked)
    second = again(store, first, meta=copy.deepcopy(marked if both else BASE))
    answer(store, first.id)
    assert delivered(store) == [second.id]


def test_an_answer_to_one_sender_never_covers_another_senders_copy(store):
    first = store.send(sender="alpha", recipient="beta", kind="task", body="Do it.", meta={"request_id": RID})
    second = again(store, first, sender="gamma")  # the same task from another sender
    store.send(
        sender="beta",
        recipient="gamma",
        kind="task-response",
        body="done",
        meta={"request_id": RID, "in_reply_to": first.id, "status": "done"},
    )  # sent to gamma, anchored alpha's
    assert second.id in delivered(store)


@pytest.mark.parametrize("anchor", [None, 5, ["the first copy"]], ids=["missing", "a number", "a list"])
def test_a_malformed_in_reply_to_proves_neither_copy(store, anchor):
    first = task(store)
    second = again(store, first)
    answer(store, [first.id] if anchor == ["the first copy"] else anchor)
    assert delivered(store) == [first.id, second.id]


def test_a_pair_without_a_request_id_and_another_seats_answer_prove_nothing(store):
    """Copies correlated only by a broadcast id form no pair; and an answer must come from the seat itself."""
    first = store.send(sender="alpha", recipient="beta", kind="task", body="Do it.", meta={"broadcast_id": "bc-1"})
    second = again(store, first)
    answer(store, first.id, rid=None, broadcast_id="bc-1")
    other = task(store, rid="rq-other")
    again_other = again(store, other)
    answer(store, other.id, seat="gamma", rid="rq-other")  # not beta's answer
    assert delivered(store) == [second.id, other.id, again_other.id]


def test_identical_review_requests_keep_the_exact_path(store):
    """Only tasks: another kind of request is never covered by an answer to its copy."""
    first, second = (
        store.send(sender="alpha", recipient="beta", kind="review-request", body="Read it.", meta={"request_id": RID})
        for _ in range(2)
    )
    answer(store, first.id, kind="review-result", status="approved")
    assert second.id in delivered(store)


def test_an_identical_re_ask_after_the_answer_still_runs(store):
    first = task(store)
    answer(store, first.id)
    re_ask = again(store, first)  # subject, body and metadata identical; only published after the answer
    assert (re_ask.subject, re_ask.body, re_ask.meta) == (first.subject, first.body, first.meta)
    assert delivered(store) == [re_ask.id]


# --------------------------------------------------------------------------------------------- cancellation
@pytest.mark.parametrize("anchor", ["first", "second"])
@pytest.mark.parametrize(
    "case",
    [
        "a rescind between the copies",
        "a scoped supersession between the copies",
        "a rescind between the copies and the answer",
        "another seat's rescind",
    ],
)
def test_cancellation_between_the_copies_or_before_the_answer(store, monkeypatch, case, anchor):
    """Today's store refuses an answer once the requester rescinded the request (RescindedResponseRefused). Such an
    answer is planted here, as an older version could have published it: the rule must not count it either."""
    first = task(store)
    if case == "a rescind between the copies":
        rescind(store)
    elif case == "a scoped supersession between the copies":
        rescind(store, supersedes=first.id)
    elif case == "another seat's rescind":
        rescind(store, sender="gamma")
    second = again(store, first)
    if case == "a rescind between the copies and the answer":
        rescind(store)
    with monkeypatch.context() as planted:
        if case != "another seat's rescind":  # another seat's rescind cancels nothing: the store publishes the answer
            planted.setattr(threads, "_find_superseding_rescind", lambda *args, **kwargs: None)
        answer(store, first.id if anchor == "first" else second.id)
    store.advance_cursor("beta", first.id)  # the first copy was handled earlier: the wrapper decides the later one
    calls = [call for call in delivered(store) if call in (first.id, second.id)]
    if case == "another seat's rescind":  # cancels nothing: one piece of work, answered
        assert calls == [], calls
    elif case == "a rescind between the copies and the answer":  # the existing check: the answer is cancelled
        assert calls == [second.id], calls
    else:  # the later copy is a new ask after the cancellation: only its own exact answer covers it
        assert calls == ([second.id] if anchor == "first" else []), calls


# --------------------------------------------------------------------------------------------- publication order
def _order(store) -> Path:
    return store.state_dir / "message-publication-order.json"


def test_without_proven_publication_order_the_copy_runs(store):
    first = task(store)
    second = again(store, first)
    answer(store, first.id)
    _order(store).unlink()  # a real degradation: the order sidecar and its anchor are gone
    (store.state_dir / "message-publication-order.anchor.json").unlink()
    assert store.publication_ordered_messages_with_durability()[1] is False
    assert second.id in delivered(store)


def test_a_mocked_unproven_order_lets_the_copy_run(store, monkeypatch):
    first = task(store)
    second = again(store, first)
    answer(store, first.id)
    real = Store.publication_ordered_messages_with_durability
    monkeypatch.setattr(
        Store, "publication_ordered_messages_with_durability", lambda self, *a, **k: (real(self, *a, **k)[0], False)
    )
    assert second.id in delivered(store)


@pytest.mark.parametrize("anchor", ["first", "second"])
def test_publication_order_not_id_order_decides(store, anchor):
    """The control with id order and publication order reversed: the answer's id is newer than the second copy's,
    but that copy was published after the answer. Unanswered, it runs as an ask after the answer; answered, the answer
    still covers no earlier copy, because one of the two copies came after it."""
    first = task(store)
    second = again(store, first)
    reply = answer(store, first.id if anchor == "first" else second.id)
    order = json.loads(_order(store).read_text(encoding="utf-8"))
    seq = order["messages"]
    seq[second.id], seq[reply.id] = seq[reply.id], seq[second.id]
    _order(store).write_text(json.dumps(order, indent=2), encoding="utf-8")
    seal = {key: order[key] for key in ("schema_version", "append_sequence")}
    seal["chain_digest"] = Store._message_publication_order_chain(seq)
    (store.state_dir / "message-publication-order.anchor.json").write_text(json.dumps(seal, indent=2), "utf-8")
    ordered, durable = store.publication_ordered_messages_with_durability()
    assert durable and [m.id for m in ordered].index(reply.id) < [m.id for m in ordered].index(second.id)
    assert second.id < reply.id and delivered(store) == ([second.id] if anchor == "first" else [first.id, second.id])


def test_an_unreadable_replay_still_pauses_without_running(store, monkeypatch):
    first = task(store)
    again(store, first)
    answer(store, first.id)

    def unreadable(self, *a, **k):
        raise OSError("unreadable")

    monkeypatch.setattr(Store, "publication_ordered_messages", unreadable)
    assert delivered(store) == [] and store.cursor("beta") in (None, "")  # paused: nothing ran, nothing committed


# --------------------------------------------------------------------------------------------- restart
class _Crash(BaseException):
    """The wrapper process dies here."""


@pytest.mark.parametrize("policy", ["inactive", "detection"], ids=["default gate", "detection gate (retains)"])
@pytest.mark.parametrize("where", ["after the first copy's commit", "before the copy's cursor commit"])
def test_a_restarted_wrapper_still_skips_the_copy(tmp_path, monkeypatch, where, policy):
    """Under a configured detection gate the landed copy is retained in the ledger before its cursor commit."""
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    if policy == "detection":
        rules = tmp_path / "policy.json"
        rules.write_text(json.dumps({"schema_version": 1, "agents": {"beta": {"grade": "detection"}}}), "utf-8")
        monkeypatch.setenv("AGENTTALK_COMMIT_GATE_POLICY", str(rules))
    store = _store(tmp_path / "store")
    first = task(store)
    second = again(store, first)
    answer(store, first.id)
    gate = DetectionCommitGate.from_environment(store, "beta", fence="wrapper-test")
    if where == "after the first copy's commit":
        assert delivered(store, gate=gate, max_turns=1) == []  # the first copy is committed, the copy not yet seen
    else:
        # the cursor commit: recv_api.commit, or with a gate's ledger recv_api.consume_boundary_complete
        with monkeypatch.context() as dying:
            for name in ("commit", "consume_boundary_complete"):
                real = getattr(recv_api, name)

                def commit_or_die(the_store, agent, record, *args, _real=real, **kwargs):
                    if record["id"] == second.id:
                        raise _Crash()  # the wrapper decided the copy is landed (and retained it), then died
                    return _real(the_store, agent, record, *args, **kwargs)

                dying.setattr(recv_api, name, commit_or_die)
            crashed = []  # the child calls of the run that dies
            with pytest.raises(_Crash):
                delivered(store, gate=gate, calls=crashed)
            assert crashed == []  # the copy was never handed to the assistant
    assert store.cursor("beta") == first.id  # the copy's cursor commit has not happened
    fresh = Store(store.root)  # a new process: a new store and a new gate
    calls = delivered(fresh, gate=DetectionCommitGate.from_environment(fresh, "beta", fence="wrapper-test"))
    assert calls == [] and fresh.cursor("beta") == second.id  # no child call; the cursor still moves on


# --------------------------------------------------------------------------------------------- no new state
def _shape(value):
    if isinstance(value, dict):
        return {_name(k): _shape(v) for k, v in value.items()}
    if isinstance(value, list):  # the kinds of entries, not how many: the control has one more answer to record
        return sorted({json.dumps(_shape(v), sort_keys=True) for v in value})
    return type(value).__name__


def _name(text: str) -> str:
    return re.sub(r"\d{8}-\d{6}-\d{6}-\w{4}", "<id>", re.sub(r"[0-9a-f]{12,}", "<hex>", text))


def _state(store) -> dict:
    """Every stored file but the messages, with ids made alike: its path and, for JSON, its shape."""
    found = {}
    for path in sorted(store.root.joinpath(".agenttalk").rglob("*")):
        rel = path.relative_to(store.root).as_posix()
        if not path.is_file() or "/messages/" in rel or rel.endswith(".lock"):
            continue
        try:
            found[_name(rel)] = _shape(json.loads(path.read_text(encoding="utf-8")))
        except (ValueError, UnicodeDecodeError):
            found[_name(rel)] = "text"
    return found


def test_a_skipped_copy_leaves_the_same_kind_of_state_as_an_exact_answer(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    skipped, control = _store(tmp_path / "skipped"), _store(tmp_path / "control")
    for store in (skipped, control):
        first = task(store)
        second = again(store, first)
        answer(store, first.id)
        if store is control:
            answer(store, second.id)  # each copy answered exactly: today's path
        assert delivered(store) == []
    assert _state(skipped) == _state(control)  # no new file, key or kind of value for the skip
