"""#897: `janitor --release` holds the lane writers' lock over its last look and the removal whenever the store exists.

Before, release took that lock only when a lane named the checkout at its first look. A lane being assigned at that
moment (the assign holds the lock, Git registers the new checkout, and only then is the lane record saved) could then
lose its folder. Real Git, a real store and the real lock, except where a test says it uses stand-ins.
"""

import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

from agenttalk import janitor, lane_occupancy, worktree_release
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


def _name_lane(repo: Path, wt: Path, status: str, lane_id: str = "one") -> None:
    state = repo / ".agenttalk/state"
    state.mkdir(exist_ok=True)
    (state / "lanes.json").write_text(json.dumps({"lanes": {lane_id: {"status": status, "worktree_path": str(wt)}}}))


def _registered(repo: Path, wt: Path) -> bool:
    listing = git(repo, "worktree", "list", "--porcelain")
    return any(Path(line[len("worktree ") :]) == wt for line in listing.splitlines() if line.startswith("worktree "))


# The trial (branch faults/1423-trials), taken over as it was.


def test_release_keeps_a_checkout_that_a_lane_assign_in_progress_is_saving(estate, monkeypatch):
    """A lane assign holds the lane writers' lock, has Git register the new checkout, and saves the lane record only
    afterwards. A release of that checkout in the meantime must wait for the lock, see the new active lane and keep
    the folder. Before #897 release took the lock only when a lane named the checkout at its first look, so it removed
    the new lane's folder while the assign was still running."""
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


# What the maintainers asked the tests to show besides the trial.


def test_a_lane_command_that_runs_during_a_release_waits_and_then_works(estate, monkeypatch):
    """(a) No lane names the checkout. A lane writer that arrives while Git removes it waits for the removal, then saves
    its own record as usual. It stands in for any lane command: every one of them takes this lock to save."""
    repo, wt, cfg = estate
    store, real_git, events = Store(repo), worktree_release._read_git, []
    other = wt.parent / "other"

    def lane_writer():
        with store.config_lock():
            _name_lane(repo, other, "active", lane_id="two")
            events.append("saved")

    thread = threading.Thread(target=lane_writer)

    def read_git(where, *args, **kwargs):
        removing = args[:2] == ("worktree", "remove")
        if removing:
            thread.start()
            thread.join(timeout=2.0)  # long enough for a writer that is not held back to save first
        result = real_git(where, *args, **kwargs)
        if removing:
            events.append("removed")
        return result

    monkeypatch.setattr(worktree_release, "_read_git", read_git)

    code, text = worktree_release.release(cfg, wt)
    thread.join(timeout=30)

    assert code == 0 and "REMOVED" in text, text
    assert events == ["removed", "saved"], f"The lane writer did not wait for the removal: {events}"
    lanes = json.loads((repo / ".agenttalk/state/lanes.json").read_text())["lanes"]
    assert lanes["two"]["worktree_path"] == str(other), "The lane writer's save did not go through after the wait."
    assert not wt.exists()


def test_a_release_in_a_project_without_a_message_store_still_works(estate, monkeypatch):
    """(b) With no `.agenttalk` folder there are no lane writers: release takes no lock, creates no store, and removes
    the checkout as before."""
    repo, wt, cfg = estate
    shutil.rmtree(repo / ".agenttalk")  # the configuration was read already; the store is gone
    real_lock, asked = Store._config_lock, []

    def lock(self, *args, **kwargs):
        asked.append(True)
        return real_lock(self, *args, **kwargs)

    monkeypatch.setattr(Store, "_config_lock", lock)

    code, text = worktree_release.release(cfg, wt)

    assert code == 0 and text == f"REMOVED {wt}: branch and commits kept", text
    assert not wt.exists() and not _registered(repo, wt)
    assert asked == [], "Release asked for the lane writers' lock in a project without a store."
    assert not (repo / ".agenttalk").exists(), "Release created a store folder."
    assert git(repo, "rev-parse", "--verify", "refs/heads/finished")  # the branch is kept


def test_a_release_that_cannot_get_the_lock_says_so_and_removes_nothing(estate, monkeypatch):
    """(c) Another writer holds the lane writers' lock for the whole release. Release gives up at its wait (shortened
    here from 10 seconds), says which lock, and leaves the checkout, its registration and its branch. Once the other
    writer is done, the same release works."""
    repo, wt, cfg = estate
    store, held, done = Store(repo), threading.Event(), threading.Event()

    def other_writer():
        with store.config_lock():
            held.set()
            done.wait(timeout=30)

    real_lock = Store._config_lock

    def short_wait(self, *args, **kwargs):
        if threading.current_thread() is threading.main_thread():
            kwargs["timeout"] = 0.5
        return real_lock(self, *args, **kwargs)

    monkeypatch.setattr(Store, "_config_lock", short_wait)
    thread = threading.Thread(target=other_writer)
    thread.start()
    assert held.wait(timeout=30), "The other writer could not take the lock."
    try:
        code, text = worktree_release.release(cfg, wt)
    finally:
        done.set()
        thread.join(timeout=30)

    assert code == 1 and text.startswith(f"KEPT {wt}: ") and "lock" in text, text
    assert (wt / "source.txt").exists() and _registered(repo, wt), "Release removed the checkout without the lock."

    code, text = worktree_release.release(cfg, wt)
    assert code == 0 and "REMOVED" in text, text
    assert not wt.exists()


def test_a_real_lane_assign_keeps_its_new_checkout_from_a_release_in_a_second_thread(tmp_path, monkeypatch):
    """The plan's test 7: a real `lane assign`. Right after Git has registered the new checkout, while the assign still
    holds the lane writers' lock, a release of that checkout starts in a second thread. As in the first test, the
    assign goes on and saves the lane the moment the release asks for that lock (or, before #897, starts Git's
    removal). Release keeps the checkout whatever the timing: it waits for the lock and then sees the active lane. On a
    slow computer the save can outlast release's 10-second wait; release then gives up and keeps the checkout as well,
    and once the lane is saved a second release sees the active lane. This test is not the red-first proof."""
    from test_lanes import _branch, _repo, _run_raw

    from agenttalk import cli, lanes

    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    base_dir = tmp_path.resolve()
    repo = base_dir / "repo"
    repo.mkdir()
    repo, base = _repo(repo)
    remote = base_dir / "remote.git"
    git(repo, "clone", "-q", "--bare", str(repo), str(remote))
    git(repo, "remote", "add", "origin", str(remote))
    scratch = base_dir / "scratch-parent" / "scratch"
    scratch.mkdir(parents=True)
    (base_dir / "temp").mkdir()
    config = repo / ".agenttalk/config.json"
    settings = json.loads(config.read_text(encoding="utf-8"))
    settings["scratch"] = {"root": str(scratch), "tmp_root": str(base_dir / "temp")}
    config.write_text(json.dumps(settings), encoding="utf-8")
    cfg = janitor.JanitorConfig.load(repo)

    real_write, real_lock, real_git = cli._git_write, Store._config_lock, worktree_release._read_git
    started, results, asked = [], [], threading.Event()

    def lock(self, *args, **kwargs):
        if threading.current_thread() is not threading.main_thread():  # the release asks for the lane writers' lock
            asked.set()
        return real_lock(self, *args, **kwargs)

    def read_git(where, *args, **kwargs):
        if args[:2] == ("worktree", "remove"):  # the code before #897 removes without asking for the lock
            asked.set()
        return real_git(where, *args, **kwargs)

    def git_write(root, argv, **kwargs):
        answer = real_write(root, argv, **kwargs)
        if argv[:2] == ["worktree", "add"] and not started:
            checkout = Path(argv[5])
            release = threading.Thread(target=lambda: results.append(worktree_release.release(cfg, checkout)))
            started.append((release, checkout))
            release.start()
            asked.wait(timeout=60)  # the assign still holds the lock here; then it goes on and saves the lane
        return answer

    monkeypatch.setattr(cli, "_git_write", git_write)
    monkeypatch.setattr(Store, "_config_lock", lock)
    monkeypatch.setattr(worktree_release, "_read_git", read_git)

    code = _run_raw(
        ["lane", "assign", "--id", "new", "--from", "lead", "--assignee", "dev", "--domain", "core", "--base", base,
         "--target", _branch(repo), "--path", "src/core", "--worktrees-root", str(repo / ".worktrees")],
        repo,
    )  # fmt: skip

    assert started, "The assign did not run `git worktree add`."
    release, checkout = started[0]
    release.join(timeout=60)
    assert not release.is_alive(), "The release did not finish."
    [(rc, text)] = results
    assert asked.is_set(), "The release neither asked for the lane writers' lock nor started Git's removal."
    if rc == 1 and "active lane" not in text:  # the save outlasted release's 10-second wait
        limit = rf"KEPT {re.escape(str(checkout))}: could not acquire the .+ (within 10s|after waiting [0-9.]+ s)"
        assert re.fullmatch(limit, text), f"The first answer was not a keep for the lock's time limit: {text}"
        assert checkout.exists() and _registered(repo, checkout), f"Release gave up but removed the checkout: {text}"
        assert Path(lanes.load_lanes(Store(repo))["lanes"]["new"]["worktree_path"]) == checkout
        rc, text = worktree_release.release(cfg, checkout)  # the lane is saved now
    assert rc == 1 and text.startswith(f"KEPT {checkout}: ") and "active lane" in text, (
        f"Release did not keep the checkout that a lane assign was making (exit {rc}): {text}; the assign ended with "
        f"exit {code}"
    )
    assert code == 0, "The lane assign failed."
    assert (checkout / "src/core/a.py").exists() and _registered(repo, checkout)
    assert Path(lanes.load_lanes(Store(repo))["lanes"]["new"]["worktree_path"]) == checkout


# The other case the issue names, and the cost it keeps small.


@pytest.mark.parametrize("status", ["delivered", "abandoned"])
def test_a_finished_lane_with_a_running_session_named_only_at_the_last_look_keeps_the_checkout(
    estate, monkeypatch, status
):
    """No lane names the checkout at the first look. Just before the last look, a finished lane that names it appears,
    and a session holds that lane. Release refuses, keeps the folder, and releases it once the session has ended."""
    repo, wt, cfg = estate
    store, real_check, checks, session = Store(repo), worktree_release._check_worktree, [], []

    def check(*args, **kwargs):
        result = real_check(*args, **kwargs)
        checks.append(True)
        if len(checks) == 2:  # the check inside the guard, just before the last look
            _name_lane(repo, wt, status)
            lane_occupancy.hold(store, "one")
            session.append(True)
        return result

    monkeypatch.setattr(worktree_release, "_check_worktree", check)
    try:
        code, text = worktree_release.release(cfg, wt)
    finally:
        if session:
            lane_occupancy._close(lane_occupancy._HELD.pop("one"))

    assert session and code == 1 and lane_occupancy.refusal("one", lane_occupancy.IN_USE) in text, text
    assert (wt / "source.txt").exists()
    monkeypatch.setattr(worktree_release, "_check_worktree", real_check)
    code, text = worktree_release.release(cfg, wt)  # the session ended
    assert code == 0 and "REMOVED" in text, text
    assert not wt.exists()


def test_the_lock_is_free_while_release_checks_every_file(estate, monkeypatch):
    """The checks that hash every file run before the lock, so lane writers are kept waiting only for the removal. The
    lock is tried at the start of the whole check and again at the start of the part that hashes the tracked files,
    which the whole check calls: a lock around either one is seen."""
    repo, wt, cfg = estate
    store, free, calls = Store(repo), [], []

    def try_the_lock(where):
        try:
            with store.config_lock(timeout=0.2):
                free.append((where, True))
        except TimeoutError:
            free.append((where, False))

    def watched(name):
        real = getattr(worktree_release, name)

        def check(*args, **kwargs):
            calls.append(name)
            thread = threading.Thread(target=try_the_lock, args=(name,))
            thread.start()
            thread.join(timeout=30)
            assert not thread.is_alive(), f"The lock probe before {name} did not finish in 30 seconds."
            return real(*args, **kwargs)

        monkeypatch.setattr(worktree_release, name, check)

    watched("_check_worktree")
    watched("_check_tracked_content")

    code, text = worktree_release.release(cfg, wt)

    assert code == 0 and "REMOVED" in text, text
    assert set(calls) == {"_check_worktree", "_check_tracked_content"}, calls
    assert [where for where, _ in free] == calls, f"Not one lock probe result for every call: {free} for {calls}"
    assert all(ok for _, ok in free), f"The lock was held during a full check: {free}"
