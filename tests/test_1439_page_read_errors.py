"""Message read failures are shown without revealing contents or secrets."""

from pathlib import Path
import shutil
import subprocess

import pytest

from agenttalk import web


def test_real_console_thread_script():
    node = shutil.which("node")
    if not node:
        pytest.skip("Node is not installed")
    test_file = Path(__file__).with_name("console_1439_thread.test.mjs")
    result = subprocess.run([node, "--test", str(test_file)], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr


def request(store, path, captured=None):
    handler_type = web._make_handler([web.RootDescriptor(store, "test")])
    handler = handler_type.__new__(handler_type)
    answer = captured if captured is not None else {}
    handler._request_path = lambda: path
    handler._request_params = lambda: {}
    handler._check_peer_or_403 = lambda: True
    handler._send_json = lambda status, payload, **kwargs: answer.update(status=status, payload=payload)
    handler._send_html = lambda status, body, **kwargs: answer.update(status=status, payload=body)
    handler._error_html = lambda status, message: answer.update(status=status, payload=message)
    handler.do_GET()
    return answer


@pytest.mark.parametrize("route", ["/api/messages", "/api/status", "/messages/known", "/api/messages/known",
                                    "/api/thread/known"])
def test_unreadable_folder_names_failure(store, monkeypatch, route):
    original = Path.iterdir

    def denied(path):
        if path == store.messages_dir:
            raise PermissionError("SECRET message text and key")
        return original(path)

    monkeypatch.setattr(Path, "iterdir", denied)
    result = request(store, route)
    assert result["status"] == 500
    assert "threads_unavailable" in str(result["payload"])
    assert "SECRET" not in str(result["payload"])


def test_locked_message_is_not_reported_missing(store, monkeypatch):
    message = store.send(sender="alpha", recipient="beta", body="SECRET")
    original = Path.read_text

    def locked(path, *args, **kwargs):
        if path.name == message.id + ".json":
            raise PermissionError("SECRET key")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", locked)
    for route in (f"/messages/{message.id}", f"/api/messages/{message.id}", "/api/messages", "/api/status"):
        result = request(store, route)
        assert result["status"] == 500
        assert "threads_unavailable" in str(result["payload"])
        assert "SECRET" not in str(result["payload"])
    assert request(store, "/api/messages/missing")["status"] == 404
    unavailable = request(store, "/api/thread/unknown")
    assert unavailable["status"] == 500
    assert unavailable["payload"]["error"] == "threads_unavailable"


def test_missing_message_folder_is_empty(store, monkeypatch):
    monkeypatch.setattr(store, "messages_dir", store.dir / "never-created-messages")
    for route, status in (("/api/messages", 200), ("/api/status", 200),
                          ("/api/thread/missing", 404), ("/api/messages/missing", 404)):
        assert request(store, route)["status"] == status


def test_partial_thread_warns_and_healthy_thread_is_unchanged(store, monkeypatch):
    first = store.send(sender="alpha", recipient="beta", body="visible", meta={"request_id": "thread-1"})
    second = store.send(sender="alpha", recipient="beta", body="hidden", meta={"request_id": "thread-1"})
    healthy = request(store, "/api/thread/thread-1")
    assert healthy["status"] == 200
    assert "incomplete" not in healthy["payload"]
    original = Path.read_text

    def locked(path, *args, **kwargs):
        if path.name == second.id + ".json":
            raise PermissionError("locked")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", locked)
    partial = request(store, "/api/thread/thread-1")
    assert partial["status"] == 200
    assert partial["payload"]["incomplete"] == 1
    assert [m["id"] for m in partial["payload"]["messages"]] == [first.id]


def test_unexpected_failure_remains_generic(store, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("SECRET unexpected")

    monkeypatch.setattr(store, "_scan_messages_with_paths", fail)
    captured = {}
    with pytest.raises(RuntimeError, match="SECRET unexpected"):
        request(store, "/api/messages", captured)
    assert captured == {"status": 500, "payload": "internal server error"}
