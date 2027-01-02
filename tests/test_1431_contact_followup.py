from argparse import Namespace

import pytest

from agenttalk import cli, doctor, supervisor
from agenttalk.store import Store


@pytest.fixture
def team(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "worker"])
    store.set_role("lead", "lead")
    cfg = store.load_config()
    cfg["operator_facing"] = "missing"
    store._write_config(cfg)
    return store


def run(team, *args):
    return cli.main(["--root", str(team.root), *args])


def test_failed_request_does_not_offer_unauthorized_lead(team, monkeypatch):
    monkeypatch.setattr(team, "valid_messages", lambda: [])
    monkeypatch.setattr(team, "list_dead_letters", lambda: [{"agent": "worker", "message_id": "m"}])
    monkeypatch.setattr(team, "read_dead_letter_payload", lambda *_: b"x")
    monkeypatch.setattr(team, "_read_requeue_state", lambda *_: None)
    monkeypatch.setattr(
        cli,
        "_requeue_payload",
        lambda *_: ({"from": "lead", "kind": "question", "id": "m", "meta": {"request_id": "r"}}, None),
    )
    monkeypatch.setattr(cli, "_recorded_dead_letter_resolution", lambda *_, **__: None)
    monkeypatch.setattr(cli, "_cmd_here", lambda _args, template, **values: template.format(**values))
    args = Namespace(to_request="r", to_id=None)
    team.set_operator_facing(None)
    assert "--from lead" in cli._failed_request_hint(team, args, "lead")
    cfg = team.load_config()
    cfg["operator_facing"] = "missing"
    team._write_config(cfg)
    assert "--from lead" not in cli._failed_request_hint(team, args, "lead")


def test_dead_letter_tip_does_not_name_unauthorized_lead(team, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_get_store", lambda _: team)
    monkeypatch.setattr(team, "list_dead_letters", lambda *_: [{"agent": "worker", "message_id": "m"}])
    monkeypatch.setattr(cli, "_dead_letter_resolution_state", lambda _: {})
    assert run(team, "dead-letter", "list") == 0
    assert "--from lead" not in capsys.readouterr().out


def test_request_restart_explains_bad_contact(team, capsys):
    assert run(team, "request-restart", "--for", "worker", "--from", "lead") == 2
    assert "roster set-operator-facing" in capsys.readouterr().err


@pytest.mark.parametrize(
    "args",
    [
        ["attention", "dismiss", "--item", "bad", "--reason", "x", "--from", "lead"],
        ["dead-letter", "resolve", "--agent", "worker", "--id", "bad", "--reason", "x", "--from", "lead"],
        ["reply-refusal", "resolve", "--agent", "worker", "--id", "bad", "--reason", "x", "--from", "lead"],
    ],
)
def test_disposition_refusal_explains_bad_contact(team, capsys, args):
    assert run(team, *args) == 2
    assert "roster set-operator-facing" in capsys.readouterr().err


@pytest.mark.parametrize("lead", [True, False])
def test_doctor_explains_escalation_and_clear(team, lead):
    if not lead:
        team.set_role("lead", "developer")
    result = doctor._check_operator_facing(team)
    assert "nobody can stand" in result.details
    assert "escalate" in result.details
    assert ("only lead" if lead else "without `--to` refuses") in result.details
    assert "set-operator-facing --clear" in result.fix


def test_reset_admission_does_not_offer_unauthorized_lead(team, monkeypatch):
    monkeypatch.setattr(team, "read_supervisor_instance_strict", lambda: ("absent", None, None))
    monkeypatch.setattr(team, "supervisor_kill_switch", lambda: True)
    examined = []

    def validate(*args, **kwargs):
        examined.append(True)
        raise supervisor.SupervisorPersistenceError("invalid test state")

    monkeypatch.setattr(supervisor, "_validate_supervisor_state", validate)
    result = supervisor.evaluate_process_tree_reset_admissions(team, {}, actor="lead")
    assert result == {"evaluated": True, "admissions": {}}
    assert not examined
    team.set_operator_facing(None)
    supervisor.evaluate_process_tree_reset_admissions(team, {}, actor="lead")
    assert examined
