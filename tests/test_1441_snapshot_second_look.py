"""#1441: Get-ProcSnapshot takes a second look at a program that has no exact start time.

The supervisor reads the process list twice: CIM first (parents, command lines), then Get-Process (exact
start times). A program that ends between the two readings used to stay in the snapshot without an exact
start time, which marks the agent's whole process tree invalid for good. Now a program that is gone at the
second look is left out, as the next poll would see it. A program that is still there keeps its row without
a time, as before; that includes a process number that Windows gave to a new program between the readings.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess  # nosec B404 - runs only the real PowerShell with a test script
from pathlib import Path

import pytest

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


def _run(tmp_path: Path, body: list[str]) -> dict:
    snapshot = tmp_path / "snapshot.json"
    out = tmp_path / "result.json"
    script = "\n".join(
        [
            "$ErrorActionPreference = 'Stop'",
            _snapshot_function(),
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
        ]
    )
    path = tmp_path / "second_look.ps1"
    path.write_text(script, encoding="utf-8-sig")
    done = subprocess.run(  # nosec B603
        [shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-File", str(path)],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(out.read_text(encoding="utf-8-sig"))


# The real CIM list is read while a short real program still runs; this stand-in for Get-CimInstance then waits
# until that program has ended, so it ends exactly between the supervisor's two readings.
_ENDS_BETWEEN_READINGS = [
    "$script:child = Start-Process -FilePath $env:ComSpec -ArgumentList '/c', 'ping -n 3 127.0.0.1 >nul'"
    " -WindowStyle Hidden -PassThru",
    "$script:goneId = $script:child.Id",
    "$script:reusedId = -1",
    "function Get-CimInstance {",
    "  $list = @(CimCmdlets\\Get-CimInstance @args)",
    "  if (-not @($list | Where-Object { [int]$_.ProcessId -eq $script:goneId })) { throw 'program ended too early' }",
    "  $script:child.WaitForExit(); $script:child.Dispose()",
    "  $list",
    "}",
]


def test_a_program_that_ends_between_the_two_readings_is_left_out(tmp_path: Path) -> None:
    result = _run(tmp_path, _ENDS_BETWEEN_READINGS)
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
    result = _run(tmp_path, _NUMBER_REUSED)
    assert result["reused_listed"] is True, "a program that is still there is never left out"
    assert result["reused_filetime"] is None, "so the tree is marked invalid, exactly as before this change"


def test_rows_with_an_exact_time_get_no_second_look(tmp_path: Path) -> None:
    function = _snapshot_function()
    second_look = [line for line in function.splitlines() if "Get-Process -Id $pidValue" in line]
    assert len(second_look) == 1
    assert "$null -eq $startFiletime" in second_look[0]
