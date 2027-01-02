"""Release closes must not report GO when no gate applies."""

import json
import re
import shlex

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
    assert "close open --id <new id> --scope release --revision <commit> --gate-scope" in text
    assert "release:other" in text and text.rstrip().endswith("Replace marked placeholders before running.")
    assert run(team, "close", "publish", "--id", "r1", "--from", "lead", "--verdict", "go") == 3
    output = capsys.readouterr()
    assert "nothing was checked" in output.out + output.err
    assert "release:other" in output.out + output.err and "gate set" in output.out + output.err
    assert "open" in output.out + output.err
    assert close.load_close(team, "r1")["status"] != close.PUBLISHED


@pytest.mark.parametrize(
    "scope,parts,first,second",
    [
        ("release", [], "--scope release --name <check>", "--gate-scope <part> after you set up its check"),
        ("milestone", ["ops"], "--scope milestone --name <check>", "--gate-scope ops"),
        (
            "release:x",
            [],
            '--scope <part> --name <check> --status <green|red>, where <part> is "release:x"',
            "after you set up its check",
        ),
        ("release", ["release:manual"], "--scope release --name <check>", "where <part> is a listed part"),
        ("release:x", ["ops"], '--status <green|red>, where <part> is "release:x"', "--gate-scope ops"),
    ],
)
def test_empty_gate_notice_explains_only_actual_placeholders(scope, parts, first, second):
    text = close._empty_gate_notice({"scope": scope}, {"nothing_checked": True, "available_scopes": parts})
    assert first in text and second in text
    left, right = text.split("or open the close with", 1)
    assert ("where <part>" in left) == ("--scope <part>" in left)
    assert ("where <part>" in right or "after you set up" in right) == ("--gate-scope <part>" in right)
    assert "if shown" not in text and "..." not in text
    assert text.endswith(". Replace marked placeholders before running.")


def test_empty_gate_notice_uses_safe_parts_and_escapes_other_values():
    text = close._empty_gate_notice(
        {"scope": "release:x;danger"}, {"nothing_checked": True, "available_scopes": ["ops"]}
    )
    assert "gate set --scope <part>" in text and '"release:x\\u003bdanger"' in text
    assert "close open --id <new id> --scope release --revision <commit> --gate-scope ops" in text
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


FILLED = {"<part>": "ops", "<check>": "ci", "<green|red>": "green", "<new id>": "r2", "<commit>": SHA, "<kind>": "x"}


@pytest.mark.parametrize(
    "record,parts",
    [
        ({"scope": "release"}, []),
        ({"scope": "release"}, ["ops"]),
        ({"scope": "release:x"}, ["release:manual"]),
        ({"scope": "milestone", "gate_scope": "part one"}, ["ops"]),
        ({"scope": "odd kind:x"}, []),
    ],
)
def test_the_hold_lines_run_once_the_marked_placeholders_are_filled_in(record, parts):
    text = close._empty_gate_notice(record, {"nothing_checked": True, "available_scopes": parts})
    assert "..." not in text and text.endswith("Replace marked placeholders before running.")
    lines = re.findall(r"agenttalk ((?:gate set|close open) .*?)(?=, |\. Replace| after you)", text)
    assert [line.split()[:2] for line in lines] == [["gate", "set"], ["close", "open"]]
    parser = cli.build_parser()
    gate, opened = (
        parser.parse_args(shlex.split(re.sub("|".join(map(re.escape, FILLED)), lambda m: FILLED[m[0]], line)))
        for line in lines
    )  # a missing or unknown option ends the parser with SystemExit
    assert (gate.name, gate.status) == ("ci", "green")
    assert (opened.id, opened.revision, opened.gate_scope) == ("r2", SHA, "ops")
    assert opened.scope == ("x" if record["scope"].startswith("odd") else record["scope"].split(":")[0])
    if record["scope"].startswith("odd"):
        assert 'where <kind> is "odd kind"' in text


def test_publish_of_a_close_with_nothing_checked_says_so_without_saving_it(team, capsys):
    seed(team, "milestone")
    assert run(team, "close", "publish", "--id", "r1", "--from", "lead", "--verdict", "go") == 0
    out = capsys.readouterr().out
    assert out.index("published close r1: GO") < out.index("nothing was checked")
    assert "warnings" not in json.dumps(close.load_close(team, "r1")["final"])


def test_publish_of_a_close_with_a_check_says_nothing_of_the_kind(team, capsys):
    add_waiver(team, "milestone")
    seed(team, "milestone")
    assert run(team, "close", "publish", "--id", "r1", "--from", "lead", "--verdict", "go") == 0
    assert "nothing was checked" not in capsys.readouterr().out
