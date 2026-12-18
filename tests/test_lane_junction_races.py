"""#790 and #893: a link or junction where a lane folder is expected is never followed.

#790: the removal guard every checkout removal ends in (`_git_write`'s `worktree remove` branch) refuses a target that
is itself a link or junction, and looks again just before Git runs that the folder is still the one it checked. Other
Windows reparse points (a cloud-storage placeholder, for example) are ordinary folders there.
#893: creating the worktrees root refuses a link that appeared or a folder that changed after its check.

Every test uses real Git in throwaway folders; a link is a junction on Windows and a symbolic link elsewhere.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from agenttalk import cli
from agenttalk import lanes as lane_mod
from agenttalk.store import Store

LINK_REFUSED = "is a link or junction, so it was not followed and nothing was removed"
CHANGED_REFUSED = "changed while it was being checked"


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout


def _repo(tmp_path, name="repo"):
    repo = tmp_path / name
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.email", "t@example.invalid")
    _git(repo, "config", "user.name", "t")
    (repo / ".gitignore").write_text(".agenttalk/\n.worktrees/\n", encoding="utf-8")
    (repo / "a.txt").write_text("base\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / ".worktrees").mkdir()
    return repo


def _checkout(repo, name):
    path = repo / ".worktrees" / name
    _git(repo, "worktree", "add", "-q", "-b", f"lane/{name}", str(path))
    return path


def _registered(repo):
    lines = _git(repo, "worktree", "list", "--porcelain").splitlines()
    paths = [line[len("worktree ") :] for line in lines if line.startswith("worktree ")]
    return [os.path.normcase(os.path.realpath(path)) for path in paths]


def _is_registered(repo, path):
    return os.path.normcase(os.path.realpath(path)) in _registered(repo)


def _link(link, target):
    """A folder link at `link` pointing at `target`: a junction on Windows (no special right needed), else a symlink."""
    if os.name == "nt":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)
    assert os.path.lexists(link) and lane_mod._is_link(str(link))


def _remove(root, target):
    return cli._git_write(str(root), ["worktree", "remove", "--", str(target)])


# --- #790: the removal guard ------------------------------------------------------------------------------------------


def test_the_removal_guard_refuses_a_link_at_the_target_and_keeps_the_other_checkout(tmp_path):
    repo = _repo(tmp_path)
    other = _checkout(repo, "other-lane")
    planned = repo / ".worktrees" / "planned"
    _link(planned, other)
    rc, _out, err = _remove(repo, planned)
    assert rc == 1 and LINK_REFUSED in err
    assert other.is_dir() and (other / "a.txt").is_file() and _is_registered(repo, other)
    assert os.path.lexists(planned)  # the link itself is left for the person to look at


def test_a_link_made_after_the_use_check_does_not_let_the_removal_delete_a_used_checkout(tmp_path):
    repo = _repo(tmp_path)
    store = Store(repo)
    store.init(["lead", "dev"])
    busy = _checkout(repo, "busy-lane")
    requests = store.dir / "state" / "launch-requests"
    requests.mkdir(parents=True, exist_ok=True)
    (requests / "r1.json").write_text(
        json.dumps({"request_id": "r1", "state": "launched", "lane_id": "busy-lane", "workspace_path": str(busy)}),
        encoding="utf-8",
    )
    gone = repo / ".worktrees" / "gone-lane"
    assert cli._lane_worktree_launch_use(store, {"lane_id": "gone-lane", "worktree_path": str(gone)}) is None
    _link(gone, busy)  # the window between the use check ("not in use": the folder is absent) and the removal
    rc, _out, err = _remove(repo, gone)
    assert rc == 1 and LINK_REFUSED in err
    assert busy.is_dir() and _is_registered(repo, busy)


def test_absent_removal_target_replaced_by_link_before_git_is_not_followed(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    other = _checkout(repo, "other")
    planned = repo / ".worktrees" / "planned"
    present = cli._lane_entry_present

    def appear_after_check(path):
        result = present(path)
        if path == planned and not result:
            _link(planned, other)
        return result

    monkeypatch.setattr(cli, "_lane_entry_present", appear_after_check)
    rc, _, _ = _remove(repo, planned)
    assert rc == 1
    assert other.is_dir() and _is_registered(repo, other)


def test_a_folder_replaced_between_the_checks_and_git_is_not_removed(tmp_path, monkeypatch):
    repo = _repo(tmp_path)
    checked = _checkout(repo, "checked-lane")
    original = checked.with_name("checked-lane.original")
    real_hazard = cli._lane_checkout_hazard

    def hazard_then_swap(path):  # after the first checks, a different real folder (not a link) takes the place
        result = real_hazard(path)
        copy = checked.with_name("checked-lane.copy")
        shutil.copytree(checked, copy)
        os.rename(checked, original)
        os.rename(copy, checked)
        return result

    monkeypatch.setattr(cli, "_lane_checkout_hazard", hazard_then_swap)
    rc, _out, err = _remove(repo, checked)
    assert rc == 1 and CHANGED_REFUSED in err
    assert checked.is_dir() and (checked / "a.txt").is_file()  # the folder moved in is not removed
    assert original.is_dir() and (original / "a.txt").is_file()


def test_a_checkout_reached_through_a_junction_higher_up_is_still_removed(tmp_path):
    # Only the target entry itself is tested: a link above it (for example a user profile reached through a
    # junction) is not a reason to refuse.
    repo = _repo(tmp_path)
    lane = _checkout(repo, "plain-lane")
    via = tmp_path / "via"
    _link(via, repo)
    rc, out, err = _remove(via, via / ".worktrees" / "plain-lane")
    assert rc == 0, (out, err)
    assert not lane.exists() and not _is_registered(repo, lane)


def _with_reparse_tag(tag):
    """A seam on the removal target's `lstat` result: the real entry, marked as a Windows reparse point with `tag`."""
    real = os.lstat

    def entry(path):
        info = real(path)
        return SimpleNamespace(
            st_mode=info.st_mode,
            st_dev=info.st_dev,
            st_ino=info.st_ino,
            st_file_attributes=getattr(info, "st_file_attributes", 0) | 0x400,  # FILE_ATTRIBUTE_REPARSE_POINT
            st_reparse_tag=tag,
        )

    return entry


def test_cloud_placeholder_parent_is_not_a_link_for_a_missing_child(tmp_path, monkeypatch):
    parent = tmp_path / "cloud"
    parent.mkdir()
    lstat = os.lstat

    def simulated(path, *args, **kwargs):
        info = lstat(path, *args, **kwargs)
        if os.path.normcase(str(path)) == os.path.normcase(str(parent)):
            return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=0x400, st_reparse_tag=0x9000001A)
        return info

    monkeypatch.setattr(lane_mod.os, "lstat", simulated)
    assert lane_mod._resolve_absent(str(parent / "new")) == os.path.join(os.path.realpath(parent), "new")


@pytest.mark.parametrize(
    "tag,removed",
    [
        (0x9000601A, True),  # IO_REPARSE_TAG_CLOUD_6 (OneDrive): not a junction or symbolic link
        (0x9000001A, True),  # IO_REPARSE_TAG_CLOUD
        (0xA0000003, False),  # IO_REPARSE_TAG_MOUNT_POINT: a junction, refused
        (0xA000000C, False),  # IO_REPARSE_TAG_SYMLINK: a symbolic link, refused
    ],
    ids=["cloud-6", "cloud", "junction", "symlink"],
)
def test_only_junction_and_symbolic_link_tags_at_target_count_as_links(tmp_path, monkeypatch, tag, removed):
    repo = _repo(tmp_path)
    lane = _checkout(repo, "synced-lane")
    monkeypatch.setattr(cli, "_removal_target_entry", _with_reparse_tag(tag))
    rc, out, err = _remove(repo, lane)
    if removed:
        assert rc == 0, (out, err)
        assert not lane.exists() and not _is_registered(repo, lane)
    else:
        assert rc == 1 and LINK_REFUSED in err
        assert lane.is_dir() and _is_registered(repo, lane)


# --- #893: creating the worktrees root --------------------------------------------------------------------------------


def _store(tmp_path):
    repo = _repo(tmp_path)
    store = Store(repo)
    store.init(["lead", "dev"])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return store, repo / "wt-root", elsewhere


def test_two_first_preparations_accept_the_same_real_root(tmp_path, monkeypatch):
    store, root, _ = _store(tmp_path)
    real_mkdir = Path.mkdir
    raced = []

    def mkdir_during_other_preparation(path, *args, **kwargs):
        if path == root and not raced:
            raced.append(True)
            assert cli._prepare_worktrees_root(store, str(root)) == root
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir_during_other_preparation)
    assert cli._prepare_worktrees_root(store, str(root)) == root
    assert raced and (root / lane_mod.WORKTREE_MARKER_FILENAME).is_file()


def test_an_appearing_real_root_swapped_for_a_link_before_retry_is_refused(tmp_path, monkeypatch):
    store, root, _ = _store(tmp_path)
    target = store.root / "other"
    target.mkdir()
    real_mkdir, real_check = Path.mkdir, cli._entry_names_another_place
    swapped = []

    def create_during_mkdir(path, *args, **kwargs):
        if path == root and not swapped:
            real_mkdir(path, *args, **kwargs)
        return real_mkdir(path, *args, **kwargs)

    def swap_after_check(info):
        result = real_check(info)
        if root.exists() and not swapped:
            swapped.append(True)
            os.rename(root, root.with_name("wt-root.original"))
            _link(root, target)
        return result

    monkeypatch.setattr(Path, "mkdir", create_during_mkdir)
    monkeypatch.setattr(cli, "_entry_names_another_place", swap_after_check)
    with pytest.raises(lane_mod.LaneError, match="appeared|changed"):
        cli._prepare_worktrees_root(store, str(root))
    assert swapped and list(target.iterdir()) == []


def test_a_second_folder_that_appears_during_the_one_retry_is_refused(tmp_path, monkeypatch):
    # A real folder that appears is accepted by preparing once more, exactly once: here each of two levels appears.
    store, root, _ = _store(tmp_path)
    root = root.parent / "wtparent" / "wt-root"
    real_mkdir = Path.mkdir
    appeared = []

    def mkdir_after_somebody_else(path, *args, **kwargs):
        if path in (root.parent, root):
            appeared.append(path)
            real_mkdir(path)
        return real_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", mkdir_after_somebody_else)
    with pytest.raises(lane_mod.LaneError, match="appeared while it was being prepared"):
        cli._prepare_worktrees_root(store, str(root))
    assert appeared == [root.parent, root] and list(root.iterdir()) == []  # no marker


def test_an_appearing_real_root_swapped_for_another_real_folder_before_retry_is_refused(tmp_path, monkeypatch):
    # The other folder is empty and not a link, so only the identity noted when the root appeared can tell.
    store, root, _ = _store(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    real_mkdir, real_check = Path.mkdir, cli._entry_names_another_place
    swapped = []

    def create_during_mkdir(path, *args, **kwargs):
        if path == root:
            real_mkdir(path)
        return real_mkdir(path, *args, **kwargs)

    def swap_after_check(info):
        result = real_check(info)
        if root.exists() and not swapped:
            swapped.append(True)
            os.rename(root, root.with_name("wt-root.original"))
            os.rename(other, root)
        return result

    monkeypatch.setattr(Path, "mkdir", create_during_mkdir)
    monkeypatch.setattr(cli, "_entry_names_another_place", swap_after_check)
    with pytest.raises(lane_mod.LaneError, match="changed before retry"):
        cli._prepare_worktrees_root(store, str(root))
    assert swapped and list(root.iterdir()) == []  # no marker in the other folder


def test_a_worktrees_root_that_becomes_a_link_before_it_is_created_is_refused(tmp_path, monkeypatch):
    store, root, elsewhere = _store(tmp_path)
    real_check = lane_mod.canonical_host_path_checked
    calls = []

    def check_then_link(value):  # the store's checks are the last ones before the folder is made
        token = real_check(value)
        calls.append(value)
        if len(calls) == 2:
            _link(root, elsewhere)
        return token

    monkeypatch.setattr(lane_mod, "canonical_host_path_checked", check_then_link)
    with pytest.raises(lane_mod.LaneError, match="appeared while it was being prepared"):
        cli._prepare_worktrees_root(store, str(root))
    assert list(elsewhere.iterdir()) == []  # no marker written through the link


def test_a_worktrees_root_that_changes_while_its_marker_is_written_is_refused(tmp_path, monkeypatch):
    store, root, elsewhere = _store(tmp_path)
    marker = root / lane_mod.WORKTREE_MARKER_FILENAME
    real_write = Path.write_text
    swapped = []

    def swap_then_write(self, *args, **kwargs):  # right before the marker write, the new root becomes a link
        if self == marker and not swapped:
            swapped.append(True)
            os.rename(root, root.with_name("wt-root.made"))
            _link(root, elsewhere)
        return real_write(self, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", swap_then_write)
    with pytest.raises(lane_mod.LaneError, match="changed while its marker was being written"):
        cli._prepare_worktrees_root(store, str(root))
    assert swapped


def test_a_missing_level_above_the_root_that_becomes_a_link_is_not_created_through(tmp_path, monkeypatch):
    # Review round 1: with several missing levels, a link made at a level above the root after the checks must not
    # let the remaining levels be made in the link's target (mkdir with parents would make them there).
    store, root, elsewhere = _store(tmp_path)
    root = root.parent / "wtparent" / "wt-root"
    real_check = lane_mod.canonical_host_path_checked
    calls = []

    def check_then_link(value):
        token = real_check(value)
        calls.append(value)
        if len(calls) == 2:  # the store's checks: the last ones before any level is made
            _link(root.parent, elsewhere)
        return token

    monkeypatch.setattr(lane_mod, "canonical_host_path_checked", check_then_link)
    with pytest.raises(lane_mod.LaneError, match="appeared while it was being prepared") as refused:
        cli._prepare_worktrees_root(store, str(root))
    assert "nothing was created" in str(refused.value)
    assert list(elsewhere.iterdir()) == []  # no wt-root, no marker in the link's target


def test_a_root_that_becomes_a_link_after_its_missing_parent_was_made_says_what_was_made(tmp_path, monkeypatch):
    store, root, elsewhere = _store(tmp_path)
    root = root.parent / "wtparent" / "wt-root"
    real_mkdir = Path.mkdir

    def mkdir_then_link(self, *args, **kwargs):
        real_mkdir(self, *args, **kwargs)
        if self == root.parent:  # the parent level is made; then a link takes the root's name
            _link(root, elsewhere)

    monkeypatch.setattr(Path, "mkdir", mkdir_then_link)
    with pytest.raises(lane_mod.LaneError, match="appeared while it was being prepared") as refused:
        cli._prepare_worktrees_root(store, str(root))
    message = str(refused.value)
    assert "nothing was created" not in message  # the parent level was made, and the message says so
    assert "only these empty folders inside the store folder were made" in message and str(root.parent) in message
    assert list(elsewhere.iterdir()) == []


def test_an_existing_link_root_pointed_elsewhere_after_its_check_is_refused(tmp_path, monkeypatch):
    # #788 lets the root be a live link to a folder inside the store; if that link is pointed at another folder after
    # the checks approved the first one, nothing is written.
    store, root, _elsewhere = _store(tmp_path)
    first, second = store.root / "first", store.root / "second"
    first.mkdir()
    second.mkdir()
    _link(root, first)
    real_check = lane_mod.canonical_host_path_checked
    calls = []

    def check_then_repoint(value):
        token = real_check(value)
        calls.append(value)
        if len(calls) == 2:
            (os.rmdir if os.name == "nt" else os.unlink)(root)  # removes the link itself, never its target
            _link(root, second)
        return token

    monkeypatch.setattr(lane_mod, "canonical_host_path_checked", check_then_repoint)
    with pytest.raises(lane_mod.LaneError, match="changed while it was being prepared"):
        cli._prepare_worktrees_root(store, str(root))
    assert list(first.iterdir()) == [] and list(second.iterdir()) == []


@pytest.mark.parametrize("root_was", ["new", "existing"])
def test_a_worktrees_root_swapped_for_another_real_folder_before_its_marker_is_refused(tmp_path, monkeypatch, root_was):
    # The maintainers' reader, review round 2: just before the root's last location check, the folder is replaced by a
    # different real folder (not a link) that holds a file. Its path still resolves to the approved place, so only the
    # identity of the folder first approved or made can tell; the marker must not land in the unrelated folder.
    store, root, _elsewhere = _store(tmp_path)
    if root_was == "existing":
        assert cli._prepare_worktrees_root(store, str(root)) == root  # a real, marked root from an earlier run
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("not a worktrees root\n", encoding="utf-8")
    real_check = lane_mod.canonical_host_path_checked
    swapped = []

    def check_after_swap(value):
        if Path(value) == root and not swapped:  # the final check of the root itself
            swapped.append(True)
            os.rename(root, root.with_name("wt-root.away"))
            os.rename(unrelated, root)
        return real_check(value)

    monkeypatch.setattr(lane_mod, "canonical_host_path_checked", check_after_swap)
    with pytest.raises(lane_mod.LaneError, match="changed while it was being prepared"):
        cli._prepare_worktrees_root(store, str(root))
    assert swapped
    assert sorted(path.name for path in root.iterdir()) == ["keep.txt"]  # no marker in the unrelated folder


def test_a_new_worktrees_root_swapped_right_after_it_is_made_is_refused(tmp_path, monkeypatch):
    # Review round 3: a real folder (holding a file) put in place of the new root right after its mkdir, while its
    # link check runs. The root's identity must come from the look that made it, so the swap is seen before the marker.
    store, root, _elsewhere = _store(tmp_path)
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    (unrelated / "keep.txt").write_text("not a worktrees root\n", encoding="utf-8")
    real_link_check = cli._entry_names_another_place
    swapped = []

    def link_check_then_swap(info):
        answer = real_link_check(info)
        if not swapped:  # the root is the only missing level here, so the first call is the root's own check
            swapped.append(True)
            os.rename(root, root.with_name("wt-root.made"))
            os.rename(unrelated, root)
        return answer

    monkeypatch.setattr(cli, "_entry_names_another_place", link_check_then_swap)
    with pytest.raises(lane_mod.LaneError, match="changed while it was being prepared"):
        cli._prepare_worktrees_root(store, str(root))
    assert swapped
    assert sorted(path.name for path in root.iterdir()) == ["keep.txt"]  # no marker in the unrelated folder


def test_an_existing_or_new_worktrees_root_is_still_prepared(tmp_path):
    store, root, _elsewhere = _store(tmp_path)
    assert cli._prepare_worktrees_root(store, str(root)) == root  # new
    assert (root / lane_mod.WORKTREE_MARKER_FILENAME).is_file()
    assert cli._prepare_worktrees_root(store, str(root)) == root  # existing, marked
