"""#750: the console browser check names the phase it was in when it fails, prints what the page reported, and is
given time by Python that covers every one of its own limits, #944's start-up limits included.

The issue: on a slow Windows runner the check waited 20 s for the first draw and gave up with "label not found",
hiding the page error the test was about. The first-draw wait is now 45 s; any failure names its phase, the time
spent in each phase and the page errors collected so far; a Python time-out names the last phase the check
reached; and #944's exit-86 retry is unchanged. The DevTools protocol itself (a stalled call, a closed socket, a
browser that exits) is tested without a browser by console2_750.test.mjs, run by test_console2_web.py. The two
real-browser cases live in test_console2_browser.py, so they share its one test worker with the other browser runs."""

from __future__ import annotations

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
