import pytest

from agenttalk import cli
from agenttalk.store import LockContention, Store
from agenttalk.wrapper.obligations import DetectionCommitGate, LedgerContended, LedgerUnreadable


@pytest.mark.parametrize("busy", [False, True])
def test_reset_explains_unreadable_record_and_keeps_waiting_message(tmp_path, monkeypatch, capsys, busy):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_role("lead", "lead")
    msg = store.send(sender="lead", recipient="worker", kind="question", body="waiting", meta={"request_id": "r"})
    before = store.cursor("worker")
    path = store.state_dir / "owed-action" / "ledger.json"

    def fail(*args, **kwargs):
        error = LedgerUnreadable("unreadable", files=(path,))
        if busy:
            raise error from PermissionError("in use")
        raise error

    monkeypatch.setattr(DetectionCommitGate, "reset_compliance_breaker", fail)
    assert (
        cli.main(
            ["--root", str(tmp_path), "commit-gate", "--for", "worker", "reset", "--from", "lead", "--reason", "repair"]
        )
        == 2
    )
    err = capsys.readouterr().err
    assert "ledger.json" in err and "nothing was changed" in err.lower()
    assert ("run the same command again" if busy else "does not help until a good copy is back") in err.lower()
    assert store.cursor("worker") == before
    assert [m.id for m in store.messages_for("worker")].count(msg.id) == 1


def test_reset_damaged_file_without_checkpoint_does_not_replace_it(tmp_path, capsys):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_role("lead", "lead")
    msg = store.send(sender="lead", recipient="worker", kind="question", body="waiting", meta={"request_id": "r"})
    path = store.state_dir / "owed-action" / "ledger.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{broken", encoding="utf-8")
    assert not (path.parent / "ledger.checkpoint.json").exists()
    assert (
        cli.main(
            ["--root", str(tmp_path), "commit-gate", "--for", "worker", "reset", "--from", "lead", "--reason", "repair"]
        )
        == 2
    )
    assert "ledger.json" in capsys.readouterr().err
    assert path.read_text(encoding="utf-8") == "{broken"
    assert [m.id for m in store.messages_for("worker")].count(msg.id) == 1


def test_reset_lock_contention_says_retry(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_role("lead", "lead")

    def fail(*args, **kwargs):
        raise LedgerContended("record lock is busy")

    monkeypatch.setattr(DetectionCommitGate, "reset_compliance_breaker", fail)
    assert (
        cli.main(
            ["--root", str(tmp_path), "commit-gate", "--for", "worker", "reset", "--from", "lead", "--reason", "repair"]
        )
        == 2
    )
    err = capsys.readouterr().err.lower()
    assert "nothing was changed" in err and "run the same command again" in err
    assert "damaged" not in err


def test_reset_actual_lock_contention_says_retry(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_role("lead", "lead")
    monkeypatch.setattr(cli, "_get_store", lambda args: store)

    def busy(*args, **kwargs):
        raise LockContention("busy")

    monkeypatch.setattr(store, "_exclusive_lock", busy)
    assert (
        cli.main(
            ["--root", str(tmp_path), "commit-gate", "--for", "worker", "reset", "--from", "lead", "--reason", "repair"]
        )
        == 2
    )
    err = capsys.readouterr().err.lower()
    assert "nothing was changed" in err and "run the same command again" in err
