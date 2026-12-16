from pathlib import Path

import pytest

from agenttalk import cli, lanes
from agenttalk.store import Store
from test_lanes import _786_assign_args, _assign_worktree, _git_rc, _lane_branch_present, _repo, _run_raw


def test_failed_add_keeps_checkout_created_by_other_store(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    other = tmp_path.parent / (tmp_path.name + "-other")
    assert _git_rc(root, "worktree", "add", "--detach", str(other), base).returncode == 0
    Store(other).init(["lead", "dev"])
    real_write = cli._git_write
    planned = []

    def write(git_root, argv, **kwargs):
        if argv[:3] == ["worktree", "add", "-b"]:
            target = Path(argv[5])
            planned.append(target)
            result = _git_rc(other, *argv)
            assert result.returncode == 0, result.stderr
            return 1, "", "injected concurrent add failure"
        return real_write(git_root, argv, **kwargs)

    monkeypatch.setattr(cli, "_git_write", write)
    assert _run_raw(_786_assign_args(root, base, "race"), root) == 2
    error = capsys.readouterr().err
    assert planned and planned[0].is_dir()
    assert _lane_branch_present(root, "race")
    assert "branch kept:" in error
    assert "race" not in lanes.load_lanes(Store(root))["lanes"]
    assert str(planned[0]) in error and "lane/race" in error
    assert "worktree remove" in error and "branch -d" in error and "not recorded" in error
    assert "may exist" in error and "may belong to another lane or store" in error
    assert "no lane records these leftovers afterwards" in error
    assert "git worktree list still shows it" in error


def test_failed_verification_keeps_replacement_checkout_from_other_store(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    other = tmp_path.parent / (tmp_path.name + "-other")
    assert _git_rc(root, "worktree", "add", "--detach", str(other), base).returncode == 0
    Store(other).init(["lead", "dev"])
    moved = root / "original checkout moved"
    target = []

    def verify(store, lane, **kwargs):
        checkout = Path(lane["worktree_path"])
        target.append(checkout)
        assert _git_rc(root, "worktree", "move", "--", str(checkout), str(moved)).returncode == 0
        assert _git_rc(moved, "switch", "--detach").returncode == 0
        result = _git_rc(other, "worktree", "add", "--", str(checkout), "lane/race")
        assert result.returncode == 0, result.stderr
        raise cli.lane_mod.LaneError("injected verification failure")

    monkeypatch.setattr(cli, "_verify_lane_worktree", verify)
    assert _run_raw(_786_assign_args(root, base, "race"), root) == 2
    error = capsys.readouterr().err
    assert target and target[0].is_dir() and moved.is_dir()
    assert _lane_branch_present(root, "race")
    assert "branch kept:" in error
    assert "race" not in lanes.load_lanes(Store(root))["lanes"]
    assert str(target[0]) in error and "lane/race" in error
    assert "worktree remove" in error and "branch -d" in error and "not recorded" in error
    assert "may exist" in error and "may belong to another lane or store" in error
    assert "no lane records these leftovers afterwards" in error
    assert "git worktree list still shows it" in error


def test_force_reassign_refuses_existing_checkout_before_setup(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    lane = _assign_worktree(root, base, "race")
    before = lanes.load_lanes(Store(root))
    writes = []
    real_write = cli._git_write

    def write(git_root, argv, **kwargs):
        writes.append(argv)
        return real_write(git_root, argv, **kwargs)

    monkeypatch.setattr(cli, "_git_write", write)
    capsys.readouterr()
    args = _786_assign_args(root, base, "race") + [
        "--force",
        "--no-worktree",
        "--advisory",
        "--worktree-waiver-reason",
        "test",
    ]
    assert _run_raw(args, root) != 0
    error = capsys.readouterr().err
    assert "race" in error and lane["worktree_path"] in error
    assert "lane deliver" in error and "lane abandon" in error
    assert not writes
    assert lanes.load_lanes(Store(root)) == before
    assert Path(lane["worktree_path"]).is_dir()


def test_failed_force_setup_without_checkout_keeps_previous_lane(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    args = _786_assign_args(root, base, "race")
    assert _run_raw(args + ["--no-worktree", "--advisory", "--worktree-waiver-reason", "test"], root) == 0
    before = lanes.load_lanes(Store(root))
    real_write = cli._git_write
    planned = []

    def write(git_root, argv, **kwargs):
        if argv[:3] == ["worktree", "add", "-b"]:
            planned.append(Path(argv[5]))
            planned[0].mkdir()
            return 1, "", "injected setup failure"
        return real_write(git_root, argv, **kwargs)

    monkeypatch.setattr(cli, "_git_write", write)
    capsys.readouterr()
    assert _run_raw(args + ["--force"], root) != 0
    error = capsys.readouterr().err
    assert planned and planned[0].is_dir()
    assert lanes.load_lanes(Store(root)) == before
    assert str(planned[0]) in error and "lane/race" in error and "not recorded" in error


def test_force_reassign_refuses_retained_checkout_with_root_placeholder(tmp_path, capsys):
    root, base = _repo(tmp_path)
    args = _786_assign_args(root, base, "race")
    assert _run_raw(args + ["--no-worktree", "--advisory", "--worktree-waiver-reason", "test"], root) == 0
    store = Store(root)
    data = lanes.load_lanes(store)
    kept = root / "retained checkout"
    kept.mkdir()
    data["lanes"]["race"]["occupancy_worktrees"] = ["{ROOT}/retained checkout"]
    lanes.save_lanes(store, data)
    capsys.readouterr()
    assert _run_raw(args + ["--force"], root) != 0
    error = capsys.readouterr().err
    assert str(kept) in error and "lane deliver" in error and "lane abandon" in error
    assert lanes.load_lanes(store) == data and kept.is_dir()


def test_force_reassign_refuses_uncertain_checkout(tmp_path, monkeypatch, capsys):
    root, base = _repo(tmp_path)
    lane = _assign_worktree(root, base, "race")
    before = lanes.load_lanes(Store(root))
    real_present = cli._lane_entry_present

    def present(path):
        if str(path) == lane["worktree_path"]:
            raise PermissionError("cannot inspect checkout")
        return real_present(path)

    monkeypatch.setattr(cli, "_lane_entry_present", present)
    capsys.readouterr()
    assert _run_raw(_786_assign_args(root, base, "race") + ["--force"], root) != 0
    assert "cannot check lane" in capsys.readouterr().err
    assert lanes.load_lanes(Store(root)) == before


@pytest.mark.parametrize("advisory", [False, True])
def test_force_refuses_live_checkout_before_any_git_write(tmp_path, monkeypatch, capsys, advisory):
    root, base = _repo(tmp_path)
    lane = _assign_worktree(root, base, "race")
    checkout = Path(lane["worktree_path"])
    assert _git_rc(checkout, "switch", "--detach").returncode == 0
    assert _git_rc(root, "branch", "-D", "--", "lane/race").returncode == 0
    before = lanes.load_lanes(Store(root))
    writes = []
    real_write = cli._git_write

    def write(git_root, argv, **kwargs):
        writes.append(argv)
        return real_write(git_root, argv, **kwargs)

    monkeypatch.setattr(cli, "_git_write", write)
    capsys.readouterr()
    args = _786_assign_args(root, base, "race") + ["--force"]
    if advisory:
        args += ["--no-worktree", "--advisory", "--worktree-waiver-reason", "test"]
    assert _run_raw(args, root) != 0
    error = capsys.readouterr().err
    assert str(checkout) in error and "lane deliver" in error and "lane abandon" in error
    assert not writes and lanes.load_lanes(Store(root)) == before and checkout.is_dir()
    assert not _lane_branch_present(root, "race")
