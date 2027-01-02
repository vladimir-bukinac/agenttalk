"""#1283: once a question is answered for the operator, a checked agent's own answer must not reach the asker too.

Real store and the real `reply` and `relay operator-answer` commands, in process. The agent's answer is sent with the
command form a checked turn hands the agent (`reply --from --to-id --operation-nonce --file`).
"""

import subprocess
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

import pytest

from agenttalk import cli
from agenttalk.store import Store


@pytest.fixture
def team(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    root = tmp_path / "team"
    store = Store(root)
    store.init(["worker", "liaison"])
    store.set_operator_facing("liaison")
    question = store.send(
        sender="worker",
        recipient="liaison",
        kind="question",
        body="Choose?",
        meta={"request_id": "rq-1283", "needs_operator": "true"},
    )
    return root, store, question


def _run(root, *argv):
    out = StringIO()
    with patch.object(subprocess, "Popen", side_effect=AssertionError("process start forbidden")):
        with redirect_stdout(out), redirect_stderr(out):
            code = cli.main(["--root", str(root), *argv])
    return code, out.getvalue()


def _checked_answer(root, tmp_path, question_id):
    draft = tmp_path / "draft.md"
    draft.write_text("from agent", encoding="utf-8")
    return _run(
        root, "reply", "--from", "liaison", "--to-id", question_id, "--operation-nonce", "1" * 32, "--file", str(draft)
    )


def _answers(store):
    return [m.body for m in store.valid_messages() if m.sender == "liaison" and m.recipient == "worker"]


def test_checked_reply_sends_nothing_after_the_page_answered(team, tmp_path):
    """The operator answers on the page during the agent's turn; then the turn's answer command runs."""
    root, store, question = team
    answered = store.send_operator_answer_atomic(
        actor="liaison", request_id="rq-1283", question_id=question.id, body="from operator"
    )
    assert answered.ok, "The operator answer could not be set up."

    code, text = _checked_answer(root, tmp_path, question.id)

    assert _answers(store) == ["from operator"], (
        f"The person who asked got a second, different answer after the operator answered: {_answers(store)!r} "
        f"(reply exit {code}): {text}"
    )


def test_checked_reply_sends_nothing_after_the_agent_relayed_the_operator_answer(team, tmp_path):
    """The agent passes on the operator's answer with `relay operator-answer`, then also runs its fixed answer
    command, as the turn tells it to (the issue's comment of 24 December)."""
    root, store, question = team
    code, text = _run(
        root,
        "relay",
        "operator-answer",
        "--from",
        "liaison",
        "--to-request",
        "rq-1283",
        "--to-id",
        question.id,
        "-m",
        "from operator",
    )
    assert code == 0, f"The relay could not be set up: {text}"

    code, text = _checked_answer(root, tmp_path, question.id)

    assert _answers(store) == ["from operator"], (
        f"The person who asked got the relayed answer and then the agent's own: {_answers(store)!r} "
        f"(reply exit {code}): {text}"
    )
