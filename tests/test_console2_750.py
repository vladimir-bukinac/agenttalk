"""#750: the console browser check names the phase it was in when it fails, prints what the page reported, and is
given time by Python that covers every one of its own limits, #944's start-up limits included.

The issue: on a slow Windows runner the check waited 20 s for the first draw and gave up with "label not found",
hiding the page error the test was about. The first-draw wait is now 45 s; any failure names its phase, the time
spent in each phase and the page errors collected so far; a Python time-out names the last phase the check
reached; and #944's exit-86 retry is unchanged. The DevTools protocol itself (a stalled call, a closed socket, a
browser that exits) is tested without a browser by console2_750.test.mjs, run by test_console2_web.py. The two
real-browser cases live in test_console2_browser.py, so they share its one test worker with the other browser runs."""

from __future__ import annotations

import os
import shutil
import subprocess

import pytest

import test_console2_browser as browser

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


@needs_node
def test_750_the_outer_time_out_covers_every_phase_limit_including_944s_start_up_limits():
    budgets = browser.phase_budgets_ms()
    # #944: the session start may take its own budget plus one more limit, then four steps of 30 s each.
    assert budgets["startup"] == 90000 + 30000 + 4 * 30000
    assert budgets["firstDraw"] == 45000
    assert browser.browser_check_timeout_s() == sum(budgets.values()) / 1000 + browser.CHECK_MARGIN_S
    assert browser.browser_check_timeout_s() > 240  # the fixed value before, which ignored #944's limits


@pytest.mark.parametrize(
    "stderr",
    [
        "console2 check: phase startup started at 0 ms\nconsole2 check: phase first-draw started at 5 ms\n",
        b"console2 check: phase startup started at 0 ms\nconsole2 check: phase first-draw started at 5 ms\n",
        None,
    ],
    ids=["text", "bytes", "nothing"],
)
def test_750_a_python_time_out_names_the_last_phase_and_is_never_retried(tmp_path, stderr):
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        raise subprocess.TimeoutExpired(argv, 999, stderr=stderr)

    with pytest.raises(pytest.fail.Exception) as failure:
        browser.run_browser_check("http://x/v2", tmp_path / "profile", [], browser="browser", run=run)
    assert len(calls) == 1
    said = str(failure.value)
    assert ("in phase first-draw" in said and "phase startup started" in said) if stderr else "in phase unknown" in said


def test_750_exit_86_still_earns_exactly_one_retry_and_a_time_out_after_it_is_not_retried(tmp_path):
    calls = []

    def run(argv, **kwargs):
        calls.append(argv)
        if len(calls) == 1:
            return subprocess.CompletedProcess(argv, browser.NO_ANSWER_EXIT, stdout="", stderr="no answer")
        raise subprocess.TimeoutExpired(argv, 999, stderr="console2 check: phase keys started at 9 ms\n")

    with pytest.raises(pytest.fail.Exception, match="in phase keys"):
        browser.run_browser_check("http://x/v2", tmp_path / "profile", [], browser="browser", run=run)
    assert len(calls) == 2 and calls[1][4].endswith("profile-retry")


def test_750_start_up_keeps_944s_limits_and_every_later_phase_is_named():
    """The check's main flow cannot be imported (it starts a browser), so its wiring is pinned in its text: start-up
    gets no protocol limit of its own (#944's limits end those steps and alone give exit 86), and every later phase is
    started by name with its own budget."""
    source = browser.CHECK.read_text(encoding="utf-8")
    assert "phase('startup', null);" in source
    for name, budget in (
        ("navigate", "NAVIGATE_BUDGET_MS"),
        ("head-start", "HEAD_START_MS"),
        ("first-draw", "firstDrawBudgetMs"),
        ("keys", "KEYS_BUDGET_MS"),
        ("stream-redraw-1", "REDRAW_BUDGET_MS"),
        ("stream-redraw-2", "REDRAW_BUDGET_MS"),
        ("board-render", "BOARD_RENDER_BUDGET_MS"),
        ("board-redraw", "REDRAW_BUDGET_MS"),
        ("board-keys", "BOARD_KEYS_BUDGET_MS"),
    ):
        assert f"phase('{name}', {budget});" in source, name
    assert "process.exit(e && e.noAnswer ? NO_ANSWER_EXIT : 1)" in source  # #944's exit code, unchanged


# --- fix round 1 (our Codex reviewer) ---------------------------------------------------------------------------------


@needs_node
def test_750_r1_a_port_file_that_cannot_be_removed_still_prints_the_phase_report(tmp_path):
    """A folder where the browser's port file goes cannot be removed as a file: the check fails before any browser is
    started, and the failure still names its phase and says what the page reported (nothing, yet)."""
    profile = tmp_path / "profile"
    (profile / "DevToolsActivePort").mkdir(parents=True)  # a real removal failure, not a stand-in
    (profile / "DevToolsActivePort" / "keep.txt").write_text("x", encoding="utf-8")
    result = subprocess.run(
        ["node", str(browser.CHECK), "no-browser-is-started", "http://127.0.0.1:9/", str(profile), "[]"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        cwd=browser.REPO_ROOT,
    )
    err = result.stderr
    assert result.returncode == 1, err
    assert "could not remove the stale DevToolsActivePort" in err
    assert "failed in phase startup" in err and "the page reported no errors" in err, err


_OUTLIVES_NODE = r"""
import { spawn } from 'node:child_process';
const [heartbeat] = process.argv.slice(2);
// A real child that outlives this Node when only Node is stopped: it writes the time every 100 ms, and stops by
// itself after 90 s so a failed run leaves nothing behind for long. On Windows, Node puts its ordinary children in a
// kill-on-close job of its own, so only a detached child outlives it there; elsewhere an ordinary child does (a
// detached one would leave the process group the time-out stops).
const write = `require('fs').writeFileSync(${JSON.stringify(heartbeat)}, String(Date.now()))`;
const beat = `setInterval(() => ${write}, 100); setTimeout(() => process.exit(0), 90000);`;
spawn(process.execPath, ['-e', beat], { stdio: 'ignore', detached: process.platform === 'win32' }).unref();
process.stderr.write('console2 check: phase startup started at 0 ms\n');
setInterval(() => {}, 1000);  // and this Node never finishes
"""


@needs_node
@pytest.mark.real_git_job  # the real Windows job layer, as the browser checks use it (see test_console2_browser.py)
def test_750_r1_an_outer_time_out_stops_everything_the_check_started(tmp_path, monkeypatch):
    """Python's time-out used to stop Node only, so Node never reached its own clean-up and the browser it started
    could stay running. Now Node runs in a Windows job of its own (a process group of its own elsewhere), and the
    time-out stops the whole of it. The child here is real and would outlive Node; afterwards it no longer runs."""
    import time

    script = tmp_path / "outlives-node.mjs"
    script.write_text(_OUTLIVES_NODE, encoding="utf-8")
    heartbeat = tmp_path / "heartbeat.txt"
    monkeypatch.setattr(browser, "browser_check_timeout_s", lambda: 4.0)

    started = time.monotonic()
    with pytest.raises(pytest.fail.Exception, match="in phase startup"):
        browser._run_check(["node", str(script), str(heartbeat)])
    assert time.monotonic() - started < 30, "the time-out did not end the run promptly"
    assert heartbeat.exists(), "the child never started, so this run proves nothing"
    time.sleep(0.7)
    first = heartbeat.read_text(encoding="utf-8")
    time.sleep(1.5)
    assert heartbeat.read_text(encoding="utf-8") == first, "the child the check started is still running"


# --------------------------------------------------------------------- fix round 2: owned clean-up on every exit

windows_jobs = pytest.mark.skipif(os.name != "nt", reason="the check is held in a Windows job only on Windows")

_HOLDS_A_CHILD = r"""
import { spawn } from 'node:child_process';
const [heartbeat, mode] = process.argv.slice(2);
// Like _OUTLIVES_NODE, but this Node also ends by itself after 90 s, so a red run leaves nothing for long. Modes:
// "quick" ends at once (exit 0); "with-child" starts the real child that would outlive Node; "alone" starts none.
if (mode === 'quick') process.exit(0);
if (mode === 'with-child') {
  const write = `require('fs').writeFileSync(${JSON.stringify(heartbeat)}, String(Date.now()))`;
  const beat = `setInterval(() => ${write}, 100); setTimeout(() => process.exit(0), 90000);`;
  spawn(process.execPath, ['-e', beat], { stdio: 'ignore', detached: process.platform === 'win32' }).unref();
}
process.stderr.write('console2 check: phase startup started at 0 ms\n');
setInterval(() => {}, 1000);
setTimeout(() => process.exit(0), 90000);
"""


def _held_procs(monkeypatch, *, job=True):
    """Records every Node the harness starts. With `job=False`, `git_job.start_in_job` answers as it does when no job
    could be made or assigned: the process, started, and no job."""
    from agenttalk import git_job

    started = []
    real = git_job.start_in_job

    def start(argv, **kwargs):
        if job:
            proc, held = real(argv, **kwargs)
        else:
            proc, held = subprocess.Popen(argv, **kwargs), None  # noqa: S603  # nosec B603
        started.append(proc)
        return proc, held

    monkeypatch.setattr(git_job, "start_in_job", start)
    return started


def _still_beating(heartbeat) -> bool:
    import time

    time.sleep(0.7)
    first = heartbeat.read_text(encoding="utf-8")
    time.sleep(1.5)
    return heartbeat.read_text(encoding="utf-8") != first


def _wait_for(path, seconds=30.0) -> None:
    import time

    end = time.monotonic() + seconds
    while not path.exists():
        assert time.monotonic() < end, f"{path.name} never appeared"
        time.sleep(0.05)


@needs_node
@windows_jobs
@pytest.mark.real_git_job
def test_750_r2_without_a_held_job_the_check_is_not_run_and_no_browser_starts(tmp_path, monkeypatch):
    """When no job holds Node, the real check is not run: it waits for the harness's "go", which never comes; the
    harness stops and reaps the Node it holds and fails, saying why. The "browser" here is a stand-in that would leave
    a mark the moment it started."""
    import json
    import time

    started = _held_procs(monkeypatch, job=False)
    monkeypatch.setattr(browser, "browser_check_timeout_s", lambda: 6.0)
    mark = tmp_path / "browser-started.txt"
    stand_in = ["-e", f"require('fs').writeFileSync({json.dumps(str(mark))}, 'started')", "--"]
    argv = [
        "node",
        str(browser.CHECK),
        shutil.which("node"),
        "http://127.0.0.1:9/",
        str(tmp_path / "profile"),
        json.dumps(stand_in),
    ]

    with pytest.raises(pytest.fail.Exception, match="not put in a Windows job"):
        browser._run_check(argv)

    assert len(started) == 1 and started[0].returncode is not None, "the Node the harness held was not reaped"
    time.sleep(1.0)
    assert not mark.exists(), "a browser was started without a held job"


@needs_node
@windows_jobs
@pytest.mark.real_git_job
def test_750_r2_a_job_stop_that_fails_fails_the_test_after_node_is_reaped(tmp_path, monkeypatch):
    """`GitJob.stop` answering False is not "stopped": the test fails and says so, after the Node it holds is killed
    and reaped. (The time-out path: the stand-in Node never finishes.)"""
    from agenttalk import git_job

    started = _held_procs(monkeypatch)
    monkeypatch.setattr(git_job.GitJob, "stop", lambda self: False)
    monkeypatch.setattr(browser, "browser_check_timeout_s", lambda: 4.0)
    script = tmp_path / "holds-a-child.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")

    with pytest.raises(pytest.fail.Exception, match="could not be stopped"):
        browser._run_check(["node", str(script), str(tmp_path / "unused.txt"), "alone"])

    assert len(started) == 1 and started[0].returncode is not None, "the Node the harness held was not reaped"


@needs_node
@windows_jobs
@pytest.mark.real_git_job
def test_750_r2_a_job_close_that_fails_fails_the_test(tmp_path, monkeypatch):
    """`GitJob.close` answering False (here after the real close, so nothing leaks) fails an otherwise good run, and
    the Node it held is reaped."""
    from agenttalk import git_job

    started = _held_procs(monkeypatch)
    real_close = git_job.GitJob.close

    def close(self):
        real_close(self)
        return False

    monkeypatch.setattr(git_job.GitJob, "close", close)
    script = tmp_path / "quick.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")

    with pytest.raises(AssertionError, match="could not be closed"):
        browser._run_check(["node", str(script), str(tmp_path / "unused.txt"), "quick"])

    assert len(started) == 1 and started[0].returncode is not None


class _Injected(Exception):
    pass


@needs_node
@windows_jobs
@pytest.mark.real_git_job
@pytest.mark.parametrize("injected", [_Injected, KeyboardInterrupt], ids=["error", "interrupt"])
def test_750_r2_an_error_while_waiting_stops_the_job_and_the_original_error_is_raised(tmp_path, monkeypatch, injected):
    """An error other than a time-out while the harness waits for Node (here raised once the real child runs) still
    stops the whole job, kills and reaps Node and closes the job, then raises the ORIGINAL error."""
    started = _held_procs(monkeypatch)
    script = tmp_path / "holds-a-child.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")
    heartbeat = tmp_path / "heartbeat.txt"
    raised = injected("injected while waiting for the check")
    real_popen_communicate = subprocess.Popen.communicate
    calls = []

    def communicate(self, *args, **kwargs):
        calls.append(kwargs.get("timeout"))
        if len(calls) == 1:
            _wait_for(heartbeat)
            raise raised
        return real_popen_communicate(self, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", communicate)

    with pytest.raises(injected) as caught:
        browser._run_check(["node", str(script), str(heartbeat), "with-child"])

    assert caught.value is raised
    assert len(started) == 1 and started[0].returncode is not None, "the Node the harness held was not reaped"
    assert not _still_beating(heartbeat), "the child the check started is still running"


@needs_node
@windows_jobs
@pytest.mark.real_git_job
def test_750_r2_a_reap_that_times_out_is_not_swallowed_without_reaping(tmp_path, monkeypatch):
    """After the time-out, the read that collects Node's last output can itself time out. Node is then still waited
    for (bounded) and reaped, and the time-out is still the error raised."""
    started = _held_procs(monkeypatch)
    monkeypatch.setattr(browser, "browser_check_timeout_s", lambda: 4.0)
    script = tmp_path / "holds-a-child.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")
    real_popen_communicate = subprocess.Popen.communicate
    calls = []

    def communicate(self, *args, **kwargs):
        calls.append(kwargs.get("timeout"))
        if len(calls) == 2:
            raise subprocess.TimeoutExpired(self.args, kwargs.get("timeout"))
        return real_popen_communicate(self, *args, **kwargs)

    monkeypatch.setattr(subprocess.Popen, "communicate", communicate)

    with pytest.raises(pytest.fail.Exception, match="in phase startup"):
        browser._run_check(["node", str(script), str(tmp_path / "heartbeat.txt"), "alone"])

    assert len(calls) >= 2
    assert len(started) == 1 and started[0].returncode is not None, "the Node the harness held was not reaped"


@needs_node
def test_750_r2_the_check_starts_nothing_until_it_is_told_go(tmp_path):
    """The gate itself: told to wait (CONSOLE2_CHECK_WAIT_FOR_GO=1), the real check whose stdin ends without "go" exits
    at once, says why, and never starts its (stand-in) browser. The harness sends "go" only once it holds Node."""
    import json

    mark = tmp_path / "browser-started.txt"
    stand_in = ["-e", f"require('fs').writeFileSync({json.dumps(str(mark))}, 'started')", "--"]
    result = subprocess.run(
        [
            "node",
            str(browser.CHECK),
            shutil.which("node"),
            "http://127.0.0.1:9/",
            str(tmp_path / "profile"),
            json.dumps(stand_in),
        ],
        input="",
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        cwd=browser.REPO_ROOT,
        env={**os.environ, "CONSOLE2_CHECK_WAIT_FOR_GO": "1"},
    )
    assert result.returncode == 1, result.stderr
    assert "not started: the runner did not say go" in result.stderr
    assert "phase startup started" not in result.stderr
    assert not mark.exists()


# ------------------------------------------- #987: the whole group after a normal end, and every clean-up step runs
#
# Gap 1 (Linux and macOS): after a normal end Node had already been collected, so the clean-up skipped the group stop
# and a browser process left in Node's group kept running. Now the harness waits for Node to end WITHOUT collecting
# it, stops the group, and only then collects Node. Gap 2 (every system): an interruption or error in one clean-up
# step skipped the later ones; now every step runs and the first exception (the same object) is raised at the end.
#
# Tests 1, 2, 4 and 5 need a process group: they are skipped on Windows, where the job stops everything the check
# started on every exit, and Node also puts its own children in a kill-on-close job, so an ordinary child dies with
# Node anyway. They run on Linux (pidfd) and on macOS (kqueue).

posix_groups = pytest.mark.skipif(
    os.name == "nt",
    reason="the job stops everything the check started on every exit; on Windows Node also puts its own children in "
    "a kill-on-close job, so an ordinary child dies with Node anyway",
)

# A stand-in check that ends normally (exit 0) while a process it started is still running in its group. The process
# holding the test's FIFO open for writing is the one that must be stopped: the FIFO ends exactly when it is gone.
# "child" mode: Node's own child holds the FIFO. "grandchild" mode: Node's child starts a grandchild that holds it,
# and Node ends that child at exit, as the real check's child.kill() ends the browser's main process only.
# Whoever holds the FIFO ends by itself when the test creates the stop file (so a red run leaves nothing), and after
# 90 s at the latest.
_ENDS_NORMALLY = r"""
import { spawn } from 'node:child_process';
import fs from 'node:fs';
const [fifo, ready, stop, mode] = process.argv.slice(2);
const holder = `
  const fs = require('fs');
  const held = fs.openSync(${JSON.stringify(fifo)}, 'w');
  fs.writeFileSync(${JSON.stringify(ready)}, 'ready');
  setInterval(() => { if (fs.existsSync(${JSON.stringify(stop)})) process.exit(0); }, 50);
  setTimeout(() => process.exit(0), 90000);
`;
const starter = `
  require('child_process').spawn(process.execPath, ['-e', ${JSON.stringify(holder)}], { stdio: 'ignore' });
  setInterval(() => {}, 1000);
  setTimeout(() => process.exit(0), 90000);
`;
const child = spawn(process.execPath, ['-e', mode === 'grandchild' ? starter : holder], { stdio: 'ignore' });
const wait = setInterval(() => {
  if (!fs.existsSync(ready)) return;
  clearInterval(wait);
  if (mode === 'grandchild') child.kill();
  process.stderr.write('console2 check: phase startup started at 0 ms\n');
  process.exit(0);
}, 20);
setTimeout(() => process.exit(3), 60000);
"""


def _read_until_writer_gone(fd, seconds=30.0) -> bool:
    """True once the FIFO's last writer is gone (end of file), False if it is still open after `seconds`."""
    import select
    import time

    end = time.monotonic() + seconds
    while True:
        left = end - time.monotonic()
        if left <= 0:
            return False
        readable, _, _ = select.select([fd], [], [], left)
        if readable:
            try:
                if os.read(fd, 4096) == b"":
                    return True
            except BlockingIOError:
                pass


@needs_node
@posix_groups
@pytest.mark.parametrize("mode", ["child", "grandchild"])
def test_987_a_process_left_in_the_group_is_stopped_after_a_normal_end(tmp_path, mode):
    """Tests 1 and 2 (Linux and macOS). The check ends normally (exit 0) while a process it started still runs in its
    group: Node's own child, or a grandchild after Node ended the child (as the real check ends the browser's main
    process only). Before #987 the clean-up skipped the group stop after a normal end and that process kept running."""
    fifo = tmp_path / "held.fifo"
    os.mkfifo(fifo)
    reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)  # opened first, so the holder's open for writing does not wait
    script = tmp_path / "ends-normally.mjs"
    script.write_text(_ENDS_NORMALLY, encoding="utf-8")
    ready, stop = tmp_path / "ready.txt", tmp_path / "stop.txt"
    try:
        result = browser._run_check(["node", str(script), str(fifo), str(ready), str(stop), mode])
        assert result.returncode == 0, result.stderr
        assert ready.exists(), "the process holding the FIFO never started, so this run proves nothing"
        gone = _read_until_writer_gone(reader)
    finally:
        stop.write_text("stop", encoding="utf-8")  # a holder still running ends by itself
        os.close(reader)
    assert gone, f"the {mode} the check started still runs after a normal end"


def _quick_node(tmp_path) -> list[str]:
    script = tmp_path / "quick.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")
    return ["node", str(script), str(tmp_path / "unused.txt"), "quick"]


def _recorded_popen(monkeypatch) -> list:
    """Records every Node `_run_owned` starts outside Windows (where it uses Popen directly)."""
    started = []

    class Recorded(subprocess.Popen):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            started.append(self)

    monkeypatch.setattr(subprocess, "Popen", Recorded)
    return started


@needs_node
@posix_groups
def test_987_the_group_is_stopped_before_node_is_collected(tmp_path, monkeypatch):
    """Test 4 (Linux and macOS). The group's number is Node's number: only while Node is ended but not collected is
    that number still reserved, so the group stop must come first."""
    started = _recorded_popen(monkeypatch)
    real_killpg = os.killpg
    stops = []

    def killpg(pgid, sig):
        stops.append((pgid, started[0].returncode))
        return real_killpg(pgid, sig)

    monkeypatch.setattr(os, "killpg", killpg)
    result = browser._run_check(_quick_node(tmp_path))
    assert result.returncode == 0
    assert stops == [(started[0].pid, None)], "the group was not stopped, or only after Node was collected"


@needs_node
@posix_groups
def test_987_without_a_wait_that_keeps_node_uncollected_no_group_is_stopped_after_collection(tmp_path, monkeypatch):
    """Test 5 (Linux and macOS). Where neither os.pidfd_open nor a kqueue process note exists, the harness keeps the old
    order (collect, no group stop after a normal end) and says so with a warning: a group is never stopped by a number
    whose process was already collected."""
    import errno
    import select

    def no_pidfd(pid, flags=0):
        raise OSError(errno.ENOSYS, "pidfd_open is not available")

    monkeypatch.setattr(os, "pidfd_open", no_pidfd, raising=False)
    monkeypatch.delattr(select, "kqueue", raising=False)
    started = _recorded_popen(monkeypatch)
    stops = []
    monkeypatch.setattr(os, "killpg", lambda pgid, sig: stops.append(started[0].returncode))

    with pytest.warns(UserWarning, match="process group could not be stopped after a normal end"):
        result = browser._run_check(_quick_node(tmp_path))

    assert result.returncode == 0
    assert stops == [], "a group was stopped after Node had been collected"


class _CleanupRecorder:
    """A stand-in Node and job for `_end_owned`: each records its calls, and the steps named in `fail` raise the given
    exception objects once."""

    def __init__(self, fail: dict):
        self.calls: list[str] = []
        self.fail = dict(fail)
        self.returncode = None
        self.pid = -1  # never used: a job is held, so no group is stopped

    def _step(self, name):
        self.calls.append(name)
        if name in self.fail:
            raise self.fail.pop(name)

    # the job
    def stop(self):
        self._step("stop")
        return True

    def close(self):
        self._step("close")
        return True

    # Node
    def kill(self):
        self._step("kill")

    def communicate(self, input=None, timeout=None):
        self._step("collect")
        self.returncode = -9
        return "out", "err"

    def wait(self, timeout=None):
        self._step("wait")
        self.returncode = -9
        return -9


_STEPS = ["stop", "kill", "collect", "close"]


@pytest.mark.parametrize("kind", [_Injected, KeyboardInterrupt], ids=["error", "interrupt"])
@pytest.mark.parametrize("step", _STEPS)
def test_987_an_exception_in_one_clean_up_step_still_lets_every_later_step_run(step, kind):
    """Test 3 (every system). The step that raises still lets every later step run, Node ends up collected (fix round:
    also when the collection itself was the step interrupted, which then finishes its bounded collection) and the job
    closed, and the exception raised is the very object that was raised, raised once every step has run."""
    raised = kind(f"injected in {step}")
    held = _CleanupRecorder({step: raised})

    with pytest.raises(kind) as caught:
        browser._end_owned(held, held)

    assert caught.value is raised
    for later in _STEPS[_STEPS.index(step) + 1 :]:
        assert later in held.calls, f"{later} did not run after {step} raised"
    assert held.calls[-1] == "close"
    assert held.returncode is not None, "Node was not collected"  # even when the collection itself was interrupted


def test_987_when_two_clean_up_steps_raise_the_first_exception_is_the_one_raised():
    first, second = KeyboardInterrupt("first, in the job stop"), _Injected("second, in the job close")
    held = _CleanupRecorder({"stop": first, "close": second})

    with pytest.raises(KeyboardInterrupt) as caught:
        browser._end_owned(held, held)

    assert caught.value is first
    assert held.calls == ["stop", "kill", "collect", "close"]


@needs_node
@pytest.mark.real_git_job
@pytest.mark.parametrize("kind", [_Injected, KeyboardInterrupt], ids=["error", "interrupt"])
def test_987_the_runs_own_error_still_wins_and_every_clean_up_step_runs(tmp_path, monkeypatch, kind):
    """Test 6 (every system). The run times out (its own error); then the first clean-up step, the job or group stop,
    is interrupted right after it stopped everything. The time-out is still the error raised, with the interruption
    chained to it, and the later steps still ran: Node is collected and, on Windows, the job closed."""
    raised = kind("injected in the clean-up's first step")
    closed = []
    if os.name == "nt":
        from agenttalk import git_job

        started = _held_procs(monkeypatch)
        real_stop, real_close = git_job.GitJob.stop, git_job.GitJob.close

        def stop(self):
            real_stop(self)
            raise raised

        def close(self):
            closed.append(True)
            return real_close(self)

        monkeypatch.setattr(git_job.GitJob, "stop", stop)
        monkeypatch.setattr(git_job.GitJob, "close", close)
    else:
        started = _recorded_popen(monkeypatch)
        real_killpg = os.killpg

        def killpg(pgid, sig):
            real_killpg(pgid, sig)
            raise raised

        monkeypatch.setattr(os, "killpg", killpg)
    script = tmp_path / "holds-a-child.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")

    with pytest.raises(subprocess.TimeoutExpired) as caught:
        browser._run_owned(["node", str(script), str(tmp_path / "unused.txt"), "alone"], 4.0)

    assert caught.value.__cause__ is raised, "the clean-up's interruption is not chained to the run's own error"
    assert len(started) == 1 and started[0].returncode is not None, "Node was not collected"
    if os.name == "nt":
        assert closed == [True], "the job was not closed"


# --------------------------------------------- #987 fix round: an interrupted collection is still finished (bounded)


class _ReadOutput:
    """Stands in for `_NodeOutput` (the reader `_run_owned` uses on Linux and macOS): counts the reads of its result."""

    def __init__(self):
        self.reads = 0

    def result(self):
        self.reads += 1
        return "out", "err", True


@pytest.mark.parametrize("kind", [_Injected, KeyboardInterrupt], ids=["error", "interrupt"])
def test_987_r2_an_interrupted_wait_in_the_output_path_still_collects_node_and_reads_its_output(kind):
    """Fix round, stand-in (every system): the clean-up of the path `_run_owned` takes on Linux and macOS, where Node is
    collected with `wait` and its output comes from the reader. An interruption of that wait used to skip the rest of
    the collection: Node stayed uncollected and its output unread. Now the collection is finished within its bounded
    waits, the job is closed, and the very same exception is raised at the end."""
    raised = kind("injected in the wait that collects Node")
    held = _CleanupRecorder({"wait": raised})
    output = _ReadOutput()

    with pytest.raises(kind) as caught:
        browser._end_owned(held, held, output)

    assert caught.value is raised
    assert held.returncode is not None, "Node was not collected"
    assert output.reads >= 1, "Node's output was not read"
    assert held.calls[-1] == "close"


@needs_node
@pytest.mark.real_git_job
@pytest.mark.parametrize("kind", [_Injected, KeyboardInterrupt], ids=["error", "interrupt"])
def test_987_r2_an_interrupted_collection_after_the_runs_own_error_is_still_finished(tmp_path, monkeypatch, kind):
    """Fix round (every system, real Node): the run times out, then the clean-up's call that collects Node is
    interrupted once (on Windows `communicate`; elsewhere `wait`, after the reader). The collection is finished anyway:
    a collecting call completes after the interrupted one. The time-out is still the error raised, with the
    interruption chained to it, Node is collected and, on Windows, the job closed."""
    raised = kind("injected in the clean-up's collection")
    name = "communicate" if os.name == "nt" else "wait"
    collection_timeout = browser._REAP_S if os.name == "nt" else 2 * browser._REAP_S
    real = getattr(subprocess.Popen, name)
    collecting = []

    def collect(self, *args, **kwargs):
        if kwargs.get("timeout") != collection_timeout:
            return real(self, *args, **kwargs)  # the run's own wait, and anything else
        if not collecting:
            collecting.append("raised")
            raise raised
        result = real(self, *args, **kwargs)
        collecting.append("done")
        return result

    monkeypatch.setattr(subprocess.Popen, name, collect)
    closed = []
    if os.name == "nt":
        from agenttalk import git_job

        started = _held_procs(monkeypatch)
        real_close = git_job.GitJob.close

        def close(self):
            closed.append(True)
            return real_close(self)

        monkeypatch.setattr(git_job.GitJob, "close", close)
    else:
        started = _recorded_popen(monkeypatch)
    script = tmp_path / "holds-a-child.mjs"
    script.write_text(_HOLDS_A_CHILD, encoding="utf-8")

    with pytest.raises(subprocess.TimeoutExpired) as caught:
        browser._run_owned(["node", str(script), str(tmp_path / "unused.txt"), "alone"], 4.0)

    assert caught.value.__cause__ is raised, "the clean-up's interruption is not chained to the run's own error"
    assert collecting == ["raised", "done"], "Node's collection was not finished after it was interrupted"
    assert len(started) == 1 and started[0].returncode is not None, "Node was not collected"
    if os.name == "nt":
        assert closed == [True], "the job was not closed"
