"""A damaged contact designation must not grant stand-down authority."""

from __future__ import annotations

import pytest
from argparse import Namespace

from agenttalk import cli, doctor, ephemeral, intents, supervisor
from agenttalk.store import Store
from test_1194_option_c import _failed, _gate, _ledger, _question, _raw_store


@pytest.fixture
def team(tmp_path):
    store = Store(tmp_path)
    store.init(["lead", "bob", "worker"])
    store.set_role("lead", "lead")
    return store


def release(store, sender):
    return cli.main(
        [
            "--root",
            str(store.root),
            "release",
            "--from",
            sender,
            "--to",
            "worker",
            "--relay-human",
            "-m",
            "stand down",
            "--quiet",
        ]
    )


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_unusable_contact_refuses_release(team, bad, capsys):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    assert release(team, "lead") == 2
    assert team.messages_for("worker") == []
    assert "roster set-operator-facing" in capsys.readouterr().err


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_doctor_names_unusable_contact(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    check = doctor._check_operator_facing(team)
    assert check.status == "error"
    assert "stand" in check.details.lower()
    assert "roster set-operator-facing" in check.fix


def test_doctor_command_prints_the_stand_down_remedy(team, monkeypatch, capsys):
    cfg = team.load_config()
    cfg["operator_facing"] = []
    team._write_config(cfg)
    report = doctor.Report("test", "test", str(team.root), checks=[doctor._check_operator_facing(team)])
    monkeypatch.setattr(doctor, "run", lambda root: report)
    assert cli.main(["--root", str(team.root), "doctor"]) == 2
    output = capsys.readouterr().out
    assert "nobody can stand agents down" in output
    assert "agenttalk roster set-operator-facing <name>" in output


def test_absent_contact_allows_sole_lead(team):
    cfg = team.load_config()
    cfg.pop("operator_facing", None)
    team._write_config(cfg)
    assert release(team, "lead") == 0
    assert len(team.messages_for("worker")) == 1


def test_valid_contact_alone_may_release(team):
    team.set_operator_facing("bob")
    assert release(team, "lead") == 2
    assert team.messages_for("worker") == []
    assert release(team, "bob") == 0
    assert len(team.messages_for("worker")) == 1


@pytest.mark.parametrize("contact", [None, "bob"])
def test_ordinary_refusal_does_not_call_contact_invalid(team, contact, capsys):
    if contact is not None:
        team.set_operator_facing(contact)
    assert release(team, "worker") == 2
    assert "Repair an invalid contact" not in capsys.readouterr().err


def test_invalid_contact_also_refuses_emergency_release(team):
    cfg = team.load_config()
    cfg["operator_facing"] = []
    team._write_config(cfg)
    assert (
        cli.main(
            [
                "--root",
                str(team.root),
                "release",
                "--from",
                "lead",
                "--to",
                "worker",
                "--emergency",
                "-m",
                "stand down",
                "--quiet",
            ]
        )
        == 2
    )
    assert team.messages_for("worker") == []


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_invalid_contact_does_not_authorize_ephemeral_launch(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    assert not ephemeral.strict_authority(cfg, "lead")[0]


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_invalid_contact_does_not_grant_browser_actor(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    assert intents.resolve_web_actor(team) is None


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_invalid_contact_explains_browser_denial(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    code, message = intents.web_actor_denial(team)
    assert code == "invalid_operator_facing"
    assert "roster set-operator-facing" in message


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_invalid_contact_refuses_attention_disposition(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    assert cli._resolve_disposition_actor(team, Namespace(sender="lead")) is None


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_invalid_contact_refuses_interactive_hook(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    with pytest.raises(ValueError, match="set-operator-facing"):
        supervisor.resolve_interactive_activity_hook_target(team, "lead")


@pytest.mark.parametrize("bad", [["bob"], 12, "", "nobody", "Bob", None])
def test_invalid_contact_refuses_restart_request(team, bad):
    cfg = team.load_config()
    cfg["operator_facing"] = bad
    team._write_config(cfg)
    assert not supervisor.resolve_restart_request_authority(team, "lead")["authorized_by"]


def test_other_authority_controls(team):
    cfg = team.load_config()
    cfg.pop("operator_facing", None)
    team._write_config(cfg)
    assert ephemeral.strict_authority(cfg, "lead")[0]
    assert intents.resolve_web_actor(team) == "lead"
    assert cli._resolve_disposition_actor(team, Namespace(sender="lead")) == "lead"
    assert supervisor.resolve_interactive_activity_hook_target(team, "lead") == "lead"
    assert supervisor.resolve_restart_request_authority(team, "lead")["authorized_by"] == "lead"
    team.set_operator_facing("bob")
    assert not ephemeral.strict_authority(team.load_config(), "lead")[0]
    assert intents.resolve_web_actor(team) == "bob"
    assert cli._resolve_disposition_actor(team, Namespace(sender="lead")) is None
    assert not supervisor.resolve_restart_request_authority(team, "lead")["authorized_by"]


def test_invalid_contact_does_not_waive_delivery_failure(tmp_path):
    store = _raw_store(tmp_path)
    store.set_operator_facing(None)
    store.set_role("beta", "lead")
    cfg = store.load_config()
    cfg["operator_facing"] = []
    store._write_config(cfg)
    _question(store, needs_operator="true")
    gate = _gate(store)
    result, _ = _failed(store, gate, "q-1")
    assert result.reason == "no answer"
    assert _ledger(gate)["breakers"]["beta"]["owed_action_cap_exhaustions_consecutive"] == 1
