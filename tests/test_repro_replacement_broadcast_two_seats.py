"""A replacement broadcast must reach every member of its frozen audience."""

from agenttalk import cli
from agenttalk.store import Store


def run(root, *args):
    try:
        return cli.main(["--root", str(root), *args])
    except SystemExit as exc:
        return int(exc.code or 0)


def exercise(tmp_path, capsys, recipients):
    store = Store(tmp_path)
    store.init(["lead", *recipients])
    store.set_role("lead", "lead")
    for seat in recipients:
        store.write_health(seat, {"state": "running", "agenttalk_version": "0.88.0"})
    assert run(tmp_path, "broadcast", "--from", "lead", "--all", "--kind", "task",
               "--meta", "request_id=old-task", "--meta", "work_item=example", "-m", "old") == 0
    capsys.readouterr()
    result = run(tmp_path, "broadcast", "--from", "lead", "--all", "--kind", "task",
                 "--meta", "request_id=new-task", "--meta", "supersedes=old-task",
                 "--meta", "work_item=example", "-m", "replacement")
    output = capsys.readouterr()
    if result:
        assert len([m for m in store.messages_for(recipients[0])
                    if m.meta.get("request_id") == "new-task"]) == 1
        resumed = run(tmp_path, "broadcast", "--from", "lead", "--resume", "new-task")
        resumed_output = capsys.readouterr()
        assert resumed == 0, (f"replacement exit {result}: {output.err.strip()}; "
                              f"resume exit {resumed}: {resumed_output.err.strip()}")
    assert result == 0, f"replacement broadcast exit {result}: {output.err.strip()}"
    for seat in recipients:
        assert any(m.meta.get("request_id") == "new-task" for m in store.messages_for(seat))


def test_replacement_broadcast_reaches_two_seats(tmp_path, capsys):
    exercise(tmp_path, capsys, ["alpha", "beta"])


def test_one_recipient_replacement_control(tmp_path, capsys):
    exercise(tmp_path, capsys, ["alpha"])
