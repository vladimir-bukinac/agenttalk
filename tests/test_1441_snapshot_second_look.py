"""#1441: Get-ProcSnapshot takes a second look at a program that has no exact start time.

The supervisor reads the process list twice: CIM first (parents, command lines), then Get-Process (exact
start times). A program that ends between the two readings used to stay in the snapshot without an exact
start time, which marks the agent's whole process tree invalid for good. Now such a row is left out, as the
next poll would see it, but only when both hold:

- Windows answers the second look with exactly "no process with this id". Any other answer (the program is
  still there, access denied, an unexpected error) keeps the row without a time, as before; a lookup that
  throws fails the whole snapshot, as any failure there already does.
- No row still in the list names it as its parent. Ended rows are left out from the bottom up: an ended program
  whose children all ended too (for example its console host) goes with them, but leaving out an ended program
  above a live child would cut that child off from the agent's tree, so the supervisor could call a partial tree
  complete and restart only part of it.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess  # nosec B404 - runs only the real PowerShell with a test script
import sys
from pathlib import Path

import pytest
from test_supervisor import _owned_tree_plan, _proc, _ps_iso, _wrap_snap

from agenttalk import supervisor as sup

pytestmark = pytest.mark.skipif(
    os.name != "nt" or shutil.which("pwsh") is None,
    reason="Get-ProcSnapshot reads Windows processes through CIM; it needs Windows and PowerShell 7",
)


def _snapshot_function() -> str:
    template = sup.PS_TEMPLATE
    return template[
        template.index("function Get-ProcSnapshot($path) {") : template.index("function Stop-Tree($targets) {")
    ]


def _pslit(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _pwsh(tmp_path: Path, lines: list[str]) -> None:
    path = tmp_path / "second_look.ps1"
    path.write_text("\n".join(["$ErrorActionPreference = 'Stop'", _snapshot_function(), *lines]), encoding="utf-8-sig")
    done = subprocess.run(  # nosec B603
        [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-File", str(path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr


# ---- stand-in process lists: the real function, fed rows the test chooses -------------------------------------

_ANSWERS = {  # what the stand-in Get-Process -Id says for a program with no exact time
    "missing": ("NoProcessFoundForGivenId", "ObjectNotFound"),
    "inaccessible": ("AccessDenied", "PermissionDenied"),
    "unexpected": ("SomethingElse", "NotSpecified"),
}


def _date(iso: str) -> str:
    return f"[datetimeoffset]::Parse({_pslit(iso)}, [Globalization.CultureInfo]::InvariantCulture)"


def _mocked_snapshot(tmp_path: Path, rows: list[dict], answers: dict[int, str]) -> tuple[object, list[int]]:
    """Run Get-ProcSnapshot over `rows`. Every row whose pid is not in `answers` is live with its exact start; a
    row in `answers` has no live entry, and its second look gets that answer. Returns the snapshot file's content
    and the pids the function looked up one by one."""
    snapshot, looked = tmp_path / "snapshot.json", tmp_path / "looked.txt"
    cim = ",\n".join(
        f"  [pscustomobject]@{{ ProcessId = {r['pid']}; ParentProcessId = {r['parent_pid']};"
        f" Name = {_pslit(r['name'])}; CommandLine = {_pslit(r['command_line'])};"
        f" CreationDate = {_date(r['start_time'])} }}"
        for r in rows
    )
    live = ",\n".join(
        f"  [pscustomobject]@{{ Id = {r['pid']}; StartTime = {_date(r['start_time'])} }}"
        for r in rows
        if r["pid"] not in answers
    )
    answer_table = "; ".join(f"{pid} = {_pslit(answer)}" for pid, answer in answers.items())
    errors = "; ".join(f"{_pslit(k)} = @({_pslit(v[0])}, {_pslit(v[1])})" for k, v in _ANSWERS.items())
    _pwsh(
        tmp_path,
        [
            f"$script:cim = @(\n{cim}\n)",
            f"$script:live = @(\n{live}\n)",
            f"$script:answers = @{{ {answer_table} }}",
            f"$script:errors = @{{ {errors} }}",
            "$script:looked = [Collections.Generic.List[int]]::new()",
            "function Get-CimInstance { $script:cim }",
            "function Get-Process {",
            "  [CmdletBinding()] param([int]$Id = -1)",
            "  if ($Id -lt 0) { return $script:live }",
            "  $script:looked.Add($Id)",
            "  $answer = $script:answers[$Id]",
            "  if ($answer -eq 'present') { return [pscustomobject]@{ Id = $Id } }",
            "  $record = if ($answer -eq 'throws') { 'LookupBroke', 'NotSpecified' } else { $script:errors[$answer] }",
            "  $err = [Management.Automation.ErrorRecord]::new([Exception]::new('stand-in answer'), $record[0],",
            "    [Management.Automation.ErrorCategory]$record[1], $Id)",
            "  if ($answer -eq 'throws') { $PSCmdlet.ThrowTerminatingError($err) }",
            "  $PSCmdlet.WriteError($err)",
            "}",
            f"$null = Get-ProcSnapshot {_pslit(snapshot)}",
            f"Set-Content -LiteralPath {_pslit(looked)} -Value ($script:looked -join ',')",
        ],
    )
    text = looked.read_text(encoding="utf-8-sig").strip()
    return json.loads(snapshot.read_text(encoding="utf-8")), [int(x) for x in text.split(",") if x]


def _chain(*tail: int) -> list[dict]:
    """The reviewer's rows: wrapper 300 -> launcher 301 -> brain 302, then each pid in `tail` below the one before."""
    rows = [
        _wrap_snap()[0],
        _proc(301, 300, "codex.exe", "codex exec --json", _ps_iso(600000)),
        _proc(302, 301, "codex.exe", "codex tui", _ps_iso(700000)),
    ]
    parent = 302
    for step, pid in enumerate(tail):
        rows.append(_proc(pid, parent, "cmd.exe", f"cmd /c step {step}", _ps_iso(800000 + step * 10000)))
        parent = pid
    return rows


@pytest.mark.parametrize(
    ("tail", "ended"),
    [
        pytest.param((303, 304), {303}, id="ended-intermediate-with-live-child"),
        pytest.param((303, 304, 305), {303, 304}, id="two-ended-intermediates-with-live-grandchild"),
    ],
)
def test_an_ended_parent_with_one_living_child_stays_and_the_agent_is_held(
    tmp_path: Path, tail: tuple[int, ...], ended: set[int]
) -> None:
    rows, looked = _mocked_snapshot(tmp_path, _chain(*tail), dict.fromkeys(ended, "missing"))

    assert sorted(r["pid"] for r in rows) == [300, 301, 302, *tail], "a live descendant stays reachable"
    assert all(r["start_filetime"] is None for r in rows if r["pid"] in ended)
    assert looked == sorted(ended), "every row without an exact time gets a second look"
    plan = _owned_tree_plan(rows)
    tree = plan["next_state"]["owned_process_tree"]
    assert plan["action"] == sup.WARN_ONLY
    assert tree["status"] == "invalid"
    assert tail[-1] in [entry["pid"] for entry in tree["entries"]]
    assert plan["kill_targets"] == [], "nothing is stopped or restarted on a tree with a possibly live part"


def test_an_ended_parent_with_two_ended_children_is_left_out_with_them_and_the_set_stays_valid(
    tmp_path: Path,
) -> None:
    # zlead's case from the first trial: the lead's program and both of its children had ended. An ended child
    # must not count as a reason to keep its parent, or the mark comes exactly as before.
    chain = [
        *_chain(303),
        _proc(304, 303, "conhost.exe", "conhost 0x4", _ps_iso(810000)),
        _proc(305, 303, "git.exe", "git status", _ps_iso(820000)),
    ]
    rows, looked = _mocked_snapshot(tmp_path, chain, dict.fromkeys((303, 304, 305), "missing"))

    assert sorted(r["pid"] for r in rows) == [300, 301, 302], "all three are gone"
    assert looked == [303, 304, 305]
    assert _owned_tree_plan(rows)["next_state"]["owned_process_tree"]["status"] == "complete"


@pytest.mark.parametrize(
    "tail",
    [
        pytest.param((303,), id="ended-program"),
        pytest.param((303, 304), id="ended-program-with-an-ended-child-such-as-its-console-host"),
    ],
)
def test_ended_programs_without_a_live_child_are_left_out_and_the_tree_is_complete(
    tmp_path: Path, tail: tuple[int, ...]
) -> None:
    rows, looked = _mocked_snapshot(tmp_path, _chain(*tail), dict.fromkeys(tail, "missing"))

    assert sorted(r["pid"] for r in rows) == [300, 301, 302]
    assert looked == list(tail), "only the rows without an exact time get a second look"
    assert all(r["start_filetime"] for r in rows)
    assert _owned_tree_plan(rows)["next_state"]["owned_process_tree"]["status"] == "complete"


def test_a_refused_look_keeps_the_row(tmp_path: Path) -> None:
    _assert_kept_without_a_time(tmp_path, "inaccessible")


@pytest.mark.parametrize("answer", ["present", "unexpected"])
def test_any_other_answer_but_no_such_process_keeps_the_row(tmp_path: Path, answer: str) -> None:
    _assert_kept_without_a_time(tmp_path, answer)


def _assert_kept_without_a_time(tmp_path: Path, answer: str) -> None:
    rows, looked = _mocked_snapshot(tmp_path, _chain(303), {303: answer})

    kept = [r for r in rows if r["pid"] == 303]
    assert looked == [303]
    assert len(kept) == 1 and kept[0]["start_filetime"] is None
    plan = _owned_tree_plan(rows)
    assert plan["next_state"]["owned_process_tree"]["status"] == "invalid"
    assert plan["kill_targets"] == []


def test_a_second_look_that_throws_fails_the_whole_snapshot(tmp_path: Path) -> None:
    content, looked = _mocked_snapshot(tmp_path, _chain(303), {303: "throws"})

    assert looked == [303]
    assert content == {"unavailable": True}, "the planner reads this as unavailable and fails closed"


# ---- real programs: the real CIM list and the real Get-Process -----------------------------------------------

_WAITER = "import os, sys, time\nwhile os.path.exists(sys.argv[1]):\n    time.sleep(0.02)\n"


def _run_real(tmp_path: Path, body: list[str]) -> dict:
    snapshot, out = tmp_path / "snapshot.json", tmp_path / "result.json"
    _pwsh(
        tmp_path,
        [
            *body,
            f"if (-not (Get-ProcSnapshot {_pslit(snapshot)})) {{ throw 'snapshot unavailable' }}",
            f"$rows = @(Get-Content -Raw {_pslit(snapshot)} | ConvertFrom-Json)",
            "function Find-Row([int]$id) { @($rows | Where-Object { [int]$_.pid -eq $id })[0] }",
            "$gone = Find-Row $script:goneId",
            "$reused = Find-Row $script:reusedId",
            "$self = Find-Row $PID",
            "@{ gone_listed = [bool]$gone; reused_listed = [bool]$reused;",
            "   reused_filetime = $(if ($reused) { $reused.start_filetime } else { 'no row' });",
            "   self_filetime = $self.start_filetime } |",
            f"  ConvertTo-Json | Set-Content -LiteralPath {_pslit(out)} -Encoding utf8",
        ],
    )
    return json.loads(out.read_text(encoding="utf-8-sig"))


def test_a_program_that_ends_between_the_two_readings_is_left_out(tmp_path: Path) -> None:
    # A real program that runs until its signal file is removed. The stand-in for Get-CimInstance reads the real
    # list while it runs, then removes the file and waits until the program AND each of its children in that list
    # (its console helper) have ended, each by its own process id, with a time limit: so all of them end exactly
    # between the supervisor's two readings, with no time window to hit. The real Get-Process then answers "no such
    # process" for each, and the ended rows are left out from the leaves upward.
    waiter, signal = tmp_path / "waiter.py", tmp_path / "keep-running"
    waiter.write_text(_WAITER, encoding="utf-8")
    signal.write_text("", encoding="utf-8")
    python = getattr(sys, "_base_executable", sys.executable)  # the real Python: no venv starter with a child
    result = _run_real(
        tmp_path,
        [
            f"$script:signal = {_pslit(signal)}",
            f"$script:child = Start-Process -FilePath {_pslit(python)} -ArgumentList @('-I',"
            f" {_pslit(chr(34) + str(waiter) + chr(34))}, {_pslit(chr(34) + str(signal) + chr(34))})"
            " -WindowStyle Hidden -PassThru",
            "$script:goneId = $script:child.Id",
            "$script:reusedId = -1",
            "function Wait-Ended([int]$id, [string]$what) {",
            "  $running = Get-Process -Id $id -ErrorAction SilentlyContinue",
            "  if ($running -and -not $running.WaitForExit(30000)) {",
            '    throw "the $what (process $id) was still running 30 seconds after the signal file was removed"',
            "  }",
            "}",
            "function Get-CimInstance {",
            "  $list = @(CimCmdlets\\Get-CimInstance @args)",
            "  if (-not @($list | Where-Object { [int]$_.ProcessId -eq $script:goneId })) {"
            " throw 'the waiting program is not in the list' }",
            "  $helpers = @($list | Where-Object { [int]$_.ParentProcessId -eq $script:goneId } |"
            " ForEach-Object { [int]$_.ProcessId })",
            "  Remove-Item -LiteralPath $script:signal",
            "  Wait-Ended $script:goneId 'waiting Python'",
            "  foreach ($helper in $helpers) { Wait-Ended $helper 'console helper of the waiting Python' }",
            "  $script:child.Dispose()",
            "  $list",
            "}",
        ],
    )
    assert result["gone_listed"] is False
    assert result["self_filetime"], "a running program keeps its exact start time"


# zlead's point 1: between the readings Windows gave the listed number to a NEW program. This stand-in lists the
# test's own PowerShell under an hour-old creation time, so the live program with that number has another start.
_NUMBER_REUSED = [
    "$script:goneId = -1",
    "$script:reusedId = $PID",
    "function Get-CimInstance {",
    "  $old = [datetimeoffset](Get-Process -Id $PID).StartTime",
    "  [pscustomobject]@{ ProcessId = [int]$PID; ParentProcessId = 0; Name = 'pwsh.exe'; CommandLine = $null;",
    "                     CreationDate = $old.AddHours(-1) }",
    "}",
]


def test_a_number_given_to_a_new_program_keeps_its_row_without_a_start_time(tmp_path: Path) -> None:
    result = _run_real(tmp_path, _NUMBER_REUSED)
    assert result["reused_listed"] is True, "a program that is still there is never left out"
    assert result["reused_filetime"] is None, "so the tree is marked invalid, exactly as before this change"
