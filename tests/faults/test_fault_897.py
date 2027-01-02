"""#897: release must not remove a checkout that a lane assign in progress is about to name.

Real Git, a real store and the real lane writers' lock. The stand-in is a thread that does what `lane assign` does
after `git worktree add`: it holds the lock, then saves the lane record that names the new checkout.
"""

import json
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agenttalk import janitor, worktree_release
from agenttalk.store import Store


def git(repo: Path, *args: str) -> str:
    result = subprocess.run([shutil.which("git"), "-C", str(repo), *args], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.fixture
def estate(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    base = tmp_path.resolve()
    repo = base / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "Invented Author")
    git(repo, "config", "user.email", "invented@example.invalid")
    git(repo, "config", "gc.auto", "0")
    (repo / "source.txt").write_bytes(b"original\n")
    (repo / ".gitignore").write_bytes(b".agenttalk/\n.worktrees/\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    remote = base / "remote.git"
    git(repo, "clone", "-q", "--bare", str(repo), str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    scratch = base / "scratch-parent" / "scratch"
    scratch.mkdir(parents=True)
    (base / "temp").mkdir()
    (repo / ".agenttalk").mkdir()
    (repo / ".agenttalk/config.json").write_text(
        json.dumps({"scratch": {"root": str(scratch), "tmp_root": str(base / "temp")}})
    )
    wt = scratch / "done"
    git(repo, "worktree", "add", "-q", "-b", "finished", str(wt))
    return repo, wt, janitor.JanitorConfig.load(repo)


def _name_lane(repo: Path, wt: Path, status: str) -> None:
    state = repo / ".agenttalk/state"
    state.mkdir(exist_ok=True)
    (state / "lanes.json").write_text(json.dumps({"lanes": {"one": {"status": status, "worktree_path": str(wt)}}}))


def test_release_keeps_a_checkout_that_a_lane_assign_in_progress_is_saving(estate, monkeypatch):
    """A lane assign holds the lane writers' lock, has Git register the new checkout, and saves the lane record only
    afterwards. A release of that checkout in the meantime must wait for the lock, see the new active lane and keep
    the folder. Today release takes the lock only when a lane named the checkout at its first look, so it removes
    the new lane's folder while the assign is still running."""
    repo, wt, cfg = estate
    store = Store(repo)
    locked, go_on, events = threading.Event(), threading.Event(), []

    def assign_in_progress():  # the part of `lane assign` after `git worktree add`, under the same lock
        with store.config_lock():
            locked.set()
            go_on.wait(timeout=30)
            _name_lane(repo, wt, "active")
            events.append("lane saved")

    # The assign finishes as soon as release either asks for the lane writers' lock or starts Git's removal, so
    # the result does not depend on how long release's checks take.
    real_lock, real_git = Store._config_lock, worktree_release._read_git

    def lock(self, *args, **kwargs):
        if threading.current_thread() is threading.main_thread():
            go_on.set()
        return real_lock(self, *args, **kwargs)

    def read_git(where, *args, **kwargs):
        if args[:2] == ("worktree", "remove"):
            go_on.set()
        return real_git(where, *args, **kwargs)

    monkeypatch.setattr(Store, "_config_lock", lock)
    monkeypatch.setattr(worktree_release, "_read_git", read_git)
    thread = threading.Thread(target=assign_in_progress)
    thread.start()
    assert locked.wait(timeout=30), "The stand-in assign could not take the lane writers' lock."
    try:
        code, text = worktree_release.release(cfg, wt)
    finally:
        go_on.set()
        thread.join(timeout=30)

    assert events == ["lane saved"], "The stand-in assign did not finish."
    assert wt.exists() and code == 1 and "active lane" in text, (
        "Release removed the work folder of a lane that was being assigned at that moment; the new lane now names a "
        f"folder that is gone (exit {code}): {text}"
    )


def test_release_holds_the_lane_writers_lock_through_the_removal_when_no_lane_was_named(tmp_path):
    """The Codex developer's trial, kept as is apart from its folder (pytest's tmp_path): Git and the eligibility
    checks are stand-ins, release itself chooses the guard and the window."""
    from contextlib import ExitStack, contextmanager
    from types import SimpleNamespace
    from unittest.mock import patch

    root = tmp_path
    (root / ".agenttalk").mkdir()
    cfg = SimpleNamespace(repo=root)
    held = []
    held_at_removal = []

    @contextmanager
    def lock(_store):
        held.append(True)
        try:
            yield
        finally:
            held.pop()

    def remove(*_args):
        held_at_removal.append(bool(held))
        return ""

    with ExitStack() as stack:
        stack.enter_context(patch.object(subprocess, "Popen", side_effect=AssertionError("process start forbidden")))
        stack.enter_context(patch.object(worktree_release, "_identities", return_value={}))
        stack.enter_context(patch.object(worktree_release, "_registered", return_value={root: set()}))
        stack.enter_context(patch.object(worktree_release, "_fresh_default", return_value="main"))
        stack.enter_context(patch.object(worktree_release, "_unchanged"))
        stack.enter_context(patch.object(worktree_release, "_check_worktree", return_value=(0, "head")))
        stack.enter_context(patch.object(worktree_release, "_fence_git_registrations"))
        stack.enter_context(patch.object(worktree_release, "_read_git", side_effect=remove))
        stack.enter_context(patch.object(janitor, "_same_worktree", side_effect=lambda a, b: a == b))
        stack.enter_context(patch.object(worktree_release.RemovalGuard, "_take_claims"))
        stack.enter_context(patch.object(worktree_release.RemovalGuard, "reread"))
        stack.enter_context(patch.object(worktree_release.store_mod.Store, "_config_lock", lock))
        code, output = worktree_release.release(cfg, root / "checkout")
    assert code == 0 and held_at_removal, f"The release did not reach its removal boundary: {output}"
    assert held_at_removal == [True], "A new lane can be registered while its work folder is being removed."
