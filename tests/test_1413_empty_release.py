"""Release closes must not report GO when no gate applies."""

import pytest

from agenttalk import cli, close, gates
from agenttalk.store import Store

SHA = "a" * 40


@pytest.fixture
def team(tmp_path, monkeypatch):
    store = Store(tmp_path)
    store.init(["lead"])
    store.set_role("lead", "lead")
    monkeypatch.setattr(cli, "_resolve_revision", lambda *_: (SHA, "sha"))
    monkeypatch.setattr(cli, "_close_clean_detail", lambda *_: (True, None))
    return store


def run(team, *args):
    return cli.main(["--root", str(team.root), *args])


def seed(team, scope, *, whole=False):
    record = close.empty_close(
        "r1",
        scope=scope,
        revision=SHA,
        revision_kind="sha",
        gate_scope=scope,
        opened_by="lead",
        opened_at="t0",
        epoch_at_open=None,
        required_lenses=[],
        revision_clean=True,
        dirty_artifact=None,
        non_lane_isolation_not_asserted=True,
    )
    if whole:
        record["schema_version"] = close.ALL_GATE_SCOPES
    close.create_close(team, record)


def add_waiver(team, scope, *, required=False):
    gates.set_gate(
        team.root,
        name="tests",
        status="unknown",
        severity="blocker",
        scope=scope,
        actor="lead",
        evidence_source="manual_review",
        required=required,
    )
    gates.waive_gate(team.root, name="tests", operator="lead", reason="accepted", scope=scope, expires="2099-01-01")


@pytest.mark.parametrize("scope", ["release", "release:part"])
def test_release_without_applicable_gate_holds_and_refuses_publication(team, capsys, scope):
    add_waiver(team, "release:other")
    seed(team, scope)
    assert run(team, "close", "check", "--id", "r1") == 3
    text = capsys.readouterr().out
    assert "nothing was checked" in text and "release:other" in text
    assert "gate set" in text and "open" in text
    assert "gate set --scope" in text and scope in text
    assert "not a ready command" not in text
    assert "close open ... --gate-scope" in text and "release:other" in text
    assert run(team, "close", "publish", "--id", "r1", "--from", "lead", "--verdict", "go") == 3
    output = capsys.readouterr()
    assert "nothing was checked" in output.out + output.err
    assert "release:other" in output.out + output.err and "gate set" in output.out + output.err
    assert "open" in output.out + output.err
    assert close.load_close(team, "r1")["status"] != close.PUBLISHED


@pytest.mark.parametrize(
    "scope,parts,first,second",
    [
        ("release", [], "--scope release ...", "--gate-scope <part> after you set up its check"),
        ("milestone", ["ops"], "--scope milestone ...", "--gate-scope ops"),
        ("release:x", [], '--scope <part> ..., where <part> is "release:x"', "after you set up its check"),
        ("release", ["release:manual"], "--scope release ...", "where <part> is a listed part"),
        ("release:x", ["ops"], '--scope <part> ..., where <part> is "release:x"', "--gate-scope ops"),
    ],
)
def test_empty_gate_notice_explains_only_actual_placeholders(scope, parts, first, second):
    text = close._empty_gate_notice({"scope": scope}, {"nothing_checked": True, "available_scopes": parts})
    assert first in text and second in text
    left, right = text.split("or open the close with", 1)
    assert ("where <part>" in left) == ("--scope <part>" in left)
    assert ("where <part>" in right or "after you set up" in right) == ("--gate-scope <part>" in right)
    assert "if shown" not in text and "replace" not in text


def test_empty_gate_notice_uses_safe_parts_and_escapes_other_values():
    text = close._empty_gate_notice(
        {"scope": "release:x;danger"}, {"nothing_checked": True, "available_scopes": ["ops"]}
    )
    assert "gate set --scope <part>" in text and '"release:x\\u003bdanger"' in text
    assert "close open ... --gate-scope ops" in text
    assert "not a ready command" not in text


@pytest.mark.parametrize("scope", ["release", "release:part"])
def test_open_warns_but_still_opens(team, capsys, scope):
    add_waiver(team, "release:other")
    assert (
        run(
            team,
            "close",
            "open",
            "--id",
            "r1",
            "--scope",
            scope,
            "--revision",
            SHA,
            "--from",
            "lead",
            "--non-lane-isolation-not-asserted",
        )
        == 0
    )
    output = capsys.readouterr()
    assert "nothing was checked" in output.err + output.out
    assert "release:other" in output.err + output.out


def test_waiver_counts_as_a_gate(team):
    add_waiver(team, "release")
    seed(team, "release")
    assert run(team, "close", "check", "--id", "r1") == 0


def test_all_gate_scopes_counts_other_part(team):
    add_waiver(team, "release:other", required=True)
    seed(team, "release", whole=True)
    assert run(team, "close", "check", "--id", "r1") == 0


def test_published_result_is_not_changed_when_gates_change(team):
    add_waiver(team, "release")
    seed(team, "release")
    assert run(team, "close", "publish", "--id", "r1", "--from", "lead", "--verdict", "go") == 0
    path = close.close_path(team, "r1")
    before = path.read_bytes()
    gates.set_gate(
        team.root,
        name="tests",
        status="unknown",
        severity="blocker",
        scope="release:other",
        actor="lead",
        evidence_source="manual_review",
    )
    assert run(team, "close", "check", "--id", "r1") == 3
    assert path.read_bytes() == before


@pytest.mark.parametrize("scope", ["milestone", "feature", "hotfix"])
def test_non_release_without_gate_remains_go_but_warns(team, capsys, scope):
    seed(team, scope)
    assert run(team, "close", "check", "--id", "r1") == 0
    assert "nothing was checked" in capsys.readouterr().out


@pytest.mark.parametrize("actor,scope", [("claude-lead", "release:manual"), ("codex-lead", "release:v1")])
def test_manual_examples_stop_at_release_check(tmp_path, monkeypatch, capsys, actor, scope):
    store = Store(tmp_path)
    store.init([actor])
    store.set_role(actor, "lead")
    monkeypatch.setattr(cli, "_resolve_revision", lambda *_: (SHA, "sha"))
    monkeypatch.setattr(cli, "_close_clean_detail", lambda *_: (True, None))
    assert (
        run(
            store,
            "gate",
            "set",
            "--from",
            actor,
            "--scope",
            scope,
            "--name",
            "tests",
            "--status",
            "unknown",
            "--severity",
            "blocker",
        )
        == 0
    )
    assert run(store, "gate", "check", "--scope", scope) == 3
    assert (
        run(
            store,
            "gate",
            "waive",
            "--from",
            actor,
            "--scope",
            scope,
            "--name",
            "tests",
            "--operator",
            actor,
            "--reason",
            "ci-unavailable",
            "--expires",
            "2099-01-01",
        )
        == 0
    )
    assert (
        run(
            store,
            "close",
            "open",
            "--id",
            "r1",
            "--from",
            actor,
            "--scope",
            "release",
            "--revision",
            SHA,
            "--non-lane-isolation-not-asserted",
        )
        == 0
    )
    capsys.readouterr()
    assert run(store, "close", "check", "--id", "r1") == 3
    assert scope in capsys.readouterr().out
