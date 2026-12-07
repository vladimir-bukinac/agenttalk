"""A real answer should clear the relay notice created by its question."""

from agenttalk import lead_relay, threads
from agenttalk.store import Store


def answer_question(tmp_path, waiting_on):
    store = Store(tmp_path)
    store.init(["lead", "liaison"])
    store.set_role("lead", "lead")
    store.set_operator_facing("liaison")
    for seat in ("lead", "liaison"):
        store.write_health(seat, {"state": "running", "agenttalk_version": "0.104.0"})
    request = store.send(
        sender="lead",
        recipient="liaison",
        kind="question",
        body="Question?",
        meta={"request_id": "real-request", "waiting_on": waiting_on},
    )
    answer = store.send(
        sender="liaison",
        recipient="lead",
        kind="message",
        body="Answer",
        meta={"request_id": "real-request", "in_reply_to": request.id},
    )
    results = threads.terminal_responses(store.valid_messages(), "lead")
    assert results["real-request"][1].id == answer.id
    return lead_relay.notice_for(store, "liaison", now_epoch=4102444800)


def test_answer_clears_relay_notice_for_a_label(tmp_path):
    notice = answer_question(tmp_path, "batch-label")
    assert notice == "", notice


def test_answer_with_real_request_id_has_no_stray_notice(tmp_path):
    notice = answer_question(tmp_path, "real-request")
    assert notice == "", notice
