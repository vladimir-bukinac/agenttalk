"""A broadcast answer should reach the broadcaster despite a side note."""

import json

import pytest

from agenttalk import cli
from agenttalk.store import Store


@pytest.mark.parametrize("member,side_sender", [("alice", "bob"), ("bob", "alice")])
def test_broadcast_answer_reaches_broadcaster_and_is_counted(tmp_path, capsys, member, side_sender):
    store = Store(tmp_path)
    store.init(["lead", "alice", "bob"])
    store.set_role("lead", "lead")

    def run(*args):
        assert cli.main(["--root", str(tmp_path), *args]) == 0

    run(
        "broadcast",
        "--from",
        "lead",
        "--all",
        "--kind",
        "question",
        "--meta",
        "request_id=b-1031",
        "-m",
        "Question?",
        "--quiet",
    )
    run(
        "send",
        "--from",
        side_sender,
        "--to",
        member,
        "--kind",
        "message",
        "--meta",
        "request_id=b-1031",
        "-m",
        "Side note",
        "--quiet",
    )
    run("reply", "--from", member, "--to-request", "b-1031", "-m", "Answer", "--quiet")
    answer = store.valid_messages()[-1]
    capsys.readouterr()
    run("threads", "--for", "lead", "--all", "--json")
    rows = json.loads(capsys.readouterr().out)["threads"]
    broadcast = next(row for row in rows if row["request_id"] == "b-1031")

    assert (answer.recipient, member in broadcast["responded"]) == ("lead", True)
