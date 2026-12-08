"""A bounded seat report never turns an incomplete look into a sweep."""

import json
import io
import os
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from agenttalk import cli, git_job, janitor
from test_janitor import _backdate, _init_repo, _stale_scratch_task


@pytest.fixture
def scoped(tmp_path, monkeypatch):
    data = _stale_scratch_task(tmp_path)
    cfg = data["cfg"]
    config = cfg.repo / ".agenttalk" / "config.json"
    config.parent.mkdir()
    config.write_text(json.dumps({"scratch": {"root": str(cfg.scratch_root), "tmp_root": str(cfg.tmp_root)}}))
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", str(tmp_path))
    return data


def run(data, *args):
    return cli.main(["--root", str(data["cfg"].repo), "janitor", *args])


@pytest.mark.parametrize("name", ["docs", "tools", "launch-demo", "MANUAL-demo", ".wt-demo", ".agenttalk", ".claude"])
def test_excluded_names_are_kept_by_both_reports(scoped, monkeypatch, capsys, name):
    item = scoped["seat"] / name
    item.mkdir()
    _backdate(item, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    report = janitor.build_report(scoped["cfg"])
    assert item not in [candidate.path for candidate in report.candidates]
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    output = capsys.readouterr().out
    assert f"STALE {item}" not in output and item.exists()


@pytest.mark.parametrize("failure", ["failed", "fence"])
def test_second_checkout_failure_cannot_be_hidden_by_first_keep(scoped, monkeypatch, capsys, failure):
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
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(
        janitor,
        "_in_use_reason",
        lambda cfg, targets: (
            (failure, "second check") if second in targets and first not in targets else ("refused", "first busy")
        ),
    )
    args = cli.build_parser().parse_args(
        ["--root", str(scoped["cfg"].repo), "janitor", "--bounded-report", "seat", "--time-limit", "120"]
    )
    if failure == "fence":
        with pytest.raises(janitor.store_mod.StoreFenceError, match="second check"):
            cli.cmd_janitor(args)
    else:
        assert cli.cmd_janitor(args) != 0
    output = capsys.readouterr().out
    assert "PARTIAL: removes nothing" in output and "COMPLETE for the declared scope" not in output
    assert f"STALE {task}" not in output and task.exists()


def test_complete_scoped_report_keeps_files_and_names_exclusions(scoped, capsys):
    other = scoped["cfg"].scratch_root / "another" / "item"
    other.mkdir(parents=True)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    out = capsys.readouterr().out
    assert out.startswith("PARTIAL") and "COMPLETE for the declared scope" in out
    assert str(scoped["task"]) in out and "excluded" in out.lower()
    assert "--apply" not in out and scoped["task"].exists() and other.exists()


def test_expired_report_is_partial_and_exits_nonzero(scoped, capsys, monkeypatch):
    ticks = iter([0.0, *([100.0] * 100)])
    monkeypatch.setattr(janitor, "_report_clock", lambda: next(ticks))
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "10") != 0
    out = capsys.readouterr().out
    assert out.startswith("PARTIAL") and "PARTIAL: removes nothing" in out
    assert "unchecked" in out.lower() and scoped["task"].exists()


def test_completed_item_is_visible_when_later_work_times_out(scoped, capsys, monkeypatch):
    second = scoped["seat"] / "z-later"
    second.mkdir()
    _backdate(second, 10)
    clock = Clock()
    monkeypatch.setattr(janitor, "_report_clock", clock)
    walk = janitor._bounded_tree

    def stop_after_first(*args):
        result = walk(*args)
        clock.now = 100
        return result

    monkeypatch.setattr(janitor, "_bounded_tree", stop_after_first)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "60") != 0
    out = capsys.readouterr().out
    assert str(scoped["task"]) in out and "unchecked" in out.lower()
    assert "COMPLETE for the declared scope" not in out and second.exists()


def test_unexpected_io_failure_leaves_report_partial(scoped, capsys, monkeypatch):
    def fail(*args):
        raise OSError("test read failure")

    monkeypatch.setattr(janitor, "bounded_report", fail)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "test read failure" in out and "unchecked" in out.lower()
    assert "COMPLETE for the declared scope" not in out


@pytest.mark.parametrize("field", ["partial", "limited"])
def test_sweep_refuses_any_limited_or_partial_report(scoped, field):
    report = janitor.build_report(scoped["cfg"])
    setattr(report, field, True)
    assert "refus" in janitor.apply(scoped["cfg"], report).lower()
    assert report.apply_failed and scoped["task"].exists()


@pytest.mark.parametrize("flag", ["--apply", "--release-report", "--release"])
def test_bounded_mode_cannot_be_combined_with_mutating_modes(scoped, flag):
    args = ["--bounded-report", "seat", "--time-limit", "30", flag]
    if flag == "--release":
        args.append(str(scoped["task"]))
    with pytest.raises(SystemExit) as exc:
        run(scoped, *args)
    assert exc.value.code == 2 and scoped["task"].exists()


class Clock:
    def __init__(self, tick=0):
        self.now = 0.0
        self.tick = tick

    def __call__(self):
        value = self.now
        self.now += self.tick
        return value


def test_clock_interrupts_a_large_flat_nested_walk(scoped, monkeypatch):
    root = scoped["task"]
    for index in range(60):
        file = root / f"f{index}"
        file.write_text("old")
        _backdate(file, 10)
    _backdate(root, 10)
    clock = Clock(tick=1)
    monkeypatch.setattr(janitor, "_report_clock", clock)
    budget = janitor._ReportBudget(48)
    with pytest.raises(janitor._ReportStop, match="time limit"):
        janitor._bounded_tree(root, time.time() - 86400, budget)
    assert clock.now < 60 and root.exists()


def test_clock_interrupts_the_directory_listing(scoped, monkeypatch):
    for index in range(30):
        (scoped["task"] / f"entry-{index}").touch()
    monkeypatch.setattr(janitor, "_report_clock", Clock(tick=1))
    with pytest.raises(janitor._ReportStop, match="time limit"):
        janitor._bounded_entries(scoped["task"], janitor._ReportBudget(42))


def test_clock_interrupts_before_an_empty_nested_walk(scoped, monkeypatch):
    root = scoped["seat"] / "empty"
    root.mkdir()
    _backdate(root, 10)
    clock = Clock()
    monkeypatch.setattr(janitor, "_report_clock", clock)
    budget = janitor._ReportBudget(60)
    clock.now = 24
    with pytest.raises(janitor._ReportStop, match="time limit"):
        janitor._bounded_tree(root, time.time() - 86400, budget)


def test_stale_tree_collects_git_and_freshness_in_one_walk(scoped, monkeypatch):
    root = scoped["task"]
    nested = root / "nested"
    nested.mkdir()
    gitdir = nested / ".git"
    gitdir.mkdir()
    for path in (root / "old.txt", gitdir, nested, root):
        _backdate(path, 10)
    calls = []
    real = janitor._bounded_entries

    def entries(path, budget):
        calls.append(path)
        return real(path, budget)

    monkeypatch.setattr(janitor, "_bounded_entries", entries)
    monkeypatch.setattr(janitor, "_find_git_entries", lambda path: pytest.fail("a second walk ran"))
    newest, found, error = janitor._bounded_tree(root, time.time() - 86400, janitor._ReportBudget(120))
    assert error is None and newest < time.time() - 86400 and found == [gitdir]
    assert sorted(calls) == sorted([root, nested, gitdir])


def test_git_call_is_capped_by_remaining_time_and_none_starts_after_deadline(scoped, monkeypatch):
    if os.name != "nt":
        pytest.skip("this assertion exercises the Windows Git job path")
    clock = Clock()
    monkeypatch.setattr(janitor, "_report_clock", clock)
    budget = janitor._ReportBudget(60)
    seen = []

    class Proc:
        returncode = 0

        def communicate(self, timeout):
            seen.append(timeout)
            return b"output\r\n", b""

    class Job:
        def close(self):
            pass

    monkeypatch.setattr(git_job, "start_in_job", lambda *args, **kwargs: (Proc(), Job()))
    with janitor.bounded_git(budget):
        clock.now = 23
        assert janitor._run_git_checked(scoped["cfg"].repo, "status", timeout=30) == (0, "output\n", "")
        assert seen == [1]
        clock.now = 24
        with pytest.raises(janitor._ReportStop):
            janitor._run_git_checked(scoped["cfg"].repo, "status", timeout=30)
    assert seen == [1]


@pytest.mark.real_git_job
@pytest.mark.skipif(os.name != "nt", reason="Windows job and descendant handling")
def test_git_timeout_stops_a_child_holding_the_output(scoped, tmp_path, monkeypatch, job_starts):
    git = shutil.which("git")
    assert git
    shim = tmp_path / "git.cmd"
    shim.write_text(f'@if "%3"=="status" (ping -n 20 127.0.0.1 > nul) else "{git}" %*\n')
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    with janitor.bounded_git(janitor._ReportBudget(120)):
        with pytest.raises(janitor._ReportStop, match="timed out.*were stopped"):
            janitor._run_git_checked(scoped["cfg"].repo, "status", timeout=1, raw=True)
    job_starts.assert_used()


def test_only_the_selected_seat_checkout_is_checked(scoped, monkeypatch, capsys):
    cfg, root = scoped["cfg"], scoped["seat"]
    inside, outside = root / "checkout", cfg.scratch_root / "another" / "checkout"
    inside.mkdir()
    outside.mkdir(parents=True)
    (inside / ".git").write_text("gitdir: stub")
    _backdate(inside / ".git", 10)
    _backdate(inside, 10)
    checked, activity = [], []
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([cfg.repo, inside, outside], ""))
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: checked.append(path) or "dirty")
    monkeypatch.setattr(
        janitor, "_in_use_reason", lambda config, targets: activity.extend(targets) or ("refused", "busy")
    )
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    out = capsys.readouterr().out
    assert checked == [inside] and activity == [inside]
    assert "busy" in out and "dirty" in out and str(outside) not in out
    assert inside.exists() and outside.exists()


def test_unregistered_git_entry_keeps_stale_task(scoped, monkeypatch, capsys):
    task = scoped["task"]
    git_entry = task / ".git"
    git_entry.write_text("unregistered")
    _backdate(git_entry, 10)
    _backdate(task, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([scoped["cfg"].repo], ""))

    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    out = capsys.readouterr().out
    assert f"KEPT {task}: unregistered .git entry" in out
    assert f"STALE {task}" not in out and git_entry.exists()


def _stale_registered_checkout(scoped, monkeypatch):
    task = scoped["task"]
    git_entry = task / ".git"
    git_entry.write_text("gitdir: stub")
    _backdate(git_entry, 10)
    _backdate(task, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([scoped["cfg"].repo, task], ""))
    return task


def test_failed_in_use_check_leaves_report_partial(scoped, monkeypatch, capsys):
    task = _stale_registered_checkout(scoped, monkeypatch)
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: ("failed", "test failure"))

    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "PARTIAL: removes nothing" in out and "test failure" in out
    assert f"STALE {task}" not in out and "COMPLETE for the declared scope" not in out


def test_in_use_fence_refusal_propagates_with_partial_report(scoped, monkeypatch, capsys):
    task = _stale_registered_checkout(scoped, monkeypatch)
    monkeypatch.setattr(janitor, "_bounded_worktree_status", lambda path: "clean")
    monkeypatch.setattr(janitor, "_in_use_reason", lambda cfg, targets: ("fence", "test fence refusal"))
    args = cli.build_parser().parse_args(
        ["--root", str(scoped["cfg"].repo), "janitor", "--bounded-report", "seat", "--time-limit", "120"]
    )

    with pytest.raises(janitor.store_mod.StoreFenceError, match="test fence refusal"):
        cli.cmd_janitor(args)
    out = capsys.readouterr().out
    assert "PARTIAL: removes nothing" in out
    assert f"STALE {task}" not in out and "COMPLETE for the declared scope" not in out


def test_unverifiable_index_leaves_report_partial(scoped, monkeypatch, capsys):
    task = _stale_registered_checkout(scoped, monkeypatch)
    real_run = janitor._run_git_checked
    monkeypatch.setattr(
        janitor.index_safety,
        "check_hidden_index",
        lambda path: janitor.index_safety.Inspection("unverifiable", "test index failure"),
    )

    def git(repo, *args, **kwargs):
        if list(args) == janitor.index_safety.STATUS_ARGS:
            return 0, "", ""
        return real_run(repo, *args, **kwargs)

    monkeypatch.setattr(janitor, "_run_git_checked", git)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "PARTIAL: removes nothing" in out and "test index failure" in out
    assert "clean" not in out.lower() and f"STALE {task}" not in out


def test_fresh_nested_file_keeps_the_entire_task(scoped, capsys):
    nested = scoped["task"] / "nested"
    nested.mkdir()
    (nested / "fresh").write_text("new")
    _backdate(nested, 10)
    _backdate(scoped["task"], 10)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    out = capsys.readouterr().out
    assert f"KEPT {scoped['task']}: fresh" in out and nested.exists()


def test_unreadable_nested_entry_is_partial_never_safe(scoped, monkeypatch, capsys):
    root = scoped["task"]
    hidden = root / ".git"
    hidden.write_text("private")
    _backdate(hidden, 10)
    _backdate(root, 10)
    original = os.lstat

    def fail(path, *args, **kwargs):
        if Path(path) == hidden:
            raise PermissionError("test unreadable entry")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", fail)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "PARTIAL: removes nothing" in out and "could not check" in out and "unchecked" in out
    assert "COMPLETE for the declared scope" not in out and root.exists()


def test_unreadable_item_does_not_hide_later_items(scoped, monkeypatch, capsys):
    blocked = scoped["seat"] / "m-unreadable"
    later = [scoped["seat"] / "y-later", scoped["seat"] / "z-later"]
    for item in [blocked, *later]:
        item.mkdir()
        _backdate(item, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    scandir = os.scandir

    def fail_one(path):
        if Path(path) == blocked:
            raise PermissionError("test access denied")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", fail_one)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert f"unchecked: {blocked}" in out and "test access denied" in out
    assert all(f"STALE {item}" in out for item in later)
    assert out.rstrip().splitlines()[-1] == "PARTIAL: removes nothing; unchecked items are listed above"
    assert "COMPLETE for the declared scope" not in out


def test_unreadable_item_lstat_does_not_hide_later_items(scoped, monkeypatch, capsys):
    blocked = scoped["seat"] / "m-unreadable"
    later = scoped["seat"] / "z-later"
    for item in (blocked, later):
        item.mkdir()
        _backdate(item, 10)
    monkeypatch.setattr(janitor, "_report_clock", lambda: 0)
    lstat, bounded_entries = os.lstat, janitor._bounded_entries
    listing_done = False
    failures = []

    def list_entries(path, budget):
        nonlocal listing_done
        result = bounded_entries(path, budget)
        if path == scoped["seat"]:
            listing_done = True
        return result

    def fail_one(path, *args, **kwargs):
        if listing_done and Path(path) == blocked and not failures:
            failures.append(path)
            raise PermissionError("test lstat denied")
        return lstat(path, *args, **kwargs)

    monkeypatch.setattr(janitor, "_bounded_entries", list_entries)
    monkeypatch.setattr(os, "lstat", fail_one)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 1
    out = capsys.readouterr().out
    assert failures and f"unchecked: {blocked}" in out and "test lstat denied" in out
    assert f"STALE {later}" in out
    assert out.rstrip().splitlines()[-1] == "PARTIAL: removes nothing; unchecked items are listed above"
    assert "COMPLETE for the declared scope" not in out


def test_partial_header_flushes_before_listing(scoped, monkeypatch):
    class Output(io.StringIO):
        def __init__(self):
            super().__init__()
            self.flushes = 0

        def flush(self):
            self.flushes += 1
            return super().flush()

        def write(self, text):
            if text.startswith("Included:"):
                assert self.flushes > 0, "the PARTIAL header was not flushed before the next output"
            return super().write(text)

    output = Output()
    monkeypatch.setattr("sys.stdout", output)

    def listing(repo):
        assert output.getvalue().startswith("PARTIAL") and output.flushes > 0
        return None, "listing unavailable"

    monkeypatch.delenv("AGENTTALK_STORE_FENCE")
    monkeypatch.setattr(janitor, "_strict_listing", listing)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    assert "PARTIAL: removes nothing" in output.getvalue() and scoped["task"].exists()


@pytest.mark.real_git_job
@pytest.mark.skipif(os.name != "nt", reason="Windows Git job path")
def test_checkout_safety_git_calls_share_the_bounded_job(tmp_path, job_starts):
    repo = tmp_path / "repo"
    _init_repo(repo)
    with janitor.bounded_git(janitor._ReportBudget(120)):
        assert janitor._bounded_worktree_status(repo) == "clean"
    commands = [cmd for cmd, _job in job_starts]
    assert all(any(name in cmd for cmd in commands) for name in ("config", "status", "rev-parse", "ls-files"))
    job_starts.assert_used()


def test_unavailable_checkout_status_is_partial_not_clean(scoped, monkeypatch, capsys):
    cfg = scoped["cfg"]
    checkout = scoped["seat"] / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: stub")
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([cfg.repo, checkout], ""))
    real = janitor._run_git_checked

    def fail(repo, *args, **kwargs):
        if list(args) == janitor.index_safety.STATUS_ARGS:
            return 1, "", "test status failure"
        return real(repo, *args, **kwargs)

    monkeypatch.setattr(janitor, "_run_git_checked", fail)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "could not check checkout status" in out and "PARTIAL: removes nothing" in out
    assert "COMPLETE for the declared scope" not in out and checkout.exists()


def test_missing_checkout_git_entry_is_never_reported_clean(scoped, monkeypatch, capsys):
    cfg = scoped["cfg"]
    checkout = scoped["seat"] / "checkout"
    checkout.mkdir()
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([cfg.repo, checkout], ""))
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "its .git entry is missing" in out and "PARTIAL: removes nothing" in out
    assert "COMPLETE for the declared scope" not in out and checkout.exists()


def test_unreadable_registered_checkout_is_not_silently_skipped(scoped, monkeypatch, capsys):
    checkout = scoped["seat"] / "unreadable"
    checkout.mkdir()
    monkeypatch.setattr(janitor, "_strict_listing", lambda repo: ([scoped["cfg"].repo, checkout], ""))
    monkeypatch.setattr(janitor, "_contains_worktree", lambda root, worktree: True)
    original = os.lstat
    original_exists = Path.exists

    def fail(path, *args, **kwargs):
        if Path(path) == checkout:
            raise PermissionError("test unreadable checkout")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", fail)
    monkeypatch.setattr(Path, "exists", lambda path: False if path == checkout else original_exists(path))
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") != 0
    out = capsys.readouterr().out
    assert "could not check checkout" in out and "test unreadable checkout" in out


def test_normal_status_keeps_its_existing_unbounded_runner(scoped, monkeypatch):
    seen = []
    monkeypatch.setattr(janitor.index_safety, "excludes_file_reason", lambda path: None)
    monkeypatch.setattr(
        janitor.index_safety, "check_hidden_index", lambda path: janitor.index_safety.Inspection("safe")
    )
    monkeypatch.setattr(git_job, "start_in_job", lambda *a, **k: pytest.fail("normal mode used a report job"))

    def run_git(command, **kwargs):
        seen.append(kwargs)
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(janitor.subprocess, "run", run_git)
    assert not janitor.is_dirty_worktree(scoped["cfg"].repo)
    assert len(seen) == 1 and "timeout" not in seen[0]


def test_excluded_temp_root_is_not_read_by_scoped_report(scoped, monkeypatch, capsys):
    temp = scoped["cfg"].tmp_root
    original = os.lstat

    def fail(path, *args, **kwargs):
        if Path(path) == temp:
            pytest.fail("the excluded temp root was read")
        return original(path, *args, **kwargs)

    monkeypatch.setattr(os, "lstat", fail)
    assert run(scoped, "--bounded-report", "seat", "--time-limit", "120") == 0
    assert "COMPLETE for the declared scope" in capsys.readouterr().out
