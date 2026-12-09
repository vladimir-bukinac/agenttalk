"""#1051: in `janitor --bounded-report`, a failed check of one checkout leaves that entry unchecked; the walk goes on.

Since #1030, an entry the report cannot read is listed as unchecked and the walk goes on. A failed in-use check of an
entry that holds a checkout, and a failed status check of a registered checkout, still stop the whole walk. Failing
tests only, through #1030's entry point, fixture and injections; a store-fence refusal still stops the run.
"""

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from agenttalk import cli, janitor
from test_janitor import _backdate
from test_janitor_bounded_1030 import run, scoped  # noqa: F401 - the shared fixture

# The closing line #1030 prints when items were listed as unchecked (its unreadable-entry branch). The in-use case is
# taken to end the same way, as the issue's suggested shape marks the report as having skipped something; if the
# plan decides another closing line for it, the builder changes UNCHECKED_CLOSING for that case only.
UNCHECKED_CLOSING = "PARTIAL: removes nothing; unchecked items are listed above"


def two_checkouts(scoped, monkeypatch):  # noqa: F811
    """Two stale entries in the seat, each a registered checkout (sorted: the first is walked first)."""
    first, second = scoped["seat"] / "a-first", scoped["seat"] / "b-second"
    for checkout in (first, second):
        checkout.mkdir()
        (checkout / ".git").write_text("gitdir: stub")
        _backdate(checkout / ".git", 10)
        _backdate(checkout, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([scoped["cfg"].repo, first, second], ""))
    return first, second


def lines_about(out, item):
    return [line for line in out.splitlines() if str(item) in line and not line.startswith("CHECKOUT STATUS")]


# ------------------------------------------------------------------ red until #1051 is fixed
def test_a_failed_in_use_check_lists_the_entry_as_unchecked_and_the_walk_goes_on(scoped, monkeypatch, capsys):  # noqa: F811
    """The issue's case: today the walk stops at the first entry, and the second is never reported."""
    first, second = two_checkouts(scoped, monkeypatch)
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(
        janitor, "_in_use_reason", lambda cfg, targets: ("failed", "test in-use failure") if first in targets else None
    )
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"STALE {second}" in out and f"STALE {scoped['task']}" in out  # the walk went on
    about_first = lines_about(out, first)
    assert len(about_first) == 1 and about_first[0].startswith(f"unchecked: {first}: "), about_first
    assert "test in-use failure" in about_first[0]  # never STALE or KEPT
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING
    assert "COMPLETE for the declared scope" not in out


def test_a_failed_checkout_status_check_does_not_stop_the_walk_or_call_its_entry_stale(scoped, monkeypatch, capsys):  # noqa: F811
    """Today the status check runs before any entry is listed, and its failure stops the whole report."""
    first, second = two_checkouts(scoped, monkeypatch)

    def status(path):
        if Path(path) == first:
            raise janitor._CheckoutCheckFailed(f"could not check checkout status {path}: test status failure")
        return "clean"

    monkeypatch.setattr(janitor, "_bounded_worktree_status", status)
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"STALE {second}" in out and f"STALE {scoped['task']}" in out  # the walk went on
    assert "test status failure" in out
    assert f"unchecked: {first}: could not check checkout status {first}: test status failure" in out
    assert f"unchecked: {first}: holds a checkout that could not be checked: {first}" in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING
    assert not [line for line in lines_about(out, first) if line.startswith(("STALE", "KEPT"))]  # never STALE or KEPT
    assert out.rstrip().splitlines()[-1].startswith("PARTIAL: removes nothing")
    assert "COMPLETE for the declared scope" not in out


# ------------------------------------------------------------------ guards: green today, green after
def test_a_store_fence_refusal_still_stops_the_run(scoped, monkeypatch, capsys):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(
        janitor, "_in_use_reason", lambda cfg, targets: ("fence", "test fence refusal") if first in targets else None
    )
    args = cli.build_parser().parse_args(
        ["--root", str(scoped["cfg"].repo), "janitor", "--bounded-report", "seat", "--time-limit", "120"]
    )
    with pytest.raises(janitor.store_mod.StoreFenceError, match="test fence refusal"):
        cli.cmd_janitor(args)
    out = capsys.readouterr().out
    assert f"STALE {second}" not in out and f"STALE {first}" not in out  # the run stopped there
    assert (
        out.rstrip().splitlines()[-1]
        == "PARTIAL: removes nothing; a fence refused a check; remaining items are unchecked"
    )


def test_an_unreadable_entry_is_still_listed_as_unchecked_beside_healthy_checkouts(scoped, monkeypatch, capsys):  # noqa: F811
    """#1030's unreadable-entry branch, unchanged: listed as unchecked, the walk goes on, the same closing line."""
    first, second = two_checkouts(scoped, monkeypatch)
    blocked = scoped["seat"] / "c-unreadable"
    blocked.mkdir()
    _backdate(blocked, 10)
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    scandir = os.scandir

    def fail_one(path):
        if Path(path) == blocked:
            raise PermissionError("test access denied")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", fail_one)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"unchecked: {blocked}" in out and "test access denied" in out
    assert f"STALE {first}" in out and f"STALE {second}" in out and f"STALE {scoped['task']}" in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING


def test_time_limit_during_checkout_status_still_stops_the_walk(scoped, monkeypatch, capsys):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)

    def status(path):
        if Path(path) == first:
            raise janitor._ReportStop("time limit reached")
        return "clean"

    monkeypatch.setattr(janitor, "_bounded_worktree_status", status)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert "time limit reached" in out
    assert f"STALE {first}" not in out and f"STALE {second}" not in out
    assert out.rstrip().splitlines()[-1].startswith("PARTIAL: removes nothing")
    assert "remaining items" in out.rstrip().splitlines()[-1]


def test_fence_refusal_during_checkout_status_still_stops_the_walk(scoped, monkeypatch, capsys):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)

    def status(path):
        if Path(path) == first:
            raise janitor.store_mod.StoreFenceError("checkout fence refusal")
        return "clean"

    monkeypatch.setattr(janitor, "_bounded_worktree_status", status)
    args = cli.build_parser().parse_args(
        ["--root", str(scoped["cfg"].repo), "janitor", "--bounded-report", "seat", "--time-limit", "120"]
    )
    with pytest.raises(janitor.store_mod.StoreFenceError, match="checkout fence refusal"):
        cli.cmd_janitor(args)
    out = capsys.readouterr().out
    assert f"STALE {first}" not in out and f"STALE {second}" not in out
    assert (
        out.rstrip().splitlines()[-1]
        == "PARTIAL: removes nothing; a fence refused a check; remaining items are unchecked"
    )


def test_fresh_entry_with_unchecked_checkout_remains_kept(scoped, monkeypatch, capsys):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)
    os.utime(first, None)

    def status(path):
        if Path(path) == first:
            raise janitor._CheckoutCheckFailed("test checkout failure")
        return "clean"

    monkeypatch.setattr(janitor, "_bounded_worktree_status", status)
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"unchecked: {first}: test checkout failure" in out
    assert f"KEPT {first}: fresh" in out and f"STALE {second}" in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING


def test_checkout_lstat_failure_is_unchecked_and_the_walk_continues(scoped, monkeypatch, capsys):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)
    lstat = os.lstat

    def fail_one(path, *args, **kwargs):
        if Path(path) == first:
            raise PermissionError("test checkout lstat denied")
        return lstat(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", fail_one)
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"unchecked: {first}: could not check checkout {first}:" in out
    assert "test checkout lstat denied" in out
    assert f"STALE {first}" not in out and f"STALE {second}" in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING


def test_gone_registered_checkout_is_skipped_and_report_completes(scoped, monkeypatch, capsys):  # noqa: F811
    gone = scoped["seat"] / "gone-checkout"
    assert not gone.exists()
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([scoped["cfg"].repo, gone], ""))
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    out = capsys.readouterr().out
    assert f"STALE {scoped['task']}" in out
    assert f"unchecked: {gone}" not in out
    assert out.rstrip().splitlines()[-1] == "COMPLETE for the declared scope; removes nothing"


def test_second_unchecked_checkout_keeps_containing_entry_unchecked(scoped, monkeypatch, capsys):  # noqa: F811
    task = scoped["task"]
    first, second = task / "first", task / "second"
    for checkout in (first, second):
        checkout.mkdir()
        (checkout / ".git").write_text("gitdir: stub")
        _backdate(checkout / ".git", 10)
        _backdate(checkout, 10)
    _backdate(task, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([scoped["cfg"].repo, first, second], ""))

    def status(path):
        if Path(path) == second:
            raise janitor._CheckoutCheckFailed("second checkout failed")
        return "clean"

    monkeypatch.setattr(janitor, "_bounded_worktree_status", status)
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"CHECKOUT STATUS {first}: clean" in out
    assert f"unchecked: {second}: second checkout failed" in out
    assert f"unchecked: {task}: holds a checkout that could not be checked: {second}" in out
    assert f"STALE {task}" not in out and f"KEPT {task}" not in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING


@pytest.mark.parametrize("failure", ["missing_git", "runner_error", "bad_exit", "bad_index"])
def test_real_status_failures_are_unchecked(scoped, monkeypatch, capsys, failure):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)
    exists = Path.exists
    run_git = janitor._run_git_checked

    def git_exists(path):
        if path == first / ".git" and failure == "missing_git":
            return False
        return exists(path)

    def git_status(path, *args, **kwargs):
        if kwargs:
            return run_git(path, *args, **kwargs)
        if Path(path) == first:
            if failure == "runner_error":
                raise OSError("test runner denied")
            if failure == "bad_exit":
                return 1, "", "test status failed"
        return 0, "", ""

    def hidden_index(path):
        bad = Path(path) == first and failure == "bad_index"
        return SimpleNamespace(state="unverifiable" if bad else "safe", reason="test index failed")

    monkeypatch.setattr(Path, "exists", git_exists)
    monkeypatch.setattr(janitor, "_run_git_checked", git_status)
    monkeypatch.setattr(janitor.index_safety, "check_hidden_index", hidden_index)
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    reason = {
        "missing_git": "its .git entry is missing",
        "runner_error": "test runner denied",
        "bad_exit": "test status failed",
        "bad_index": "test index failed",
    }[failure]
    assert f"unchecked: {first}:" in out and reason in out
    assert f"CHECKOUT STATUS {second}: clean" in out and f"STALE {second}" in out
    assert f"STALE {first}" not in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING


def test_git_exists_error_is_unchecked(scoped, monkeypatch, capsys):  # noqa: F811
    first, second = two_checkouts(scoped, monkeypatch)
    exists = Path.exists
    run_git = janitor._run_git_checked

    def git_exists(path):
        if path == first / ".git":
            raise PermissionError("test git access denied")
        return exists(path)

    monkeypatch.setattr(Path, "exists", git_exists)

    def git_status(path, *args, **kwargs):
        return run_git(path, *args, **kwargs) if kwargs else (0, "", "")

    monkeypatch.setattr(janitor, "_run_git_checked", git_status)
    monkeypatch.setattr(janitor.index_safety, "check_hidden_index", lambda path: SimpleNamespace(state="safe"))
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: None)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert f"unchecked: {first}:" in out and "test git access denied" in out
    assert f"CHECKOUT STATUS {second}: clean" in out and f"STALE {second}" in out
    assert f"STALE {first}" not in out
    assert out.rstrip().splitlines()[-1] == UNCHECKED_CLOSING
