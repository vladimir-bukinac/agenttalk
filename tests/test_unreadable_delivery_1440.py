"""Regression cases for temporarily unreadable inbox files."""

from pathlib import Path
from types import SimpleNamespace
import threading
import time

import pytest

from agenttalk import store as store_module
from agenttalk import cli
from agenttalk.wrapper import recv_api


@pytest.fixture
def inbox(store, monkeypatch):
    messages = [store.send(sender="alpha", recipient="beta", body=str(i)) for i in range(3)]
    paths = [store.messages_dir / f"{message.id}.json" for message in messages]
    if hasattr(store_module, "_READ_UNTIL"):
        store_module._READ_UNTIL.clear()
    original = Path.read_text
    refused = {}
    clock = [100.0]

    def read(path, *args, **kwargs):
        until = refused.get(path)
        if until is not None and clock[0] < until:
            raise PermissionError("message is temporarily locked")
        return original(path, *args, **kwargs)

    def sleep(seconds):
        clock[0] += seconds

    proxy = SimpleNamespace(**{name: getattr(time, name) for name in dir(time) if not name.startswith("_")})
    proxy.monotonic = lambda: clock[0]
    proxy.sleep = sleep
    monkeypatch.setattr(store_module, "time", proxy)
    monkeypatch.setattr(Path, "read_text", read)
    return store, messages, paths, refused, clock


def test_clean_look_does_not_wait(inbox):
    store, messages, _, _, clock = inbox
    assert [m.id for m in store.messages_for("beta")] == [m.id for m in messages]
    assert clock[0] == 100.0


@pytest.mark.parametrize("blocked", [(2, 0), (3, 4)])
def test_locked_messages_reappear_in_order(inbox, blocked):
    store, messages, paths, refused, clock = inbox
    for path, delay in zip(paths, blocked, strict=False):
        if delay:
            refused[path] = 100.0 + delay
    assert [m.id for m in store.messages_for("beta")] == [m.id for m in messages]
    assert max(blocked) <= clock[0] - 100.0 < max(blocked) + 0.11


def test_locked_file_warns_once_and_next_look_does_not_wait(inbox, caplog):
    store, messages, paths, refused, clock = inbox
    refused[paths[0]] = 1000.0
    with caplog.at_level("WARNING"):
        assert [m.id for m in store.messages_for("beta")] == [m.id for m in messages[1:]]
        first = clock[0]
        assert [m.id for m in store.messages_for("beta")] == [m.id for m in messages[1:]]
    assert 5 <= first - 100.0 < 5.11
    assert clock[0] == first
    assert sum(paths[0].name in row.message for row in caplog.records) == 1


def test_old_unreadable_and_new_file_wait_for_new_only(inbox):
    store, messages, paths, refused, clock = inbox
    refused[paths[0]] = 1000.0
    store.messages_for("beta")
    start = clock[0]
    refused[paths[1]] = start + 1
    assert [m.id for m in store.messages_for("beta")] == [m.id for m in messages[1:]]
    assert 1 <= clock[0] - start < 1.11


def test_reopened_file_gets_new_deadline_and_notice(inbox, caplog):
    store, _, paths, refused, clock = inbox
    refused[paths[0]] = 1000.0
    with caplog.at_level("WARNING"):
        store.messages_for("beta")
        refused.pop(paths[0])
        store.messages_for("beta")
        refused[paths[0]] = 1000.0
        start = clock[0]
        store.messages_for("beta")
    assert 5 <= clock[0] - start < 5.11
    assert sum(paths[0].name in row.message for row in caplog.records) == 2


def test_expired_file_replaced_by_damaged_file_clears_old_deadline(inbox, caplog):
    store, _, paths, refused, clock = inbox
    refused[paths[0]] = 1000.0
    store.messages_for("beta")
    refused.pop(paths[0])
    paths[0].write_text("{", encoding="utf-8")
    store.messages_for("beta")
    refused[paths[0]] = 1000.0
    start = clock[0]
    caplog.clear()
    with caplog.at_level("WARNING"):
        store.messages_for("beta")
    assert 5 <= clock[0] - start < 5.11
    assert sum(paths[0].name in row.message for row in caplog.records) == 1


def test_missing_and_damaged_files_do_not_wait(inbox, monkeypatch):
    store, messages, paths, _, clock = inbox
    paths[0].write_text("{", encoding="utf-8")
    original = Path.read_text

    def missing(path, *args, **kwargs):
        if path == paths[1]:
            raise FileNotFoundError(str(path))
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", missing)
    assert [m.id for m in store.messages_for("beta")] == [messages[2].id]
    assert clock[0] == 100.0


def test_store_lock_does_not_wait(inbox):
    store, messages, paths, refused, clock = inbox
    refused[paths[0]] = 1000.0
    with store._message_publication_lock():
        assert [m.id for m in store.messages_for("beta")] == [m.id for m in messages[1:]]
    assert clock[0] == 100.0


@pytest.mark.parametrize("command", ["wait", "drain"])
def test_cli_recovers_older_message_before_newer(inbox, command, capsys):
    store, messages, paths, refused, _ = inbox
    refused[paths[0]] = 102.0
    args = ["--root", str(store.root), command, "--for", "beta"]
    if command == "wait":
        args += ["--timeout", "1", "--grace", "0"]
    assert cli.main(args) == 0
    output = capsys.readouterr().out
    assert messages[0].id in output
    if command == "drain":
        assert output.index(messages[0].id) < output.index(messages[1].id)


@pytest.mark.parametrize("reader", ["records", "next_record"])
def test_wrapper_reads_recovered_message_first(inbox, reader):
    store, messages, paths, refused, _ = inbox
    refused[paths[0]] = 102.0
    value = getattr(recv_api, reader)(store, "beta")
    records = value if isinstance(value, list) else [value]
    assert records[0]["id"] == messages[0].id


def test_two_threads_share_deadline(inbox):
    store, _, paths, _, clock = inbox
    if not hasattr(store_module, "_still_tried"):
        pytest.fail("shared retry deadline is missing")
    failure = [(paths[0], paths[0].stem, store_module._MessageReadError("locked"))]
    assert store_module._still_tried(failure) == [paths[0]]
    clock[0] += 2
    result = []
    thread = threading.Thread(target=lambda: result.extend(store_module._still_tried(failure)))
    thread.start()
    thread.join(timeout=2)
    assert not thread.is_alive()
    assert result == [paths[0]]
    clock[0] += 3.1
    assert store_module._still_tried(failure) == []


def test_same_file_name_in_two_stores_has_separate_deadlines(inbox):
    _, _, paths, _, clock = inbox
    if not hasattr(store_module, "_still_tried"):
        pytest.fail("shared retry deadline is missing")
    first = paths[0]
    other = first.parent.parent.parent / "other-store" / first.name
    reason = store_module._MessageReadError("locked")
    assert store_module._still_tried([(first, first.stem, reason)]) == [first]
    clock[0] += 1
    assert store_module._still_tried([(other, other.stem, reason)]) == [other]
    clock[0] += 4.1
    assert store_module._still_tried([(first, first.stem, reason), (other, other.stem, reason)]) == [other]
