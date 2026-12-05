"""A replacement task must retire the earlier task for its recipient."""

import pytest

from agenttalk import cli, threads
from agenttalk.store import Store


@pytest.fixture
def bus(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_role("lead", "lead")
    return store


def _send_task(bus, rid, **extra):
    return bus.send(
        sender="lead",
        recipient="worker",
        kind="task",
        body="work",
        meta={"request_id": rid, "work_item": "sample", "stage": "build", **extra},
    )


def _run(bus, *args):
    try:
        return cli.main(["--root", str(bus.root), *args])
    except SystemExit as exc:
        return exc.code


@pytest.fixture
def replaced(bus):
    old = _send_task(bus, "tk-old")
    new = _send_task(bus, "tk-new", supersedes="tk-old")
    return bus, old, new


def test_replaced_task_is_not_owed(replaced):
    bus, _, _ = replaced
    rows = threads.derive_threads(bus.valid_messages(), agent="worker", cursor="", closed_rids=set())
    old = next(row for row in rows if row.request_id == "tk-old")
    assert old.state != "owed-inbound"


def test_replaced_task_is_not_current(replaced, capsys):
    bus, _, _ = replaced
    result = _run(bus, "check", "--for", "worker", "--to-request", "tk-old")
    output = capsys.readouterr()
    assert result == 3, output.out + output.err


def test_reply_to_replaced_task_is_refused(replaced, capsys):
    bus, old, _ = replaced
    result = _run(
        bus,
        "reply",
        "--from",
        "worker",
        "--to-id",
        old.id,
        "--kind",
        "task-response",
        "--meta",
        "status=done",
        "-m",
        "done",
    )
    output = capsys.readouterr()
    replies = [m for m in bus.messages_for("lead") if m.kind == "task-response"]
    if result == 0:
        assert len(replies) == 1
        assert replies[0].meta["in_reply_to"] == old.id
        assert replies[0].meta["status"] == "done"
    assert result == 3, output.out + output.err
    assert not replies


def test_replacement_task_remains_current(replaced, capsys):
    bus, _, _ = replaced
    result = _run(bus, "check", "--for", "worker", "--to-request", "tk-new")
    output = capsys.readouterr()
    assert result == 0, output.out + output.err
    assert "current" in output.out


def test_rescinded_task_check_is_refused(bus, capsys):
    _send_task(bus, "tk-old")
    rescind = _run(bus, "rescind", "--from", "lead", "--to-request", "tk-old", "-m", "cancelled")
    assert rescind == 0
    capsys.readouterr()
    checked = _run(bus, "check", "--for", "worker", "--to-request", "tk-old")
    assert checked == 3


def test_rescinded_task_response_is_refused(bus, capsys):
    old = _send_task(bus, "tk-old")
    rescind = _run(bus, "rescind", "--from", "lead", "--to-request", "tk-old", "-m", "cancelled")
    assert rescind == 0
    capsys.readouterr()
    result = _run(
        bus,
        "reply",
        "--from",
        "worker",
        "--to-id",
        old.id,
        "--kind",
        "task-response",
        "--meta",
        "status=done",
        "-m",
        "done",
    )
    output = capsys.readouterr()
    replies = [m for m in bus.messages_for("lead") if m.kind == "task-response"]
    if result == 0:
        assert len(replies) == 1
        assert replies[0].meta["in_reply_to"] == old.id
        assert replies[0].meta["status"] == "done"
    assert result == 3, output.out + output.err
    assert not replies


def test_plain_message_to_rescinded_task_is_allowed(bus, capsys):
    old = _send_task(bus, "tk-old")
    rescind = _run(bus, "rescind", "--from", "lead", "--to-request", "tk-old", "-m", "cancelled")
    assert rescind == 0
    capsys.readouterr()
    result = _run(
        bus,
        "reply",
        "--from",
        "worker",
        "--to-id",
        old.id,
        "--kind",
        "message",
        "-m",
        "noted",
    )
    output = capsys.readouterr()
    assert result == 0, output.out + output.err
    messages = [m for m in bus.messages_for("lead") if m.kind == "message"]
    assert len(messages) == 1
    assert messages[0].meta["in_reply_to"] == old.id
