"""Windows length diagnostics retain holds and avoid leaking Git output."""

import errno
import json
import os
import subprocess
from pathlib import Path

import pytest

from agenttalk import cli, lanes
from agenttalk.store import Store
from test_lanes import _assign_worktree, _commit, _ev, _lane, _repo, _run_raw

SECRET = "private-982-secret"
EXPECTED = "The path is too long for this Windows setting."


def _winerror(code):
    error = OSError(errno.EINVAL, SECRET)
    error.winerror = code
    return error


def _cleanup_failure():
    error = OSError("could not clean failed publication")
    error.__cause__ = _winerror(206)
    return error


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
def test_cleanup_failure_is_not_classified_as_length_error():
    assert cli._windows_length_diagnostic(error=_cleanup_failure()) is None


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
def test_init_reports_cleanup_failure(tmp_path, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise _cleanup_failure()

    monkeypatch.setattr(Store, "init", fail)
    assert cli.main(["--root", str(tmp_path), "init", "--agents", "dev", "--no-packs"]) == 2
    output = capsys.readouterr().err
    assert "could not clean failed publication" in output
    assert EXPECTED not in output


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
def test_prepared_write_reports_cleanup_failure(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    lane = _assign_worktree(root, base, "cleanup")
    _commit(Path(lane["worktree_path"]), "src/core/a.py", "base\nwork\n")
    capsys.readouterr()

    def fail(*args, **kwargs):
        raise _cleanup_failure()

    monkeypatch.setattr(lanes, "write_prepared_delivery_artifact", fail)
    assert _run_raw(["lane", "deliver", "--id", "cleanup", "--from", "dev"], root) == 2
    output = capsys.readouterr().err
    assert "could not clean failed publication" in output
    assert EXPECTED not in output


def _host_length_error(error):
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, OSError) and (
            getattr(error, "winerror", None) == 206 or error.errno == errno.ENAMETOOLONG
        ):
            return True
        error = error.__cause__
    return False


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
def test_length_classifier_confirmed_and_unrelated_errors():
    classify = getattr(cli, "_windows_length_diagnostic", lambda **kwargs: None)
    long = _winerror(206)
    wrapped = RuntimeError("wrapper")
    wrapped.__cause__ = long
    for exc in (long, OSError(errno.ENAMETOOLONG, SECRET), wrapped):
        msg = classify(error=exc)
        assert msg and EXPECTED in msg and SECRET not in msg
    for exc in (_winerror(5), FileNotFoundError(SECRET), OSError(errno.EACCES, SECRET)):
        assert classify(error=exc) is None
    for line in (f"fatal: {SECRET}: Filename too long", f"error: {SECRET}: File name too long"):
        msg = classify(git_stderr=line)
        assert msg and EXPECTED in msg and SECRET not in msg
    assert classify(git_stderr=f"fatal: {SECRET}: permission denied") is None


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
@pytest.mark.parametrize("operation", ["check", "check-json", "deliver"])
def test_lane_diff_length_holds_without_leaking(tmp_path, monkeypatch, capsys, operation):
    root, base = _repo(tmp_path)
    lane = _assign_worktree(root, base, "length")
    wt = Path(lane["worktree_path"])
    _commit(wt, "src/core/a.py", "base\nchange\n")
    before = lanes.load_lanes(Store(root))["lanes"]["length"]
    capsys.readouterr()
    real = subprocess.run

    def fail_diff(argv, *args, **kwargs):
        if "diff" in argv and "--name-status" in argv:
            return subprocess.CompletedProcess(argv, 128, "", f"fatal: {SECRET}: Filename too long\n")
        return real(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", fail_diff)
    args = (
        ["lane", "deliver", "--id", "length", "--from", "dev"]
        if operation == "deliver"
        else ["lane", "check", "--id", "length"]
    )
    if operation == "check-json":
        args.append("--json")
    assert _run_raw(args, root) == 3
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert EXPECTED in output and SECRET not in output and str(root) not in output
    if operation == "check-json":
        payload = json.loads(captured.out)
        assert any(h["code"] == "diff_unavailable" for h in payload["holds"])
    assert lanes.load_lanes(Store(root))["lanes"]["length"] == before
    assert wt.exists()
    folder = Store(root).dir / "lane-deliveries"
    assert not folder.exists() or not list(folder.glob("*.json"))


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
def test_init_length_error_is_sanitized(tmp_path, monkeypatch, capsys):
    def fail(*args, **kwargs):
        raise _winerror(206)

    monkeypatch.setattr(Store, "init", fail)
    assert cli.main(["--root", str(tmp_path), "init", "--agents", "dev", "--no-packs"]) == 2
    output = capsys.readouterr().err
    assert EXPECTED in output and SECRET not in output and str(tmp_path) not in output


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
def test_prepared_write_length_error_is_sanitized(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    lane = _assign_worktree(root, base, "prepared")
    wt = Path(lane["worktree_path"])
    _commit(wt, "src/core/a.py", "base\nwork\n")
    capsys.readouterr()

    def fail(*args, **kwargs):
        raise _winerror(206)

    monkeypatch.setattr(lanes, "write_prepared_delivery_artifact", fail)
    assert _run_raw(["lane", "deliver", "--id", "prepared", "--from", "dev"], root) == 2
    output = capsys.readouterr().err
    assert EXPECTED in output and SECRET not in output and str(root) not in output
    assert wt.exists() and lanes.load_lanes(Store(root))["lanes"]["prepared"]["status"] == lanes.STATUS_ACTIVE


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
@pytest.mark.parametrize("kind", ["missing-git", "other-git"])
def test_other_diff_failures_stay_generic(tmp_path, monkeypatch, kind):
    def fail(argv, *args, **kwargs):
        if kind == "missing-git":
            raise FileNotFoundError("git missing")
        return subprocess.CompletedProcess(argv, 128, "", f"fatal: {SECRET}: permission denied")

    monkeypatch.setattr(subprocess, "run", fail)
    result = cli._lane_diff(tmp_path, "a" * 40, "b" * 40)
    assert result == {"error": "unavailable", "paths": []}
    verdict = _ev(_lane(), result, {})
    details = " ".join(hold["detail"] for hold in verdict["holds"])
    assert "git unavailable" in details and SECRET not in details


@pytest.mark.skipif(os.name != "nt", reason="Windows diagnostic only")
@pytest.mark.parametrize("error", [PermissionError(errno.EACCES, "access denied"), FileNotFoundError("missing parent")])
def test_init_unrelated_io_remains_generic(tmp_path, monkeypatch, capsys, error):
    def fail(*args, **kwargs):
        raise error

    monkeypatch.setattr(Store, "init", fail)
    assert cli.main(["--root", str(tmp_path), "init", "--agents", "dev", "--no-packs"]) == 2
    output = capsys.readouterr().err
    assert EXPECTED not in output and str(error) in output


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path capability probe")
def test_real_init_long_path_when_error_is_confirmed(tmp_path, capsys):
    # Try two equally long fresh roots: one to inspect the actual exception,
    # one to exercise the CLI. Never change machine or Git configuration.
    prefix = tmp_path / "real-init"
    prefix.mkdir()
    target = 275
    suffix_len = target - len(str(prefix)) - 1
    if not 2 <= suffix_len <= 240:
        pytest.skip(f"scratch prefix length {len(str(prefix))} cannot reach {target} with one component")
    first = prefix / ("a" * suffix_len)
    second = prefix / ("b" * suffix_len)
    assert len(str(first)) == len(str(second)) == target
    observed = "completed"
    try:
        Store(first).init(["dev"])
    except (OSError, ValueError) as exc:
        observed = (
            f"{type(exc).__name__}, errno={getattr(exc, 'errno', None)}, winerror={getattr(exc, 'winerror', None)}"
        )
        if _host_length_error(exc):
            assert cli.main(["--root", str(second), "init", "--agents", "dev", "--no-packs"]) == 2
            output = capsys.readouterr().err
            assert EXPECTED in output and str(second) not in output
            return
    pytest.skip(f"root length {target}: no confirmed length signal; observed {observed}")


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path capability probe")
def test_real_long_lane_diff_when_host_reaches_git_limit(tmp_path, capsys):
    prefix = tmp_path / "real-lane"
    prefix.mkdir()
    target = 176
    suffix_len = target - len(str(prefix)) - 1
    if not 2 <= suffix_len <= 240:
        pytest.skip(f"scratch prefix length {len(str(prefix))} cannot reach root length {target}")
    root = prefix / ("r" * suffix_len)
    root.mkdir()
    assert len(str(root)) == target
    try:
        root, base = _repo(root)
        row = _assign_worktree(root, base, "real-length")
        checkout = Path(row["worktree_path"])
        head = _commit(checkout, "src/core/a.py", "base\nwork\n")
    except AssertionError:
        captured = capsys.readouterr()
        if "$GIT_DIR' too big" in captured.err:
            pytest.skip(f"root length {target}: Git worktree add reports GIT_DIR too big")
        raise
    probe = subprocess.run(
        ["git", "-C", str(root), "diff", "--name-status", "-z", "-M", "-C", f"{base}..{head}"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=15,
        check=False,
    )
    is_length = any(
        line.strip().lower().endswith((": filename too long", ": file name too long"))
        for line in probe.stderr.splitlines()
    )
    if probe.returncode == 0 or not is_length:
        pytest.skip(f"root {target}, checkout {len(str(checkout))}: Git diff exit {probe.returncode}; no length signal")
    capsys.readouterr()
    for args in (
        ["lane", "check", "--id", "real-length"],
        ["lane", "check", "--id", "real-length", "--json"],
        ["lane", "deliver", "--id", "real-length", "--from", "dev"],
    ):
        assert _run_raw(args, root) == 3
        captured = capsys.readouterr()
        assert EXPECTED in captured.out + captured.err
        if "--json" in args:
            assert any(h["code"] == "diff_unavailable" for h in json.loads(captured.out)["holds"])
    assert checkout.exists() and lanes.load_lanes(Store(root))["lanes"]["real-length"]["status"] == lanes.STATUS_ACTIVE
    deliveries = Store(root).dir / "lane-deliveries"
    assert not deliveries.exists() or not list(deliveries.glob("*.json"))


@pytest.mark.skipif(os.name != "nt", reason="Windows long-path capability probe")
def test_real_prepared_write_when_host_reports_length(tmp_path, capsys):
    prefix = tmp_path / "real-write"
    prefix.mkdir()
    target = 160
    suffix_len = target - len(str(prefix)) - 1
    if not 2 <= suffix_len <= 240:
        pytest.skip(f"scratch prefix length {len(str(prefix))} cannot reach root length {target}")
    root = prefix / ("w" * suffix_len)
    root.mkdir()
    root, base = _repo(root)
    row = _assign_worktree(root, base, "write-length")
    checkout = Path(row["worktree_path"])
    _commit(checkout, "src/core/a.py", "base\nwork\n")
    capsys.readouterr()
    code = _run_raw(["lane", "deliver", "--id", "write-length", "--from", "dev"], root)
    captured = capsys.readouterr()
    output = captured.out + captured.err
    confirmed = EXPECTED in output or "[WinError 206]" in output or "[Errno 36]" in output
    if code == 2 and confirmed:
        assert EXPECTED in output and str(root) not in output
        assert (
            checkout.exists()
            and lanes.load_lanes(Store(root))["lanes"]["write-length"]["status"] == lanes.STATUS_ACTIVE
        )
        return
    pytest.skip(f"root {target}, checkout {len(str(checkout))}: delivery exit {code}; no length signal")
