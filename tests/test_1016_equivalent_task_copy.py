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
import itertools
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agenttalk import cli, signing, threads
from agenttalk.store import Store
from agenttalk import store as store_module
from agenttalk.wrapper import loop, obligations, recv_api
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


def task(store, rid=RID, **meta):
    """A task as `agenttalk task` publishes it."""
    given = [part for key, value in {"request_id": rid, **meta}.items() for part in ("--meta", f"{key}={value}")]
    assert run(store, "task", "--from", "alpha", "--to", "beta", *given, "-m", "Do it.", "--quiet") == 0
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


MODES = ["continuous", "one-shot"]  # the wrapper's two loops: the global inbox, or one request (only_request_id)


def delivered(store, seat="beta", gate=None, calls=None, mode="continuous", **limits):
    """Every message the wrapper handed to the seat's assistant, in order (its child calls)."""
    gate = gate or DetectionCommitGate.from_environment(store, seat, fence="wrapper-test")
    calls = [] if calls is None else calls

    def drive(record):
        calls.append(record["id"])
        return loop.DriveOutcome(ok=True)

    scope = {"only_request_id": RID} if mode == "one-shot" else {}
    limits = {"max_polls": 8, **limits}  # always bounded: a commit that never lands fails the test, never hangs it
    loop.run_loop(store, seat, drive, commit_gate=gate, sleep=lambda _: None, **scope, **limits)
    return calls


def progress(store, seat="beta", mode="continuous"):
    """How far the seat has consumed: the global cursor, or for the one-shot loop the request's own seen pointer
    (the one-shot never moves the global cursor)."""
    if mode == "one-shot":
        assert store.cursor(seat) in (None, "")
        return store.thread_seen(seat, RID)
    return store.cursor(seat)


# --------------------------------------------------------------------------------------------- one piece of work
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("how", ["--to-id the first copy", "--to-id the second copy", "--to-request"])
def test_an_identical_copy_published_before_the_answer_is_not_delivered_again(store, how, mode):
    first, second = task(store), task(store)  # two `agenttalk task` calls: the same work twice
    target = {"--to-id the first copy": ["--to-id", first.id], "--to-id the second copy": ["--to-id", second.id]}
    reply = ["reply", "--from", "beta", *target.get(how, ["--to-request", RID]), "--kind", "task-response"]
    assert run(store, *reply, "--meta", "status=done", "-m", "done", "--quiet") == 0
    anchored = [m for m in store.valid_messages() if m.kind == "task-response"][0].meta["in_reply_to"]
    assert anchored == {"--to-id the first copy": first.id, "--to-id the second copy": second.id}.get(how, anchored)
    assert anchored in (first.id, second.id)  # --to-request picks one of the copies
    assert delivered(store, mode=mode) == []  # either copy's answer covers the other
    assert progress(store, mode=mode) == second.id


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


@pytest.mark.parametrize("mode", MODES)
def test_a_task_fan_out_resumed_after_the_first_recipient_answered(store, monkeypatch, mode):
    """The fan-out reaches beta but not gamma; beta answers; the lead resumes the batch. The resume sends gamma its
    copy and nothing to beta, who finished: beta's wrapper runs nothing and gamma's runs its own copy once."""
    real = Store.send

    def gamma_lost(self, *args, **kwargs):
        if kwargs.get("recipient") == "gamma":
            raise OSError("gamma's copy was not written")
        return real(self, *args, **kwargs)

    fan_out = ["broadcast", "--from", "alpha", "--to-role", "builder", "--kind", "task", "--meta", f"request_id={RID}"]
    with monkeypatch.context() as partial:
        partial.setattr(Store, "send", gamma_lost)
        assert run(store, *fan_out, "-m", "Do it.", "--quiet") == 5  # partial: beta has a copy, gamma none
    (beta_copy,) = [m for m in store.valid_messages() if m.kind == "task"]
    answer(store, beta_copy.id)
    assert run(store, "broadcast", "--from", "alpha", "--resume", beta_copy.meta["broadcast_id"], "--quiet") == 0
    copies = {
        seat: [m.id for m in store.valid_messages() if m.kind == "task" and m.recipient == seat]
        for seat in ("beta", "gamma")
    }
    assert delivered(store, "beta", mode=mode) == [] and progress(store, "beta", mode) == beta_copy.id
    assert delivered(store, "gamma", mode=mode) == copies["gamma"]  # beta's answer is not gamma's
    assert progress(store, "gamma", mode) == copies["gamma"][0]
    assert copies["beta"] == [beta_copy.id]  # the resume sent nothing to the seat that finished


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


def handled(store, message_id, seat="beta", mode="continuous"):
    """The seat consumed ``message_id`` earlier, where the loop keeps its progress."""
    if mode == "one-shot":
        store.mark_thread_seen(seat, RID, message_id)
    else:
        store.advance_cursor(seat, message_id)


# The landed-response resolver's two reads: (the store function, the resolver step that calls it).
LANDED_READS = {
    "the outer replay read": ("publication_ordered_messages", "resolve_landed_response"),
    "the inner validated read": ("publication_ordered_messages_with_durability", "_exact_landed_response"),
}


@pytest.mark.parametrize("policy", ["inactive", "detection"], ids=["default gate", "detection gate"])
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("read", list(LANDED_READS))
def test_an_unreadable_landed_response_read_pauses_the_copy(tmp_path, monkeypatch, read, mode, policy):
    """Only one of the resolver's own reads fails, after admission let the copy through: the copy is paused (no
    child call, no progress), never treated as unanswered work."""
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    if policy == "detection":
        rules = tmp_path / "policy.json"
        rules.write_text(json.dumps({"schema_version": 1, "agents": {"beta": {"grade": "detection"}}}), "utf-8")
        monkeypatch.setenv("AGENTTALK_COMMIT_GATE_POLICY", str(rules))
    store = _store(tmp_path / "store")
    first = task(store)
    second = again(store, first)
    answer(store, first.id)
    handled(store, first.id, mode=mode)
    function, step = LANDED_READS[read]
    real = getattr(Store, function)
    reached = []

    def landed_read_fails(self, *args, **kwargs):
        caller = sys._getframe(1)
        if caller.f_code.co_name == step:  # this read of the resolver, and no other read
            reached.append(caller.f_locals["record"]["id"])
            raise OSError("the landed-response read failed")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Store, function, landed_read_fails)
    assert delivered(store, mode=mode) == []
    assert second.id in reached  # the resolver ran for the copy and its read failed
    assert progress(store, mode=mode) == first.id  # paused: the copy is not consumed


# --------------------------------------------------------------------------------------------- restart
class _Crash(BaseException):
    """The wrapper process dies here."""


@pytest.mark.parametrize("policy", ["inactive", "detection"], ids=["default gate", "detection gate (retains)"])
@pytest.mark.parametrize("where", ["after the first copy's commit", "before the copy's cursor commit"])
@pytest.mark.parametrize("mode", MODES)
def test_a_restarted_wrapper_still_skips_the_copy(tmp_path, monkeypatch, mode, where, policy):
    """Under a configured detection gate the landed copy is retained in the ledger before its cursor commit. The
    one-shot loop's commit is the request's seen pointer, with the same two commit functions."""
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
        assert delivered(store, gate=gate, mode=mode, max_turns=1) == []  # the first copy committed, not the copy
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
                delivered(store, gate=gate, calls=crashed, mode=mode)
            assert crashed == []  # the copy was never handed to the assistant
    assert progress(store, mode=mode) == first.id  # the copy's cursor commit has not happened
    fresh = Store(store.root)  # a new process: a new store and a new gate
    calls = delivered(fresh, gate=DetectionCommitGate.from_environment(fresh, "beta", fence="wrapper-test"), mode=mode)
    assert calls == [] and progress(fresh, mode=mode) == second.id  # no child call; the cursor still moves on


# --------------------------------------------------------------------------------------------- no new state
_ISO = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z"
_LEDGER = r"/\.agenttalk/state/owed-action/ledger(?:\.checkpoint)?\.json"
# The only values two stores can never share, by their full place (file, key, list position, with message ids named
# by role), with the shape each must have. Nothing else is replaced. No file is exempt: no lock file stays behind,
# and the lock generation files are compared.
NONDETERMINISTIC = {
    r"/\.agenttalk/config\.json/created_at": _ISO,
    r"/\.agenttalk/\.config\.lock\.generation": r"\x00agenttalk-config-lock-generation-v1:[0-9a-f]{32}",
    r"/\.agenttalk/messages/<(?:first|second|answer)>\.json/ts": _ISO,
    r"/\.agenttalk/state/beta\.heartbeat": _ISO,
    r"/\.agenttalk/state/message-publication-order\.anchor\.json/chain_digest": r"[0-9a-f]{64}",
    r"/\.agenttalk/state/owed-action/(?:ledger|ledger\.checkpoint|epoch-anchor)\.json/store_epoch": r"[0-9a-f]{32}",
    _LEDGER + r"/transitions\[\d+\]/(?:at|data/timestamp)": _ISO,
    _LEDGER + r"/cursor_dispositions/beta/at": _ISO,
    _LEDGER + r"/no_admission_claims/<second>/(?:finalized_at|cursor_projection_completed_at)": _ISO,
}
TOKENS = ("<first>", "<second>", "<answer>", "<a copy>", "<root>", "<session>", "<value first at ")


def _contents(store, roles: dict, named_values: list | None = None) -> dict:
    """Every stored file, by path, with its whole contents: JSON parsed, any other file as text. Known identities are
    replaced exactly: message ids by the role they play, the store's own folder and its session id. A named
    nondeterministic value is replaced by the place it first appears, so equal values share a token and two different
    values never do. Nothing else is reduced: every other value, key, list entry, file and text counts."""
    root = store.root
    session = json.loads((root / ".agenttalk" / "config.json").read_text("utf-8"))["session_id"]
    identities = {**roles, session: "<session>", str(root): "<root>", root.as_posix(): "<root>"}
    identities[json.dumps(str(root))[1:-1]] = "<root>"
    first_at: dict = {}  # each named value -> the token for the place it first appears

    def same(text: str) -> str:
        assert not any(token in text for token in TOKENS), text  # a token in the store itself would collide
        for identity, name in identities.items():
            text = text.replace(identity, name)
        return text

    def named(where: str, value):
        shape = next((shape for place, shape in NONDETERMINISTIC.items() if re.fullmatch(place, where)), None)
        if shape is None:
            return value
        assert isinstance(value, str) and re.fullmatch(shape, value), (where, value)  # a named place holds its shape
        if named_values is not None:
            named_values.append((shape, value))
        return first_at.setdefault(value, f"<value first at {where}>")

    def walk(value, where: str):
        if isinstance(value, dict):
            return {same(key): walk(item, f"{where}/{same(key)}") for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item, f"{where}[{index}]") for index, item in enumerate(value)]
        return named(where, same(value) if isinstance(value, str) else value)

    found = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            name, text = same(path.relative_to(root).as_posix()), path.read_text(encoding="utf-8")
            try:
                found[name] = walk(json.loads(text), f"/{name}")
            except ValueError:
                found[name] = walk(text, f"/{name}")
    assert len(set(first_at.values())) == len(first_at)  # no two different values became one token
    return found


def _leaves(value, where: str = "") -> dict:
    """Every value at its full path (file, key, list position): a difference anywhere names the exact place."""
    if isinstance(value, dict) and value:
        return {leaf: item for key, part in value.items() for leaf, item in _leaves(part, f"{where}/{key}").items()}
    if isinstance(value, list) and value:
        return {leaf: item for key, part in enumerate(value) for leaf, item in _leaves(part, f"{where}[{key}]").items()}
    return {where: value}


def _differences(left: dict, right: dict) -> dict:
    left, right = _leaves(left), _leaves(right)
    missing = object()
    return {
        path: (left.get(path, missing), right.get(path, missing))
        for path in sorted(left | right)
        if left.get(path, missing) != right.get(path, missing) or type(left.get(path)) is not type(right.get(path))
    }


LEDGERS = (".agenttalk/state/owed-action/ledger.json", ".agenttalk/state/owed-action/ledger.checkpoint.json")


def _one_anchor(state: dict, anchored: str) -> None:
    """The one difference by design, wherever the store already records it: which copy the answer anchors (the
    answer itself and, under a gate's ledger, its projection of the answer and the one revision it adds to the
    anchored message's scoped revision counter)."""
    answer_meta = state[".agenttalk/messages/<answer>.json"]["meta"]
    assert answer_meta["in_reply_to"] == anchored
    answer_meta["in_reply_to"] = "<a copy>"
    for ledger in (state[path] for path in LEDGERS if path in state):
        assert ledger["messages"]["<answer>"]["in_reply_to"] == anchored
        ledger["messages"]["<answer>"]["in_reply_to"] = "<a copy>"
        revisions = ledger["scoped_revisions"]
        revisions[anchored] -= 1
        if not revisions[anchored]:
            del revisions[anchored]
        revisions["<a copy>"] = 1


# The only files a wrapper run that skips the later copy changes, with or without a configured gate: the seat's
# cursor, heartbeat and waiting-lock generation, and the owed-action ledger the run writes (with its checkpoint, epoch
# anchor and lock generation). The ledger holds only these records and transitions: the three messages the run read
# and, under a detection gate, the retention of the landed copy (its claim, finalization and cursor disposition).
RUN_CHANGES = [
    ".agenttalk/state/.beta.waiting.lock.generation",
    ".agenttalk/state/beta.cursor",
    ".agenttalk/state/beta.heartbeat",
    ".agenttalk/state/owed-action/.ledger.lock.generation",
    ".agenttalk/state/owed-action/epoch-anchor.json",
    ".agenttalk/state/owed-action/ledger.checkpoint.json",
    ".agenttalk/state/owed-action/ledger.json",
]
READ = ["BUS_RECORD_APPENDED"] * 3
RECORDS = {"schema_version", "store_epoch", "append_sequence", "revision", "messages", "scoped_revisions", "telemetry"}
LEDGER = {
    "inactive": (RECORDS | {"transitions"}, READ),
    "detection": (
        RECORDS | {"transitions", "no_admission_claims", "cursor_dispositions"},
        [
            *READ,
            "SEMANTICALLY_NOT_OWED",
            "PRE_ADMISSION_TERMINAL_NORMALIZED",
            "PRE_ADMISSION_FINALIZED",
            "CURSOR_PROJECTION_RESERVED",
            "CURSOR_PROJECTION_COMPLETED",
        ],
    ),
}


def _repeatable_clock(monkeypatch, start: datetime):
    """From here on, every time the store writes is the next millisecond after ``start``; the returned clock is the
    one to give the wrapper's gate (its ``now``), and its ``issued`` holds every time it gave out. The same writes get
    the same times in every store, all different, so two stored times are equal only by design (a copy of one time),
    never because the real clock happened to repeat a value in one store and not the other."""
    ticks, issued = itertools.count(1), set()

    def now_iso() -> str:
        moment = (start + timedelta(milliseconds=next(ticks))).isoformat(timespec="microseconds")
        issued.add(moment.replace("+00:00", "Z"))
        return moment.replace("+00:00", "Z")

    monkeypatch.setattr(store_module, "_now_iso", now_iso)  # config, message, heartbeat and store record times
    monkeypatch.setattr(obligations, "_now_iso", now_iso)  # any ledger time taken outside a gate
    now_iso.issued = issued
    return now_iso


def _gate(store, clock, seat="beta"):
    """The wrapper's gate as ``DetectionCommitGate.from_environment`` builds it, with the repeatable clock as its
    ``now``: the ledger's transition, claim and disposition times."""

    def policy():
        return obligations.PolicySnapshot.from_environment(seat)

    return DetectionCommitGate(store, seat, policy(), fence="wrapper-test", now=clock, policy_loader=policy)


NOTED = {"note": "a" * 16, "deadline": "2026-12-31T00:00:00.000000Z"}  # ordinary values a normaliser must not hide


@pytest.mark.parametrize("policy", ["inactive", "detection"], ids=["default gate", "detection gate (retains)"])
def test_a_skipped_copy_stores_exactly_what_an_exact_answer_stores(tmp_path, monkeypatch, policy):
    """Two stores with the same three messages; the wrapper decides only the later copy. In the control the answer
    is anchored to that copy itself (today's exact path), in the other to the earlier copy (the skip). Every stored
    file must then hold the same contents, before and after the wrapper ran, apart from that one anchor; and the
    wrapper run changes only the named files."""
    monkeypatch.delenv("AGENTTALK_COMMIT_GATE_POLICY", raising=False)
    if policy == "detection":
        rules = tmp_path / "policy.json"
        rules.write_text(json.dumps({"schema_version": 1, "agents": {"beta": {"grade": "detection"}}}), "utf-8")
        monkeypatch.setenv("AGENTTALK_COMMIT_GATE_POLICY", str(rules))
    before, after = {}, {}
    start = datetime.now(timezone.utc)
    for name, anchored in (("skipped", "<first>"), ("control", "<second>")):
        clock = _repeatable_clock(monkeypatch, start)  # each store from the same start: the same times
        store = _store(tmp_path / name)
        first = task(store, **NOTED)
        second = again(store, first)
        reply = answer(store, first.id if anchored == "<first>" else second.id)
        store.advance_cursor("beta", first.id)  # the first copy was handled earlier
        roles = {first.id: "<first>", second.id: "<second>", reply.id: "<answer>"}
        before[name] = _contents(store, roles)
        assert delivered(store, gate=_gate(store, clock)) == []
        assert store.cursor("beta") == second.id
        stored: list = []
        after[name] = _contents(store, roles, stored)
        times = {value for shape, value in stored if shape == _ISO}
        assert times and times <= clock.issued, times - clock.issued  # every stored time came from the clock
        _one_anchor(before[name], anchored)
        _one_anchor(after[name], anchored)
    assert _differences(before["skipped"], before["control"]) == {}
    assert _differences(after["skipped"], after["control"]) == {}  # no new file, key, value or list entry
    state, then = before["skipped"], after["skipped"]
    assert sorted(path for path in state | then if state.get(path) != then.get(path)) == RUN_CHANGES
    assert LEDGERS[0] not in state  # the run writes the ledger
    ledger = then[LEDGERS[0]]
    filled = {key for key, value in ledger.items() if value}
    assert (filled, [step["transition"] for step in ledger["transitions"]]) == LEDGER[policy]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _edit(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")


def _record(suffix):
    def plant(root: Path, first, second) -> str:
        _write(root / f".agenttalk/state/completed/{second.id}{suffix}", json.dumps({"completed": second.id}))
        return f"/.agenttalk/state/completed/<second>{suffix}/completed"

    return plant


def _note(root: Path, first, second) -> str:
    _edit(root / f".agenttalk/messages/{first.id}.json", "a" * 16, "b" * 16)
    return "/.agenttalk/messages/<first>.json/meta/note"


def _deadline(root: Path, first, second) -> str:
    _edit(root / f".agenttalk/messages/{first.id}.json", '"2026-12-31', '"2030-12-31')
    return "/.agenttalk/messages/<first>.json/meta/deadline"


def _list_entry(root: Path, first, second) -> str:
    config = json.loads((root / ".agenttalk/config.json").read_text("utf-8"))
    config["agents"].append("gamma")
    _write(root / ".agenttalk/config.json", json.dumps(config))
    return "/.agenttalk/config.json/agents[3]"


def _equal_times(root: Path, first, second) -> str:
    _edit(root / f".agenttalk/messages/{second.id}.json", second.ts, first.ts)
    return "/.agenttalk/messages/<second>.json/ts"


VISIBLE = {
    "a completion record as .json": _record(".json"),
    "the same record as .lock": _record(".lock"),
    "an ordinary note changed": _note,
    "a deadline changed from 2026 to 2030": _deadline,
    "an entry added to an existing list": _list_entry,
    "two different times made equal": _equal_times,
}


@pytest.mark.parametrize("change", list(VISIBLE))
def test_the_content_compare_keeps_every_change_visible(store, monkeypatch, change):
    """The compare's own control: a record or file added, or a value changed, after a skip is a difference at its
    place. A named place that no longer holds its shape is an error, never a token."""
    clock = _repeatable_clock(monkeypatch, datetime.now(timezone.utc))  # the copies' times differ by construction
    first = task(store, **NOTED)
    second = again(store, first)
    reply = answer(store, first.id)
    store.advance_cursor("beta", first.id)
    assert delivered(store, gate=_gate(store, clock)) == []
    roles = {first.id: "<first>", second.id: "<second>", reply.id: "<answer>"}
    then = _contents(store, roles)
    place = VISIBLE[change](store.root, first, second)
    assert place in _differences(then, _contents(store, roles))
    _write(store.state_dir / "beta.heartbeat", "later")
    with pytest.raises(AssertionError, match="beta.heartbeat"):
        _contents(store, roles)
