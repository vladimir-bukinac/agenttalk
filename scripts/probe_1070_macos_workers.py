"""#1070 part 3: the four numbers of the macOS third-worker probe (fork only, never a pull request, nothing upstream).

  python scripts/probe_1070_macos_workers.py --repo OWNER/NAME --dir FOLDER --control SHA --treatment SHA
                                             [--rounds 1 2 3]

The probe runs on push to a new branch under probe/1070-macos-workers/ (one per round and arm), on the control commit
(2 workers) or the treatment commit (3 workers). A round is a new run, never a re-run: each arm's push runs of every
status, in creation order, are its rounds 1, 2, 3, ... Runs on any other commit (such as the first probe's arms) are
left out, not counted as gaps. A run that is not completed, or whose attempt is not 1 (a ``gh run rerun``), is a gap for
its round; it keeps its round, so a later run never moves into its place.
Read-only: it lists the workflow's push runs and attempt 1's jobs with ``gh api`` (GET) and downloads each counted run's
artifacts with ``gh run download`` into its own folder FOLDER/<run id>, which it never deletes. It reads no token and no
environment beyond what ``gh`` does. A job counts only if its run is on one of the two given commits, it ran in that
run's attempt 1, and its own record names that run, attempt 1 and its arm, beside the gate's own pytest check and log;
anything else makes the probe "incomplete", never "no failures". The numbers and their limits were fixed before the
first run (#1070 design, part 3).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import subprocess
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

WORKFLOW = "probe-1070-macos-workers.yml"
LEGS = [(py, part) for py in ("3.10", "3.11", "3.12", "3.13") for part in ("source", "wheel")]
JOB = re.compile(r"^probe \(macos/(3\.\d+)/(source|wheel)\)$")
GATE_STEP = "Run the committed gate"
# Minutes are whole job times, start to end, as GitHub records them; compared exactly, rounded only for display.
SPEED_MEDIAN_MAX, WORST_MAX, UPSTREAM_MEDIAN, CONTROL_BAND, CORES = 39.0, 54.0, 52.0, 0.20, 3
FAILURE = re.compile(r"^_{3,} (.+?) _{3,}$|worker '\w+' crashed while running '([^']+)'")
TEST_ID = re.compile(r"^(?:\S+::.+|(?:Test\w+\.)?test_\w+(?:\[.*\])?)$")


def gh_get(path: str) -> dict:
    result = subprocess.run(["gh", "api", "-X", "GET", path], capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def minutes(start: str | None, end: str | None) -> float | None:
    if not start or not end:
        return None
    parse = lambda text: datetime.fromisoformat(text.replace("Z", "+00:00"))  # noqa: E731
    return (parse(end) - parse(start)).total_seconds() / 60


def evidence(bundle: Path, commit: str, workers: int, run: int, python: str, part: str) -> dict:
    """The job's own record and the gate's pytest check for this leg (``pytest-<part>-py<NN>``), with the failures in
    that check's log. Raises ValueError, saying what is wrong, when any of it is missing or differs."""
    info = json.loads((bundle / "probe-1070" / "machine.json").read_text(encoding="utf-8"))
    keys = ("arm_commit", "workers", "GITHUB_RUN_ID", "GITHUB_RUN_ATTEMPT")
    recorded = tuple(info.get(key) for key in keys)
    if recorded != (commit, str(workers), str(run), "1"):
        raise ValueError(f"records commit, workers, run and attempt {recorded}")
    folder = bundle / "dev-gate-evidence"
    record = json.loads((folder / "dev-gate-evidence.json").read_text(encoding="utf-8"))
    check_id = f"pytest-{part}-py{python.replace('.', '')}"
    checks = [c for c in record.get("checks", []) if isinstance(c, dict) and c.get("id") == check_id]
    if len(checks) != 1:
        raise ValueError(f"the evidence has {len(checks)} checks named {check_id}")
    check, log = checks[0], checks[0].get("log") or {}
    if not isinstance(check.get("duration_ms"), int) or not isinstance(check.get("status"), str):
        raise ValueError(f"{check_id} has no duration or status")
    if log.get("artifact_path") != f"logs/{check_id}.log":
        raise ValueError(f"{check_id} names no log of its own")
    raw = (folder / log["artifact_path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != log.get("sha256"):
        raise ValueError(f"{check_id}'s log does not match its recorded sha256")
    lines = raw.decode("utf-8", errors="replace").splitlines()
    names = {m.group(1) or m.group(2) for line in lines if (m := FAILURE.search(line))}
    failed = {name for name in names if TEST_ID.fullmatch(name)}
    unidentified = any(not TEST_ID.fullmatch(name) for name in names)
    return {
        "cpu_count": info.get("cpu_count"),
        "hw_ncpu": info.get("hw.ncpu"),
        "pytest_status": check["status"],
        "pytest_min": check["duration_ms"] / 60000,
        "failed": sorted(failed),
        "unidentified_failure": unidentified,
    }


def collect(repo: str, folder: Path, control: str, treatment: str) -> list[dict]:
    arms, rows = {control: 2, treatment: 3}, []
    listed = gh_get(f"repos/{repo}/actions/workflows/{WORKFLOW}/runs?event=push&per_page=100")  # every status
    counted = [run for run in listed["workflow_runs"] if run["head_sha"] in arms]  # any other commit: left out
    for commit in arms:
        ordered = sorted((r for r in counted if r["head_sha"] == commit), key=lambda r: (r["created_at"], r["id"]))
        for number, run in enumerate(ordered, start=1):
            rnd, base = str(number), f"repos/{repo}/actions/runs/{run['id']}/attempts/1"
            # Not finished, or re-run (its artifacts are the latest attempt's): a gap that keeps its round.
            unusable = run.get("status") != "completed" or run["run_attempt"] != 1
            target = folder / str(run["id"])  # one folder per run; attempt 1's artifacts never change
            if not unusable and not target.exists():
                subprocess.run(["gh", "run", "download", str(run["id"]), "-R", repo, "-D", str(target)], check=True)
            began = gh_get(base)["run_started_at"]
            for job in gh_get(f"{base}/jobs?per_page=100")["jobs"]:
                match = JOB.match(job["name"])
                if not match:
                    continue
                python, part = match.groups()
                gate = next((s for s in job.get("steps", []) if s.get("name") == GATE_STEP), {})
                row = {
                    "run": run["id"],
                    "round": rnd,
                    "workers": arms.get(commit),
                    "commit": commit,
                    "python": python,
                    "part": part,
                    "conclusion": job["conclusion"],
                    "job_min": minutes(job["started_at"], job["completed_at"]),
                    "gate_min": minutes(gate.get("started_at"), gate.get("completed_at")),
                    "problem": None,
                }
                try:
                    if unusable:
                        raise ValueError(
                            f"run {run.get('status')} at attempt {run['run_attempt']}: a round is one completed run's "
                            "attempt 1, never a re-run"
                        )
                    gap = minutes(began, job["started_at"])
                    if job.get("run_attempt") != 1 or (gap is not None and gap < 0):
                        raise ValueError("did not run in this run's attempt 1")
                    bundle = target / f"probe-1070-a1-macos-{python}-{part}"
                    row.update(evidence(bundle, commit, arms[commit], run["id"], python, part))
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                ) as error:  # unreadable is missing, never "no failures"
                    row["problem"] = f"{type(error).__name__}: {error}"
                rows.append(row)
    return rows


def decide(rows: list[dict], rounds: list[str]) -> tuple[list[str], str]:
    rows = [r for r in rows if r["round"] in rounds]
    key = lambda r: (r["round"], r["python"], r["part"])  # noqa: E731
    arms = {w: {key(r): r for r in rows if r["workers"] == w} for w in (2, 3)}
    legs = {(rnd, py, part) for rnd in rounds for py, part in LEGS}
    seen = Counter((r["workers"], *key(r)) for r in rows if r["workers"])
    gaps = [f"r{k[0]} {k[1]}/{k[2]} -n {w}: no job" for w in (2, 3) for k in sorted(legs - set(arms[w]))]
    gaps += [f"r{k[1]} {k[2]}/{k[3]} -n {k[0]}: {n} jobs" for k, n in sorted(seen.items()) if n > 1]
    gaps += [
        f"r{r['round']} {r['python']}/{r['part']} run {r['run']}: {r['problem'] or 'no job times'}"
        for r in rows
        if r["problem"] or r["job_min"] is None
    ]
    gaps += [
        f"r{r['round']} {r['python']}/{r['part']} run {r['run']}: failure has no identifiable test"
        for r in rows
        if not r["problem"]
        and (r["pytest_status"] != "pass" or r["conclusion"] != "success")
        and (r["unidentified_failure"] or not r["failed"])
    ]
    lines = [f"rounds {', '.join(rounds)}: {len(arms[2])} control and {len(arms[3])} treatment jobs"]
    if gaps:
        return [*lines, *(f"INCOMPLETE {gap}" for gap in sorted(gaps))], "incomplete"
    treat = [r["job_min"] for r in arms[3].values()]
    control = statistics.median(r["job_min"] for r in arms[2].values())
    new = {}
    for k, r in arms[3].items():
        extra = sorted(set(r["failed"]) - set(arms[2][k]["failed"]))
        if not extra and r["conclusion"] != "success" and arms[2][k]["conclusion"] == "success":
            extra = ["the job did not succeed and its control did"]  # a time-out or a crashed run counts too
        if extra:
            new[k] = extra
    sound_median = abs(control - UPSTREAM_MEDIAN) <= CONTROL_BAND * UPSTREAM_MEDIAN
    sound_cores = all(r["cpu_count"] == CORES and r["hw_ncpu"] == str(CORES) for r in rows)
    cores = sorted({(r["cpu_count"], r["hw_ncpu"]) for r in rows}, key=str)
    news = "; ".join(f"r{k[0]} {k[1]}/{k[2]}: {', '.join(v)}" for k, v in sorted(new.items()))
    checks = [
        (
            statistics.median(treat) <= SPEED_MEDIAN_MAX,
            f"1 speed: treatment median {statistics.median(treat):.2f} min (at most {SPEED_MEDIAN_MAX})",
        ),
        (max(treat) <= WORST_MAX, f"2 worst case: slowest treatment job {max(treat):.2f} min (at most {WORST_MAX})"),
        (not new, f"3 no new failures: {news or 'none'}"),
    ]
    sound = (
        sound_median and sound_cores,
        f"4 sound control: control median {control:.2f} min (within 20% of {UPSTREAM_MEDIAN}: {sound_median}); "
        f"cores seen {cores} (all {CORES}: {sound_cores})",
    )
    lines += [("PASS " if ok else "FAIL ") + text for ok, text in [*checks, sound]]
    if not sound[0]:
        return lines, "void: run the probe once more (a second void probe ends it)"
    return lines, "adopt the third worker" if all(ok for ok, _ in checks) else "keep two workers"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", required=True, help="the fork, OWNER/NAME")
    parser.add_argument("--dir", type=Path, required=True, help="where the runs' artifacts are downloaded")
    parser.add_argument("--control", required=True, help="the control commit's full SHA (2 workers)")
    parser.add_argument("--treatment", required=True, help="the treatment commit's full SHA (3 workers)")
    parser.add_argument("--rounds", nargs="+", default=["1", "2", "3"], help="rounds (each arm's runs, in order)")
    args = parser.parse_args(argv)
    if not all(re.fullmatch(r"[0-9a-f]{40}", sha) for sha in (args.control, args.treatment)):
        parser.error("--control and --treatment take full 40-character commit SHAs")
    rows = collect(args.repo, args.dir, args.control, args.treatment)
    for r in sorted(rows, key=lambda r: (str(r["round"]), str(r["workers"]), r["python"], r["part"])):
        print(json.dumps({k: round(v, 2) if isinstance(v, float) else v for k, v in r.items()}, sort_keys=True))
    lines, verdict = decide(rows, args.rounds)
    print("\n".join([*lines, "verdict: " + verdict]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
