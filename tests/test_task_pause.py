"""#1027 part 1, slice 1: a paused task (red first; written before the product code).

A member pauses an open task by sending its requester an ordinary accepted ``task-response`` that also carries
``pause_state=paused`` and ``pause_reason=<reason>``. The views (threads, work board, status, overview, dashboard
data) show ``paused since <UTC timestamp>: <reason>`` for that member until a plain accepted, done, declined or
rescind clears it. The wire shape is the one the 48-cell compatibility probe passed on readers 0.102.0-0.106.0 and
master 651a6486; this file pins the plan's behaviour (plan revision 3, the maintainers' GO with P2-A, P3-A, P3-B).

Decisions this file pins where the plan leaves a detail open (each named in the test that pins it):

* the JSON ``pause`` object is ``{"state": "paused", "since": <the pause reply's own ts>, "reason": <reason>}``,
  or ``{"state": "unknown"}``; it sits on the affected row only and nowhere on an unpaused one;
* the shown time is the pause reply's ``ts`` exactly as stored;
* "unknown" (P3-A): the store's durable publication order is unavailable (``publication_ordered_messages_with_
  durability`` reports ``False``: here the order sidecar and its anchor were removed, the shape of a store from before
  the order file existed) AND that member's history on the request holds a pause plus a later-or-earlier event that
  would change the answer if the two swapped (here: pause then plain accepted). A lone pause stays certain;
* P2-A: the "no pause after completion" refusal and the display follow one pause projection over the request's own
  history, not either view's task state. A done/declined/rescind ends the pause; the worker's own accepted after a
  done does not reopen it (a pause stays refused). A requester's re-ask after the done (same request id, a new task
  opener, requester to member) is a legitimate reopen: a fresh pause is accepted and shown from its own time;
* P3-B: a pause on a request that a later dispatch replaced (``supersedes``) is not shown, in any view;
* refusals are ``ValueError`` (command line: a non-zero exit), publish nothing and never repeat either value.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from agenttalk import cli, signing, web
from agenttalk import store as store_mod
from agenttalk import work_board as W
from agenttalk.store import Store

REASON_RULE = "pause_reason must be one printable line of 1 to 64 UTF-8 bytes"
STATE_RULE = "pause_state must be paused and paired with pause_reason on an accepted task-response"
RECORDED = "Pause recorded. Readers without pause display show this as accepted work; pause display first appears in "
UNKNOWN = "pause state unknown"
TAGS = {"work_item": "pause-1027", "stage": "build", "no_gates_reason": "tracked outside local gates"}
GOLDEN = Path(__file__).parent / "golden" / "task_pause_unpaused_89457248.json"


# ---------------------------------------------------------------- helpers


def _bus(root: Path, seats=("lead", "alpha", "beta")) -> Store:
    store = Store(root)
    store.init(list(seats))
    store.set_role("lead", "lead")
    return store


def _task(store: Store, rid: str, to: str = "alpha", *, tagged: bool = False, **extra):
    meta = {"request_id": rid, **(TAGS if tagged else {}), **extra}
    return store.send(sender="lead", recipient=to, kind="task", body="work", meta=meta)


def _reply(store: Store, opener, status: str | None = "accepted", **extra):
    meta = {"request_id": opener.meta["request_id"], "in_reply_to": opener.id, **extra}
    if status is not None:
        meta["status"] = status
    return store.send(sender=opener.recipient, recipient=opener.sender, kind="task-response", body="reply", meta=meta)


def _pause(store: Store, opener, reason: str = "waiting for the lead's answer"):
    return _reply(store, opener, "accepted", pause_state="paused", pause_reason=reason)


def _rescind(store: Store, opener):
    return store.send(
        sender=opener.sender,
        recipient=opener.recipient,
        kind="rescind",
        body="cancelled",
        meta={"request_id": opener.meta["request_id"]},
    )


def _cli(capsys, root: Path, *argv: str) -> tuple[int, str, str]:
    capsys.readouterr()
    try:
        rc = cli.main(["--root", str(root), *argv])
    except SystemExit as exc:
        rc = 0 if exc.code is None else exc.code
    out = capsys.readouterr()
    return int(rc or 0), out.out, out.err


def _strict_json(text: str):
    def refuse(token):
        raise ValueError(f"non-standard JSON constant {token}")

    return json.loads(text, parse_constant=refuse)


def _thread_rows(capsys, root: Path, agent: str) -> list[dict]:
    rc, out, err = _cli(capsys, root, "threads", "--for", agent, "--all", "--json")
    assert rc == 0, err
    return _strict_json(out)["threads"]


def _row(capsys, root: Path, agent: str, rid: str) -> dict:
    rows = [r for r in _thread_rows(capsys, root, agent) if r["request_id"] == rid]
    assert len(rows) == 1, rows
    return rows[0]


def _thread_line(capsys, root: Path, agent: str, rid: str) -> str:
    rc, out, err = _cli(capsys, root, "threads", "--for", agent, "--all")
    assert rc == 0, err
    lines = [line for line in out.splitlines() if f" {rid} " in f" {line} "]
    assert len(lines) == 1, out
    return lines[0]


def _pause_entries(payload) -> list[dict]:
    """Every JSON object, at any depth, that carries a ``pause`` key."""
    found: list[dict] = []

    def walk(node):
        if isinstance(node, dict):
            if "pause" in node:
                found.append(node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(payload)
    return found


def _shown(pause_msg) -> dict:
    return {"state": "paused", "since": pause_msg.ts, "reason": pause_msg.meta["pause_reason"]}


def _display(pause_msg) -> str:
    return f"paused since {pause_msg.ts}: {pause_msg.meta['pause_reason']}"


def _obligation(store: Store, rid: str, member: str) -> dict:
    board = W.reduce(store.valid_messages(), lead="lead")
    rows = [
        o for item in board["items"] for o in item["obligations"] if o["request_id"] == rid and o["recipient"] == member
    ]
    assert len(rows) == 1, board
    return rows[0]


def _web_state(store: Store) -> dict:
    return web.build_state([web.RootDescriptor(store=store, label="pause-test")])


def _all_json_views(capsys, store: Store) -> dict:
    """Every JSON view a pause may reach, for 'no pause anywhere' checks."""
    root = store.root
    views = {f"threads:{a}": _thread_rows(capsys, root, a) for a in store.load_config()["agents"]}
    for name, argv in (("status", ("status", "--json")), ("overview", ("overview", "--json"))):
        rc, out, err = _cli(capsys, root, *argv)
        assert rc == 0, err
        views[name] = _strict_json(out)
    views["board"] = W.reduce(store.valid_messages(), lead="lead")
    views["web"] = _web_state(store)
    return views


def _all_text_views(capsys, store: Store) -> str:
    root = store.root
    chunks = []
    for argv in [("threads", "--for", a, "--all") for a in store.load_config()["agents"]] + [
        ("status",),
        ("overview",),
    ]:
        rc, out, err = _cli(capsys, root, *argv)
        assert rc == 0, err
        chunks.append(out)
    return "\n".join(chunks)


def _count(store: Store) -> int:
    return len(store.valid_messages())


def _assert_refused(store: Store, send, *, rule: str | None, secret_values=()) -> ValueError:
    before = _count(store)
    with pytest.raises(ValueError) as caught:
        send()
    text = str(caught.value)
    if rule is not None:
        assert rule in text, text
    for value in secret_values:
        if value.strip():
            assert value not in text, "a refusal repeated a supplied value"
    assert _count(store) == before, "a refused pause published something"
    return caught.value


# ---------------------------------------------------------------- since, re-pause, resume (P2-2)


def test_pause_since_repause_and_resume_repause(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-p")
    first = _pause(store, task, "waiting for the lead's answer")
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-p").get("pause") == _shown(first)
        assert _display(first) in _thread_line(capsys, tmp_path, agent, "tk-p")

    again = _pause(store, task, "still waiting, new question sent")
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-p").get("pause") == _shown(again), "re-pause must move since"

    _reply(store, task, "accepted")  # a plain accepted resumes
    for agent in ("lead", "alpha"):
        assert "pause" not in _row(capsys, tmp_path, agent, "tk-p")
        assert "paused since" not in _thread_line(capsys, tmp_path, agent, "tk-p")

    last = _pause(store, task, "blocked on the review")
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-p").get("pause") == _shown(last), "pause, accepted, pause: last"


def test_pause_uses_publication_order_when_timestamps_go_backwards(tmp_path, capsys, monkeypatch):
    store = _bus(tmp_path)
    task = _task(store, "tk-clock", tagged=True)
    times = iter(("2030-01-01T00:00:00Z", "2020-01-01T00:00:00Z"))
    monkeypatch.setattr(store_mod, "_now_iso", lambda: next(times))
    _pause(store, task, "first")
    latest = _pause(store, task, "second")
    assert _row(capsys, tmp_path, "lead", "tk-clock").get("pause") == _shown(latest)
    assert _obligation(store, "tk-clock", "alpha").get("pause") == _shown(latest)


# ---------------------------------------------------------------- accepted after done (P2-1)


def test_done_then_accepted_has_no_pause_in_any_view(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-d", tagged=True)
    paused = _pause(store, task)
    _reply(store, task, "done", verdict="done")
    _reply(store, task, "accepted")  # the worker's own accepted after the done

    # existing behaviour, unchanged by this slice: the thread reopens, the board stays done
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-d")["state"] not in ("closed", "closed-superseded")
    assert _obligation(store, "tk-d", "alpha")["state"] == "done"

    views = _all_json_views(capsys, store)
    assert _pause_entries(views) == [], "a done ends the pause in every view"
    assert "paused since" not in _all_text_views(capsys, store)
    assert paused.meta["pause_reason"] not in _all_text_views(capsys, store)

    # and the worker's accepted did not reopen the pause window: a new pause is refused
    _assert_refused(store, lambda: _pause(store, task, "pausing again"), rule=None, secret_values=["pausing again"])


# ---------------------------------------------------------------- refused after closure, under the lock (P2-3)


@pytest.mark.parametrize("closure", ["done", "declined", "rescind"])
def test_pause_on_done_declined_rescinded_is_refused_under_lock(tmp_path, closure):
    store = _bus(tmp_path)
    task = _task(store, "tk-c")  # a real task opener; the pause goes member -> requester (the guarded direction)
    if closure == "rescind":
        _rescind(store, task)
    else:
        _reply(store, task, closure)
    err = _assert_refused(store, lambda: _pause(store, task, "too late"), rule=None, secret_values=["too late"])
    assert "pause_state" in str(err) or isinstance(err, store_mod.RescindedResponseRefused)


@pytest.mark.parametrize("closure", ["done", "declined", "rescind"])
def test_pause_racing_a_close_is_refused_under_the_publication_lock(tmp_path, monkeypatch, closure):
    """The close lands after the pause's payload is prepared but before it is published (inside the lock)."""
    store = _bus(tmp_path)
    task = _task(store, "tk-r")
    real_write = store_mod._write_text_exclusive
    fired = []

    def close_in_between(path, payload):
        result = real_write(path, payload)
        if not fired:
            fired.append(True)
            if closure == "rescind":
                _rescind(store, task)
            else:
                _reply(store, task, closure)
        return result

    monkeypatch.setattr(store_mod, "_write_text_exclusive", close_in_between)
    before = _count(store)
    with pytest.raises(ValueError):
        _pause(store, task, "racing the close")
    assert fired
    responses = [m for m in store.valid_messages() if m.kind == "task-response"]
    assert not any("pause_state" in m.meta for m in responses), "the pause slipped past the close"
    assert _count(store) == before + 1  # only the close itself


def test_pause_after_a_member_close_is_not_refused_for_another_request(tmp_path):
    """Control: the closed-task check is per request and member; another open task still pauses."""
    store = _bus(tmp_path)
    closed = _task(store, "tk-closed")
    _reply(store, closed, "done")
    other = _task(store, "tk-open")
    paused = _pause(store, other, "fine to pause")
    assert paused.meta["pause_state"] == "paused"


# ---------------------------------------------------------------- the fields only on an accepted task reply (P2-3)


def _review_pair(store: Store):
    opener = store.send(
        sender="lead", recipient="alpha", kind="review-request", body="review", meta={"request_id": "rq-p"}
    )
    return opener


_R1, _TR = "secret-reason-r1", "task-response"
_FIELD_CASES = {
    "on-done": ({"status": "done", "pause_state": "paused", "pause_reason": _R1}, _TR),
    "on-declined": ({"status": "declined", "pause_state": "paused", "pause_reason": _R1}, _TR),
    "no-status": ({"verdict": "done", "pause_state": "paused", "pause_reason": _R1}, _TR),
    "review-result": ({"status": "approved", "pause_state": "paused", "pause_reason": _R1}, "review-result"),
    "plain-message": ({"pause_state": "paused", "pause_reason": _R1}, "message"),
    "state-only": ({"status": "accepted", "pause_state": "paused"}, _TR),
    "reason-only": ({"status": "accepted", "pause_reason": _R1}, _TR),
    "wrong-case": ({"status": "accepted", "pause_state": "Paused", "pause_reason": _R1}, _TR),
    "upper-case": ({"status": "accepted", "pause_state": "PAUSED", "pause_reason": _R1}, _TR),
    "padded-right": ({"status": "accepted", "pause_state": "paused ", "pause_reason": _R1}, _TR),
    "padded-left": ({"status": "accepted", "pause_state": " paused", "pause_reason": _R1}, _TR),
    "other-value": ({"status": "accepted", "pause_state": "resumed", "pause_reason": _R1}, _TR),
    "empty-state": ({"status": "accepted", "pause_state": "", "pause_reason": _R1}, _TR),
}


@pytest.mark.parametrize("case", sorted(_FIELD_CASES))
def test_pause_fields_only_on_accepted_task_reply(tmp_path, case):
    store = _bus(tmp_path)
    fields, kind = _FIELD_CASES[case]
    if kind == "review-result":
        opener = _review_pair(store)
        meta = {"request_id": "rq-p", "in_reply_to": opener.id, **fields}
        if fields.get("status") == "approved":
            meta.update(
                {
                    "risk_class": "none",
                    "release_blocker": "no",
                    "tests_referenced": "n/a",
                    "tests_executed": "n/a",
                    "evidence": "n/a",
                    "residual_risk": "n/a",
                    "na_reason": "lightweight review",
                }
            )
    else:
        opener = _task(store, "tk-f")
        meta = {"request_id": "tk-f", "in_reply_to": opener.id, **fields}

    def send():
        store.send(sender="alpha", recipient="lead", kind=kind, body="reply", meta=meta)

    state = fields.get("pause_state", "")
    echoes = [fields.get("pause_reason", ""), "" if state.strip() == "paused" else state]
    _assert_refused(store, send, rule=STATE_RULE, secret_values=echoes)


@pytest.mark.parametrize("key,value", [("pause_state", "paused"), ("pause_reason", "same reason")])
def test_duplicate_pause_flag_on_the_command_line_is_refused_even_when_equal(tmp_path, capsys, key, value):
    store = _bus(tmp_path)
    task = _task(store, "tk-dup")
    before = _count(store)
    argv = [
        "reply",
        "--from",
        "alpha",
        "--to-id",
        task.id,
        "--kind",
        "task-response",
        "--meta",
        "status=accepted",
        "--meta",
        "pause_state=paused",
        "--meta",
        "pause_reason=same reason",
        "--meta",
        f"{key}={value}",
        "-m",
        "paused",
    ]
    rc, out, err = _cli(capsys, tmp_path, *argv)
    assert rc != 0, out
    assert key in out + err
    assert "same reason" not in out + err
    assert _count(store) == before


def test_wrong_case_on_the_command_line_is_refused_with_the_rule(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-cli")
    before = _count(store)
    rc, out, err = _cli(
        capsys,
        tmp_path,
        "reply",
        "--from",
        "alpha",
        "--to-id",
        task.id,
        "--kind",
        "task-response",
        "--meta",
        "status=accepted",
        "--meta",
        "pause_state=Paused",
        "--meta",
        "pause_reason=private detail 42",
        "-m",
        "paused",
    )
    assert rc != 0
    assert STATE_RULE in out + err
    assert "private detail 42" not in out + err and "Paused" not in out + err
    assert _count(store) == before


# ---------------------------------------------------------------- reason bytes and display safety (P2-4)

_GOOD_REASONS = {
    "one-byte": "x",
    "64-ascii": "a" * 64,
    "64-bytes-of-two-byte-chars": "\u00e9" * 32,
    "63-plus-one-two-byte": "a" * 62 + "\u00e9",
    "printable-punctuation": "waiting on #12: the lead's call (soon)",
    "non-ascii-words": "na\u00efve caf\u00e9 r\u00e9sum\u00e9",
}

_BAD_REASONS = {
    "65-ascii": "a" * 65,
    "65-bytes-two-byte-chars": "\u00e9" * 32 + "a",
    "multibyte-straddles-64": "a" * 63 + "\u00e9",
    "empty": "",
    "space-only": " ",
    "whitespace-only": " \u3000 ",
    "esc-sequence": "\x1b[31mred",
    "newline": "line one\nline two",
    "carriage-return": "line one\rline two",
    "tab": "tab\there",
    "nul": "nul\x00here",
    "del": "del\x7fhere",
    "c1-control": "c1\x85here",
    "bidi-override": "\u202eevil",
    "bidi-isolate": "a\u2066b\u2069",
    "bidi-mark": "mark\u200f",
    "lone-surrogate": "bad\ud800utf8",
}


@pytest.mark.parametrize("case", sorted(_BAD_REASONS))
def test_reason_bytes_and_display_safety_refusals(tmp_path, case):
    store = _bus(tmp_path)
    task = _task(store, "tk-b")
    reason = _BAD_REASONS[case]
    _assert_refused(store, lambda: _pause(store, task, reason), rule=REASON_RULE, secret_values=[reason])


@pytest.mark.parametrize("case", sorted(_GOOD_REASONS))
def test_reason_bytes_and_display_safety_accepted(tmp_path, capsys, case):
    store = _bus(tmp_path)
    task = _task(store, "tk-g")
    reason = _GOOD_REASONS[case]
    paused = _pause(store, task, reason)
    assert paused.meta["pause_reason"] == reason
    assert _row(capsys, tmp_path, "lead", "tk-g").get("pause") == _shown(paused)
    assert _display(paused) in _thread_line(capsys, tmp_path, "lead", "tk-g")


@pytest.mark.parametrize("planted", ["\x1b[2Jwiped", "two\nlines", "\u202eevil", "a" * 65])
def test_invalid_historical_reason_is_never_rendered(tmp_path, capsys, planted):
    """A record written before validation existed (or by a bypassing writer) carries an invalid reason."""
    store = _bus(tmp_path)
    task = _task(store, "tk-h")
    paused = _pause(store, task, "PLACEHOLDER")
    path = store.messages_dir / f"{paused.id}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["meta"]["pause_reason"] = planted
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    assert any(m.id == paused.id for m in store.valid_messages()), "the planted record must stay readable"

    text = _all_text_views(capsys, store)
    views = _all_json_views(capsys, store)
    assert planted not in text
    for entry in _pause_entries(views):
        assert entry["pause"].get("reason") != planted
    for visible in ("\x1b", "\u202e"):
        if visible in planted:
            assert visible not in text


@pytest.mark.parametrize("state", ["paused", "unrecognized"])
def test_unsafe_stored_pause_metadata_is_not_exposed_in_any_view(tmp_path, capsys, state):
    store = _bus(tmp_path)
    task = _task(store, "tk-unsafe", tagged=True)
    paused = _pause(store, task, "placeholder")
    path = store.messages_dir / f"{paused.id}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["meta"].update(pause_state=state, pause_reason="unsafe\x1b[2J\nINJECTED\u202e")
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    assert any(m.id == paused.id for m in store.valid_messages())

    text = _all_text_views(capsys, store)
    views = _all_json_views(capsys, store)
    assert "\x1b" not in text and "\u202e" not in text and "INJECTED" not in text
    serialized = json.dumps(views, ensure_ascii=False)
    assert "\x1b" not in serialized and "\u202e" not in serialized and "INJECTED" not in serialized
    assert not _pause_entries(views)


def test_success_line_names_the_first_release_with_pause_display(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-s")
    rc, out, err = _cli(
        capsys,
        tmp_path,
        "reply",
        "--from",
        "alpha",
        "--to-id",
        task.id,
        "--kind",
        "task-response",
        "--meta",
        "status=accepted",
        "--meta",
        "pause_state=paused",
        "--meta",
        "pause_reason=waiting for input",
        "-m",
        "pausing",
    )
    assert rc == 0, err
    assert RECORDED in out + err
    assert "this version of agenttalk" in out + err
    assert "<release version>" not in out + err


def test_plain_accepted_reply_prints_no_pause_line(tmp_path, capsys):
    """Control: an ordinary accepted reply's output is unchanged."""
    store = _bus(tmp_path)
    task = _task(store, "tk-n")
    rc, out, err = _cli(
        capsys,
        tmp_path,
        "reply",
        "--from",
        "alpha",
        "--to-id",
        task.id,
        "--kind",
        "task-response",
        "--meta",
        "status=accepted",
        "-m",
        "on it",
    )
    assert rc == 0, err
    assert "Pause recorded" not in out + err


# ---------------------------------------------------------------- a task sent to two members (test e)


@pytest.mark.parametrize("both", [False, True])
def test_broadcast_combined_row_lists_each_paused_member(tmp_path, capsys, both):
    store = _bus(tmp_path)
    for seat in ("alpha", "beta"):
        store.write_health(seat, {"state": "running", "agenttalk_version": "0.106.0"})
    rc, out, err = _cli(
        capsys,
        tmp_path,
        "broadcast",
        "--from",
        "lead",
        "--all",
        "--kind",
        "task",
        "--meta",
        "request_id=tk-both",
        "-m",
        "work",
        "--quiet",
    )
    assert rc == 0, out + err
    copies = {m.recipient: m for m in store.valid_messages() if m.kind == "task"}
    paused = {"alpha": _pause(store, copies["alpha"], "alpha waits")}
    if both:
        paused["beta"] = _pause(store, copies["beta"], "beta waits")
    else:
        _reply(store, copies["beta"], "accepted")
    expected = [{"member": member, **_shown(msg)} for member, msg in sorted(paused.items())]
    row = _row(capsys, tmp_path, "lead", "tk-both")
    assert row.get("pauses") == expected and "pause" not in row
    text = _thread_line(capsys, tmp_path, "lead", "tk-both")
    for member, msg in paused.items():
        assert f"{member}: {_display(msg)}" in text
    web_rows = [r for root in _web_state(store)["roots"] for r in root["threads"] if r["request_id"] == "tk-both"]
    assert len(web_rows) == 1 and web_rows[0].get("pauses") == expected
    assert "pause" not in web_rows[0]


def test_pause_cannot_use_another_broadcast_members_opener(tmp_path, capsys):
    store = _bus(tmp_path)
    for seat in ("alpha", "beta"):
        store.write_health(seat, {"state": "running", "agenttalk_version": "0.106.0"})
    rc, out, err = _cli(
        capsys,
        tmp_path,
        "broadcast",
        "--from",
        "lead",
        "--all",
        "--kind",
        "task",
        "--meta",
        "request_id=tk-link",
        "-m",
        "work",
        "--quiet",
    )
    assert rc == 0, out + err
    beta = next(m for m in store.valid_messages() if m.kind == "task" and m.recipient == "beta")
    _assert_refused(
        store,
        lambda: store.send(
            sender="alpha",
            recipient="lead",
            kind="task-response",
            body="reply",
            meta={
                "request_id": "tk-link",
                "in_reply_to": beta.id,
                "status": "accepted",
                "pause_state": "paused",
                "pause_reason": "waiting",
            },
        ),
        rule=None,
    )
    alpha = next(m for m in store.valid_messages() if m.kind == "task" and m.recipient == "alpha")
    paused = _pause(store, alpha, "waiting")
    path = store.messages_dir / f"{paused.id}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["meta"]["in_reply_to"] = beta.id
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert "pause" not in _row(capsys, tmp_path, "alpha", "tk-link")


def test_two_members_only_one_paused(tmp_path, capsys):
    store = _bus(tmp_path)
    for seat in ("alpha", "beta"):
        store.write_health(seat, {"state": "running", "agenttalk_version": "0.106.0"})
    rc, out, err = _cli(
        capsys,
        tmp_path,
        "broadcast",
        "--from",
        "lead",
        "--all",
        "--kind",
        "task",
        "--meta",
        "request_id=tk-two",
        *[f"--meta={k}={v}" for k, v in TAGS.items()],
        "-m",
        "two members",
        "--quiet",
    )
    assert rc == 0, out + err
    copies = {m.recipient: m for m in store.valid_messages() if m.kind == "task"}
    assert sorted(copies) == ["alpha", "beta"]
    paused = _pause(store, copies["alpha"], "alpha waits")
    _reply(store, copies["beta"], "accepted")

    assert _row(capsys, tmp_path, "alpha", "tk-two").get("pause") == _shown(paused)
    assert "pause" not in _row(capsys, tmp_path, "beta", "tk-two")
    assert "paused since" not in _thread_line(capsys, tmp_path, "beta", "tk-two")
    assert _obligation(store, "tk-two", "alpha").get("pause") == _shown(paused)
    assert "pause" not in _obligation(store, "tk-two", "beta")
    rc, out, err = _cli(capsys, tmp_path, "threads", "--for", "lead", "--all")
    assert out.count("paused since") == 1, out


# ---------------------------------------------------------------- every view (thread, board, status, overview, web)


def test_status_overview_and_web_show_the_pause(tmp_path, capsys, monkeypatch):
    from agenttalk import overview

    monkeypatch.setattr(overview, "terminal_width", lambda: 240)
    store = _bus(tmp_path)
    task = _task(store, "tk-v", tagged=True)
    paused = _pause(store, task)
    assert _obligation(store, "tk-v", "alpha").get("pause") == _shown(paused)
    for argv in (("status",), ("overview",)):
        rc, out, err = _cli(capsys, tmp_path, *argv)
        assert rc == 0, err
        lines = [line for line in out.splitlines() if _display(paused) in line]
        assert lines and all("tk-v" in line for line in lines), out
    for argv in (("status", "--json"), ("overview", "--json")):
        rc, out, err = _cli(capsys, tmp_path, *argv)
        entries = [e for e in _pause_entries(_strict_json(out)) if e.get("request_id") == "tk-v"]
        assert entries and all(e["pause"] == _shown(paused) for e in entries), argv
    entries = [e for e in _pause_entries(_web_state(store)) if e.get("request_id") == "tk-v"]
    assert entries and all(e["pause"] == _shown(paused) for e in entries)


def test_pause_shows_in_a_signed_store(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("AGENTTALK_HMAC_KEY_FILE", str(tmp_path / "signing.key"))
    store = _bus(tmp_path)
    signing.init_key(store.project_id())
    assert store.signing_enforced()
    task = _task(store, "tk-sig")
    paused = _pause(store, task)
    assert paused.meta.get("signature")
    assert _row(capsys, tmp_path, "lead", "tk-sig").get("pause") == _shown(paused)


def test_overview_preserves_printable_unicode_in_pause_reason(tmp_path, capsys, monkeypatch):
    from agenttalk import overview

    monkeypatch.setattr(overview, "terminal_width", lambda: 240)
    store = _bus(tmp_path)
    paused = _pause(store, _task(store, "tk-unicode"), "café résumé")
    rc, out, err = _cli(capsys, tmp_path, "overview")
    assert rc == 0, err
    assert _display(paused) in out


# ---------------------------------------------------------------- P2-A: paused, done, re-asked


def _out_count(capsys, root: Path, needle: str) -> int:
    total = 0
    for agent in ("lead", "alpha", "beta"):
        rc, out, _ = _cli(capsys, root, "threads", "--for", agent, "--all")
        total += out.count(needle)
    return total


def test_paused_done_reask_then_fresh_pause_thread_views_agree(tmp_path, capsys):
    """Plain task. Re-ask after done reopens it; a fresh pause is accepted and shown from its own time."""
    store = _bus(tmp_path)
    task = _task(store, "tk-re")
    _pause(store, task, "first pause")
    _reply(store, task, "done")
    reask = _task(store, "tk-re")  # the requester asks again on the same request id
    for agent in ("lead", "alpha"):
        row = _row(capsys, tmp_path, agent, "tk-re")
        assert row["state"] not in ("closed", "closed-superseded")  # existing reopen rule, unchanged
        assert "pause" not in row, "(i) the old pause does not come back with the re-ask"
    fresh = _pause(store, reask, "second pause")  # (ii) accepted: the reopened work may pause
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-re").get("pause") == _shown(fresh)
    assert _out_count(capsys, tmp_path, "paused since") == 2  # once in the lead's view, once in alpha's


def test_paused_done_reask_on_a_tagged_task_board_and_thread_agree_on_no_pause(tmp_path, capsys):
    """Tagged task. Today a re-ask makes the item Unknown and every further tagged reply is refused
    ('work reference has ambiguous openers'): the fresh pause is refused before any pause rule, and no view shows
    a pause. Control on the base; pins that the pause work does not change it."""
    store = _bus(tmp_path)
    task = _task(store, "tk-ret", tagged=True)
    _pause(store, task, "first pause")
    _reply(store, task, "done", verdict="done")
    reask = _task(store, "tk-ret", tagged=True)
    _assert_refused(store, lambda: _pause(store, reask, "second pause"), rule=None, secret_values=["second pause"])
    assert _pause_entries(_all_json_views(capsys, store)) == []


# ---------------------------------------------------------------- P3-A: the exact case that is unknown


def _drop_durable_order(store: Store) -> None:
    for path in (store._message_publication_order_path, store._message_publication_order_anchor_path):
        if path.exists():
            path.unlink()
    _, durable = store.publication_ordered_messages_with_durability()
    assert durable is False


def test_pause_then_resume_without_durable_order_is_unknown(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-u")
    _pause(store, task, "waiting")
    _reply(store, task, "accepted")  # the resume; which came last now rests on a reconstructed order
    _drop_durable_order(store)
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-u").get("pause") == {"state": "unknown"}
        line = _thread_line(capsys, tmp_path, agent, "tk-u")
        assert UNKNOWN in line and "paused since" not in line
    rc, overview, err = _cli(capsys, tmp_path, "overview")
    assert rc == 0, err
    assert UNKNOWN in overview
    assert any(entry["pause"] == {"state": "unknown"} for entry in _pause_entries(_web_state(store)))


@pytest.mark.parametrize("drop_order", [True, False])
def test_cached_work_board_uses_the_same_unknown_pause_rule(tmp_path, drop_order):
    from agenttalk.envelope_snapshot import SnapshotService

    store = _bus(tmp_path)
    task = _task(store, "tk-cache", tagged=True)
    _pause(store, task, "waiting")
    _reply(store, task, "accepted")
    if drop_order:
        _drop_durable_order(store)
    snapshot = SnapshotService(store)
    assert snapshot.refresh()
    feed = snapshot.board()
    rows = [ob for item in feed["items"] for ob in item["obligations"] if ob["request_id"] == "tk-cache"]
    assert len(rows) == 1
    assert rows[0].get("pause") == ({"state": "unknown"} if drop_order else None)


def test_pause_then_resume_with_durable_order_shows_no_pause(tmp_path, capsys):
    """Paired positive for the unknown case: the same history with its order file intact is certain."""
    store = _bus(tmp_path)
    task = _task(store, "tk-u2")
    _pause(store, task, "waiting")
    _reply(store, task, "accepted")
    _, durable = store.publication_ordered_messages_with_durability()
    assert durable is True
    for agent in ("lead", "alpha"):
        assert "pause" not in _row(capsys, tmp_path, agent, "tk-u2")
    assert UNKNOWN not in _all_text_views(capsys, store)


def test_lone_pause_without_durable_order_is_still_certain(tmp_path, capsys):
    """No other event could swap with the pause, so the order cannot change the answer: still 'paused since'."""
    store = _bus(tmp_path)
    task = _task(store, "tk-u3")
    paused = _pause(store, task, "waiting")
    _drop_durable_order(store)
    for agent in ("lead", "alpha"):
        assert _row(capsys, tmp_path, agent, "tk-u3").get("pause") == _shown(paused)
    assert UNKNOWN not in _all_text_views(capsys, store)


# ---------------------------------------------------------------- P3-B: a replaced dispatch


def test_pause_on_replaced_request_publishes_but_is_hidden(tmp_path, capsys):
    store = _bus(tmp_path)
    old = _task(store, "tk-old", to="beta", tagged=True)
    _task(store, "tk-new", to="beta", tagged=True, supersedes="tk-old")
    pause = _pause(store, old, "waiting on replaced work")
    assert any(message.id == pause.id for message in store.valid_messages())
    assert not _pause_entries(_all_json_views(capsys, store))
    assert "paused since" not in _all_text_views(capsys, store)


def test_stored_pause_after_done_is_hidden(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-late", tagged=True)
    _reply(store, task, "done", verdict="done")
    late = _reply(store, task, "accepted")
    path = store.messages_dir / f"{late.id}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["meta"].update(pause_state="paused", pause_reason="late pause")
    path.write_text(json.dumps(raw), encoding="utf-8")
    assert any(message.id == late.id for message in store.valid_messages())
    assert not _pause_entries(_all_json_views(capsys, store))
    assert "paused since" not in _all_text_views(capsys, store)


def test_hostile_stored_pause_time_is_safe_in_text_views(tmp_path, capsys):
    store = _bus(tmp_path)
    task = _task(store, "tk-time")
    paused = _pause(store, task, "waiting")
    path = store.messages_dir / f"{paused.id}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["ts"] = "2020-01-01T00:00:00Z\x1b[2J\nINJECTED\u202e"
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    assert any(message.id == paused.id for message in store.valid_messages())
    text = _all_text_views(capsys, store)
    assert "paused since" in text
    assert "\x1b" not in text and "\u202e" not in text
    assert "\nINJECTED" not in text


def test_pause_on_a_replaced_request_shows_no_pause(tmp_path, capsys):
    store = _bus(tmp_path)
    old = _task(store, "tk-old", to="beta", tagged=True)
    paused = _pause(store, old, "waiting on old scope")
    assert _row(capsys, tmp_path, "beta", "tk-old").get("pause") == _shown(paused)  # shown while it stands
    _task(store, "tk-new", to="beta", tagged=True, supersedes="tk-old")
    for agent in ("lead", "beta"):
        assert "pause" not in _row(capsys, tmp_path, agent, "tk-old")
        assert "paused since" not in _thread_line(capsys, tmp_path, agent, "tk-old")
    assert "pause" not in _obligation(store, "tk-old", "beta")
    assert _pause_entries(_all_json_views(capsys, store)) == []


# ---------------------------------------------------------------- unpaused output, byte for byte (test g)

_ID = re.compile(r"\d{8}-\d{6}-\d{6}-[A-Za-z0-9]{4}")
_TS = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?")
_SESSION = re.compile(r"\d{8}T\d{6}-[A-Za-z0-9]{4,5}Z?")
_HEX64 = re.compile(r"\b[0-9a-f]{64}\b")
_AGE = re.compile(r"age=\S+ ago")
_VOLATILE_KEYS = {"age_seconds", "last_seen_seconds", "agenttalk_version", "generated_at"}


def _unpaused_store(root: Path) -> Store:
    store = _bus(root, seats=("lead", "alpha", "beta", "rev"))
    t_open = _task(store, "tk-open")
    _reply(store, t_open, "accepted")
    t_done = _task(store, "tk-done")
    _reply(store, t_done, "accepted")
    _reply(store, t_done, "done")
    t_decl = _task(store, "tk-decl", to="beta")
    _reply(store, t_decl, "declined")
    _rescind(store, _task(store, "tk-resc", to="beta"))
    t_tag = _task(store, "tk-tag", tagged=True)
    _reply(store, t_tag, "accepted")
    t_old = _task(store, "tk-extra", to="beta")
    _reply(store, t_old, "accepted", note_ref="an unrelated extra field")  # an older reply with other metadata
    _task(store, "tk-silent", to="beta")
    return store


def _normalize(text: str, root: Path) -> str:
    ids: dict[str, str] = {}
    for variant in (json.dumps(str(root))[1:-1], str(root), root.as_posix()):
        text = text.replace(variant, "<ROOT>")
    text = text.replace(root.name, "<LABEL>")
    text = _ID.sub(lambda m: ids.setdefault(m.group(0), f"<ID{len(ids) + 1}>"), text)
    text = _SESSION.sub("<SESSION>", text)
    text = _TS.sub("<TS>", text)
    text = _HEX64.sub("<HEX64>", text)
    return _AGE.sub("age=<AGE> ago", text)


def _scrub(node):
    if isinstance(node, dict):
        return {
            k: ("<VOLATILE>" if k in _VOLATILE_KEYS and node[k] is not None else _scrub(v)) for k, v in node.items()
        }
    if isinstance(node, list):
        return [_scrub(v) for v in node]
    return node


def _capture_unpaused(capsys, root: Path) -> dict[str, str]:
    store = _unpaused_store(root)
    out: dict[str, str] = {}
    for agent in ("lead", "alpha", "beta", "rev"):
        for suffix in ((), ("--json",)):
            rc, text, err = _cli(capsys, root, "threads", "--for", agent, "--all", *suffix)
            assert rc == 0, err
            out[f"threads {agent}{' json' if suffix else ''}"] = text
    for argv in (("status",), ("status", "--json"), ("overview",), ("overview", "--json")):
        rc, text, err = _cli(capsys, root, *argv)
        assert rc == 0, err
        out[" ".join(argv)] = text
    out["board json"] = json.dumps(W.reduce(store.valid_messages(), lead="lead"), indent=1, sort_keys=True)
    out["web state json"] = json.dumps(_web_state(store), indent=1, sort_keys=True, default=str)
    normalized = {}
    for name, text in out.items():
        if name.endswith("json"):
            text = json.dumps(_scrub(_strict_json(text)), indent=1, sort_keys=True, ensure_ascii=False)
        normalized[name] = _normalize(text, root)
    return normalized


def _differences(captured: dict[str, str], golden: dict[str, str]) -> list[str]:
    return sorted(name for name in set(captured) | set(golden) if captured.get(name) != golden.get(name))


def test_unpaused_views_are_byte_identical_to_the_base(tmp_path, capsys):
    """Golden made from base 89457248's code by tests/make_task_pause_golden.py. No pause, no change anywhere."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    captured = _capture_unpaused(capsys, tmp_path)
    assert _differences(captured, golden) == []
    assert '"pause"' not in json.dumps(captured)


def test_planted_empty_pause_key_turns_the_unpaused_check_red(tmp_path, capsys, monkeypatch):
    """Guard for the guard: an empty pause key on an unpaused thread row must be caught."""
    from agenttalk import threads as th

    real = th.Thread.to_dict
    monkeypatch.setattr(th.Thread, "to_dict", lambda self: {**real(self), "pause": {}})
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    captured = _capture_unpaused(capsys, tmp_path)
    assert _differences(captured, golden), "the planted empty pause key went unnoticed"


# ---------------------------------------------------------------- old readers (test h)

_WHEELS = {
    "0.102.0": ("0.102.0", "4fd662344b3d171425a263d8cabd9b23c9cf425c0153ef5278e722a736a8e0ba"),
    "0.103.0": ("0.103.0", "88c10ab76fbf5a434d0ec8be95c87c6aad46ca0f10eccad1c40e553909e15ea7"),
    "0.104.0": ("0.104.0", "231d59ae8f0c5b11f7c9ab329cd8b1152e72447ebef0f5bd15ecbb7ce7b03df3"),
    "0.105.0": ("0.105.0", "8ca5f48bd6e03a1fd56d8f4980cc8025ccc43358fab6ab8efdb3b90002aa4298"),
    "0.106.0": ("0.106.0", "cebe22357974c9214808bc90461d8d53b063fd492617843e23a75f65794a0782"),
    "master-651a6486": ("651a6486", "a5cfea160af233efa483855737f00279059adf09a03ed60a2bf4cf3ebd146f47"),
}
WHEELS_ENV = "ATK_PAUSE_COMPAT_WHEELS"  # a folder holding <version>/agenttalk-*.whl; never downloaded


def _wheel(version: str) -> Path:
    folder, digest = _WHEELS[version]
    base = os.environ.get(WHEELS_ENV)
    if not base:
        pytest.skip(f"reader {version}: no wheel folder ({WHEELS_ENV} unset); this reader was NOT checked")
    found = sorted((Path(base) / folder).glob("agenttalk-*-py3-none-any.whl"))
    if len(found) != 1:
        pytest.skip(f"reader {version}: wheel not present under {WHEELS_ENV}; this reader was NOT checked")
    actual = hashlib.sha256(found[0].read_bytes()).hexdigest()
    assert actual == digest, f"reader {version}: wheel hash does not match the probe's table"
    return found[0]


def _old_reader(tmp_path: Path, wheel: Path):
    site = tmp_path / "reader-site"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(site)  # a pure-Python wheel with no dependencies: unpacking is installing
    home = tmp_path / "reader-home"
    (home / "tmp").mkdir(parents=True)
    env = {
        "PATH": os.path.dirname(sys.executable),
        "HOME": str(home),
        "USERPROFILE": str(home),
        "APPDATA": str(home),
        "LOCALAPPDATA": str(home),
        "TEMP": str(home / "tmp"),
        "TMP": str(home / "tmp"),
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "PAUSE_TEST_CANARY": "synthetic-secret-1027p",
        "AGENTTALK_HMAC_KEY_FILE": str(home / "no-such.key"),
    }
    for name in ("SYSTEMROOT", "SystemRoot", "SYSTEMDRIVE"):
        if name in os.environ:
            env[name] = os.environ[name]
    boot = (
        "import sys; sys.path.insert(0, sys.argv.pop(1)); from agenttalk.cli import main; sys.exit(main(sys.argv[1:]))"
    )

    where = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); "  # noqa: S603
            "import agenttalk; print(agenttalk.__file__)",
            str(site),
        ],
        cwd=str(home),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert Path(where.stdout.strip()).resolve().is_relative_to(site.resolve()), "the old reader must be the wheel"

    def run(root: Path, *argv: str) -> tuple[int, str]:
        p = subprocess.run(
            [sys.executable, "-I", "-c", boot, str(site), "--root", str(root), *argv],  # noqa: S603
            cwd=str(home),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        assert "synthetic-secret-1027p" not in p.stdout + p.stderr
        return p.returncode, p.stdout

    return run


@pytest.mark.parametrize("version", sorted(_WHEELS))
def test_pause_reader_compat(tmp_path, version):
    wheel = _wheel(version)
    root = tmp_path / "store"
    root.mkdir()
    store = _bus(root)
    task = _task(store, "tk-compat")
    paused = _pause(store, task, "waiting for the lead's answer")
    files = {p.name: p.read_bytes() for p in store.messages_dir.glob("*.json")}
    run = _old_reader(tmp_path, wheel)

    rc, out = run(root, "status", "--json")
    assert rc == 0 and json.loads(out)["invalid_messages"] == []
    for agent in ("lead", "alpha"):
        rc, out = run(root, "threads", "--for", agent, "--json")
        rows = [r for r in json.loads(out)["threads"] if r["request_id"] == "tk-compat"]
        assert rc == 0 and rows and rows[0]["state"] not in ("closed", "closed-superseded"), (agent, rows)
    rc, out = run(root, "recv", "--for", "lead", "--json")
    delivered = [json.loads(line) for line in out.splitlines() if line.strip()]  # one message per line
    delivered = [d for d in delivered if d.get("id") == paused.id]
    assert rc == 0 and delivered and delivered[0]["meta"] == paused.meta
    rc, out = run(root, "prune", "--invalid", "--dry-run", "--json")
    assert rc == 0 and not json.loads(out).get("selected")
    assert {p.name: p.read_bytes() for p in store.messages_dir.glob("*.json")} == files
    assert not (store.dir / "quarantine").exists() or not any((store.dir / "quarantine").iterdir())
