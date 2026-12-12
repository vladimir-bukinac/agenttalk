"""#1070 part 3: the probe's numbers script reads the gate's real pytest check and log, refuses missing evidence,
compares exact times, and maps each push run of a pinned arm to a round (each arm's runs in creation order are rounds
1, 2, 3); a run on any other commit is ignored and a re-run attempt is a gap. Synthetic artifacts in the exact shape
the probe workflow uploads; no network, no git, no gh.
Run: pytest scripts/test_probe_1070_macos_workers.py (kept out of tests/, which the gate runs and the package ships)."""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent / "probe_1070_macos_workers.py"
CONTROL, TREATMENT, OTHER = "c" * 40, "d" * 40, "e" * 40
LEGS = [(py, part) for py in ("3.10", "3.11", "3.12", "3.13") for part in ("source", "wheel")]


def _script():
    spec = importlib.util.spec_from_file_location("probe_1070_macos_workers", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _failure_log(names):
    lines = ["collected 3 items", "..F", "=" * 30 + " FAILURES " + "=" * 30]
    lines += [f"{'_' * 20} {name} {'_' * 20}" for name in names]
    return "\n".join([*lines, f"{len(names)} failed, 2 passed"]) + "\n"


def _clock(minutes, hour=1):
    seconds = round(minutes * 60)
    return f"2026-12-12T{hour + seconds // 3600:02d}:{seconds // 60 % 60:02d}:{seconds % 60:02d}Z"


def _artifacts(
    tmp_path,
    *,
    failed=None,
    minutes=None,
    drop=None,
    recorded=None,
    extra_run=None,
    early=None,
    rerun=None,
    unfinished=None,
    runs_per_arm=None,
    unidentified=(),
    job_only=(),
    job_success=(),
):
    """Push runs per arm (three each unless ``runs_per_arm[workers]`` says otherwise), every one attempt 1 with 8 jobs;
    an arm's runs in creation order are its rounds 1, 2, 3. The runs list comes newest first, as GitHub lists it.
    ``failed[workers]`` names the tests each job of that arm fails, ``minutes[workers]`` a number or a function of
    (round, python, part), ``drop`` = (workers, what) takes the log or the check from one job of round 3,
    ``recorded[workers]`` = {field: value} overrides what that arm's jobs record, ``extra_run`` adds a run on that
    commit, ``early`` = workers makes one job of that arm's round 2 start before its run, and ``rerun`` = workers
    makes that arm's round 2 a re-run (attempt 2). ``unfinished`` = (workers, status, attempt) makes that arm's round 1
    not completed (with that run attempt). The list honours ``status=completed`` in the request, as GitHub does."""
    failed, minutes = failed or {}, minutes or {2: 52, 3: 34}
    counts = {2: 3, 3: 3, **(runs_per_arm or {})}
    plan = [(w, sha, n) for w, sha in ((2, CONTROL), (3, TREATMENT)) for n in range(1, counts[w] + 1)]
    plan += [(3, extra_run, 1)] if extra_run else []
    runs, jobs = [], {}
    for index, (workers, sha, number) in enumerate(plan):
        run, rnd, hour = 100 + index, str(number), 1 + 2 * index  # created and started in plan order
        attempt, status = (2 if rerun == workers and number == 2 else 1), "completed"
        if unfinished and unfinished[0] == workers and number == 1 and sha != extra_run:
            status, attempt = unfinished[1], unfinished[2]
        runs.append(
            {"id": run, "head_sha": sha, "run_attempt": attempt, "status": status, "created_at": _clock(0, hour)}
        )
        jobs[run] = []
        for py, part in LEGS:
            bundle = tmp_path / str(run) / f"probe-1070-a1-macos-{py}-{part}"
            check_id = f"pytest-{part}-py{py.replace('.', '')}"
            names = failed.get(workers, [])
            log = b"internal error without a test name\n" if workers in unidentified else _failure_log(names).encode()
            logs = bundle / "dev-gate-evidence" / "logs"
            logs.mkdir(parents=True)
            (bundle / "probe-1070").mkdir()
            machine = {
                "GITHUB_RUN_ID": str(run),
                "GITHUB_RUN_ATTEMPT": "1",
                "workers": str(workers),
                "arm_commit": sha,
                "cpu_count": 3,
                "hw.ncpu": "3",
                **(recorded or {}).get(workers, {}),
            }
            (bundle / "probe-1070" / "machine.json").write_text(json.dumps(machine))
            check = {
                "id": check_id,
                "status": "fail" if names or workers in unidentified else "pass",
                "duration_ms": 30 * 60000,
                "log": {"artifact_path": f"logs/{check_id}.log", "sha256": hashlib.sha256(log).hexdigest()},
            }
            last = rnd == "3" and (py, part) == LEGS[-1] and sha != extra_run
            if not (last and drop == (workers, "log")):
                (logs / f"{check_id}.log").write_bytes(log)
            checks = [] if last and drop == (workers, "check") else [check]
            (bundle / "dev-gate-evidence" / "dev-gate-evidence.json").write_text(json.dumps({"checks": checks}))
            length = minutes[workers] if not callable(minutes[workers]) else minutes[workers](rnd, py, part)
            carried = early == workers and rnd == "2" and (py, part) == LEGS[0]
            jobs[run].append(
                {
                    "name": f"probe (macos/{py}/{part})",
                    "run_attempt": 1,
                    "conclusion": "failure"
                    if (names or workers in unidentified or workers in job_only) and workers not in job_success
                    else "success",
                    "started_at": _clock(-1, hour) if carried else _clock(0, hour),
                    "completed_at": _clock(length, hour),
                    "steps": [],
                }
            )
    listed = sorted(runs, key=lambda r: r["created_at"], reverse=True)  # GitHub lists the newest run first

    def gh_get(path):
        if "/actions/workflows/" in path:
            shown = [r for r in listed if r["status"] == "completed" or "status=completed" not in path]
            return {"workflow_runs": shown}
        run, rest = path.split("/runs/")[1].split("/attempts/")
        assert rest.split("/")[0] == "1", "only attempt 1 of a run is ever read"
        if "/jobs" in rest:
            return {"jobs": jobs[int(run)]}
        started = next(r["created_at"] for r in runs if r["id"] == int(run))
        return {"run_attempt": 1, "run_started_at": started}

    return gh_get


def _verdict(tmp_path, monkeypatch, rounds=("1", "2", "3"), **kwargs):
    probe = _script()
    monkeypatch.setattr(probe, "gh_get", _artifacts(tmp_path, **kwargs))
    rows = probe.collect("fork/agenttalk", tmp_path, CONTROL, TREATMENT)
    return probe.decide(rows, list(rounds))


def test_a_clean_fast_treatment_is_adopted(tmp_path, monkeypatch):
    """The control case: every job passes, the treatment is fast and the control sound."""
    lines, verdict = _verdict(tmp_path, monkeypatch)
    assert verdict == "adopt the third worker", lines


def test_treatment_failures_the_control_did_not_have_are_new_failures(tmp_path, monkeypatch):
    """Review of 336aaedc: every control job fails one test and every treatment job another. Read from the gate's real
    check (pytest-<part>-py<NN>) and its log, the treatment's failure is new, so the third worker is not adopted."""
    lines, verdict = _verdict(tmp_path, monkeypatch, failed={2: ["test_only_in_control"], 3: ["test_new_with_three"]})
    assert verdict == "keep two workers", lines
    assert any("test_new_with_three" in line for line in lines), lines


@pytest.mark.parametrize("what", ["log", "check"])
@pytest.mark.parametrize("workers", [2, 3])
def test_a_missing_pytest_check_or_log_makes_the_probe_incomplete(tmp_path, monkeypatch, workers, what):
    """Missing evidence is never "no failures": one job without its pytest check or its log, and there is no verdict."""
    lines, verdict = _verdict(tmp_path, monkeypatch, failed={2: ["test_a"], 3: ["test_a"]}, drop=(workers, what))
    assert verdict == "incomplete", lines


def test_a_job_that_ran_another_commit_makes_the_probe_incomplete(tmp_path, monkeypatch):
    """Only the two pinned arms count: a job whose recorded commit is not its run's is refused."""
    lines, verdict = _verdict(tmp_path, monkeypatch, recorded={3: {"arm_commit": OTHER}})
    assert verdict == "incomplete", lines


def test_a_job_two_seconds_over_the_limit_fails_the_worst_case(tmp_path, monkeypatch):
    """Times are compared exactly: a treatment job of 54 minutes 2 seconds is over the 54-minute limit."""
    slow = lambda rnd, py, part: 54 + 2 / 60 if (rnd, py, part) == ("3", "3.13", "wheel") else 34  # noqa: E731
    lines, verdict = _verdict(tmp_path, monkeypatch, minutes={2: 52, 3: slow})
    assert verdict == "keep two workers", lines


# --- the clean re-run: a round is a new push run, never a re-run attempt ---------------------------------------------


def test_each_run_is_its_own_round_in_creation_order(tmp_path, monkeypatch):
    """A treatment slow only in its first-created run (GitHub lists the newest first) fails over rounds 1 to 3 and in
    round 1 on its own, and passes round 3 on its own."""
    slow = lambda rnd, py, part: 60 if rnd == "1" else 34  # noqa: E731
    lines, verdict = _verdict(tmp_path / "all", monkeypatch, minutes={2: 52, 3: slow})
    assert verdict == "keep two workers", lines
    assert any("slowest treatment job 60.00" in line for line in lines), lines
    lines, verdict = _verdict(tmp_path / "first", monkeypatch, rounds=["1"], minutes={2: 52, 3: slow})
    assert verdict == "keep two workers", lines
    lines, verdict = _verdict(tmp_path / "last", monkeypatch, rounds=["3"], minutes={2: 52, 3: slow})
    assert verdict == "adopt the third worker", lines


def test_a_run_on_another_commit_is_ignored(tmp_path, monkeypatch):
    """A run of the probe workflow on any commit but the two given arms (such as the first probe's arms) is left out:
    not a round, not a gap."""
    lines, verdict = _verdict(tmp_path, monkeypatch, extra_run=OTHER)
    assert verdict == "adopt the third worker", lines
    assert not any(OTHER in line for line in lines), lines


@pytest.mark.parametrize("workers", [2, 3])
def test_a_re_run_attempt_is_a_gap(tmp_path, monkeypatch, workers):
    """A round is a new run: a run on an arm with any attempt but 1 makes its round incomplete."""
    lines, verdict = _verdict(tmp_path, monkeypatch, rerun=workers)
    assert verdict == "incomplete", lines
    assert any("INCOMPLETE r2" in line and "re-run" in line for line in lines), lines


def test_four_runs_on_one_arm_only_the_rounds_asked_for_are_judged(tmp_path, monkeypatch):
    """A fourth treatment run, slow, is round 4: rounds 1 to 3 are judged without it; asking for round 4 as well finds
    no control run for it."""
    slow = lambda rnd, py, part: 60 if rnd == "4" else 34  # noqa: E731
    lines, verdict = _verdict(tmp_path / "three", monkeypatch, minutes={2: 52, 3: slow}, runs_per_arm={3: 4})
    assert verdict == "adopt the third worker", lines
    assert lines[0] == "rounds 1, 2, 3: 24 control and 24 treatment jobs", lines
    rounds = ["1", "2", "3", "4"]
    lines, verdict = _verdict(tmp_path / "four", monkeypatch, rounds, minutes={2: 52, 3: slow}, runs_per_arm={3: 4})
    assert verdict == "incomplete", lines
    assert any(line.startswith("INCOMPLETE r4 ") and "-n 2: no job" in line for line in lines), lines


@pytest.mark.parametrize("workers", [2, 3])
@pytest.mark.parametrize(("status", "attempt"), [("in_progress", 2), ("in_progress", 1), ("queued", 1)])
def test_an_unfinished_run_keeps_its_round_as_a_gap(tmp_path, monkeypatch, workers, status, attempt):
    """The cross-vendor read of 944eb03a (P1): with four completed runs on each arm and the first one now being re-run
    (or still running), that run keeps round 1 as a gap; the later runs never move up into rounds 1 to 3."""
    lines, verdict = _verdict(tmp_path, monkeypatch, runs_per_arm={2: 4, 3: 4}, unfinished=(workers, status, attempt))
    assert verdict == "incomplete", lines
    assert any(line.startswith("INCOMPLETE r1 ") and status in line for line in lines), lines
    assert lines[0] == "rounds 1, 2, 3: 24 control and 24 treatment jobs", lines


def test_a_job_that_started_before_its_run_makes_the_probe_incomplete(tmp_path, monkeypatch):
    """A job listed with a start before its run's start did not run in that run."""
    lines, verdict = _verdict(tmp_path, monkeypatch, early=3)
    assert verdict == "incomplete", lines


@pytest.mark.parametrize(("field", "value"), [("GITHUB_RUN_ATTEMPT", "2"), ("GITHUB_RUN_ID", "1"), ("workers", "2")])
def test_a_job_whose_record_names_another_run_attempt_or_worker_count_is_incomplete(
    tmp_path, monkeypatch, field, value
):
    """Each job's own record must name its run, attempt 1 and its arm's worker count (read from the manifest it ran)."""
    lines, verdict = _verdict(tmp_path, monkeypatch, recorded={3: {field: value}})
    assert verdict == "incomplete", lines


@pytest.mark.parametrize(
    "failed,unidentified,job_only,job_success",
    [
        ({}, (2, 3), (), ()),
        ({2: ["test_named"]}, (3,), (), ()),
        ({3: ["test_named"]}, (2,), (), ()),
        ({}, (), (2, 3), ()),
        ({}, (2,), (), (2,)),
    ],
)
def test_unidentified_failures_make_comparison_incomplete(
    tmp_path, monkeypatch, failed, unidentified, job_only, job_success
):
    lines, verdict = _verdict(
        tmp_path, monkeypatch, failed=failed, unidentified=unidentified, job_only=job_only, job_success=job_success
    )
    assert verdict == "incomplete", lines
    assert any("INCOMPLETE" in line and "3.10/source" in line and "run " in line for line in lines), lines


@pytest.mark.parametrize("names", [["internal error"], ["test_same", "internal error"]])
def test_diagnostic_headings_are_not_test_ids(tmp_path, monkeypatch, names):
    lines, verdict = _verdict(tmp_path, monkeypatch, failed={2: names, 3: names})
    assert verdict == "incomplete", lines
    assert any("INCOMPLETE" in line and "3.10/source" in line for line in lines), lines


@pytest.mark.parametrize(
    "name", ["test_case[red blue]", "TestGroup.test_case", "tests/test_sample.py::test_case[red blue]"]
)
def test_identified_test_failures_still_count_as_new(tmp_path, monkeypatch, name):
    lines, verdict = _verdict(tmp_path, monkeypatch, failed={3: [name]})
    assert verdict == "keep two workers", lines
    assert any(name in line for line in lines), lines
