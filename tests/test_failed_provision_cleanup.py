"""Failed worktree removal must retain the branch that checkout still uses."""

from pathlib import Path
from types import SimpleNamespace

import pytest

from agenttalk import cli


def _no_registration(root, argv):
    if argv == ["worktree", "list", "--porcelain", "-z"]:
        return 0, f"worktree {root}\0HEAD {'a' * 40}\0\0"
    return 0, "a" * 40


def _after_owned_checkout(root, target, lane_id, after):
    """Supply ownership before the existing removal-outcome scenario."""
    first = True

    def read(repo, argv):
        nonlocal first
        if first and argv == ["worktree", "list", "--porcelain", "-z"]:
            first = False
            return 0, f"worktree {target.as_posix()}\0branch {cli.lane_mod.lane_ref(lane_id)}\0\0"
        return after(repo, argv)

    return read


@pytest.mark.parametrize("present", [False, True])
@pytest.mark.parametrize("relative", [False, True])
def test_failed_setup_leaves_checkout_and_branch_for_manual_recovery(tmp_path, monkeypatch, present, relative):
    folder = tmp_path / "leftover"
    if present:
        folder.mkdir()
        (folder / "work.txt").write_text("keep", encoding="utf-8")
    monkeypatch.setattr(cli, "_git", lambda *args: pytest.fail("cleanup must not inspect or change Git"))
    monkeypatch.setattr(cli, "_git_write", lambda *args: pytest.fail("cleanup must not change Git"))
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path), lane_id="leftover", base_sha="a" * 40,
        created_path=Path("leftover") if relative else folder, cleanup_branch=True,
    )
    assert folder.exists() is present
    if present:
        assert (folder / "work.txt").read_text(encoding="utf-8") == "keep"
    assert "not recorded" in note and str(folder) in note and "lane/leftover" in note
    assert "worktree remove" in note and "branch -D" in note


def test_kept_branch_recovery_commands_do_not_embed_shell_metacharacters(tmp_path, monkeypatch):
    target = tmp_path / "kept folder; ' & $(x)\nnext"
    monkeypatch.setattr(cli, "_git_write", lambda *args: pytest.fail("cleanup must not change Git"))
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path), lane_id="recover-me", base_sha="a" * 40,
        created_path=target, cleanup_branch=True,
    )
    assert "\n" not in note
    assert cli.pc.line(str(target)) in note
    commands = [piece for index, piece in enumerate(note.split("`")) if index % 2]
    assert commands == [
        "git -C <repo> worktree list --porcelain",
        "git -C <repo> worktree unlock -- <folder>",
        "git -C <repo> -c status.showUntrackedFiles=all worktree remove -- <folder>",
        "git -C <repo> worktree list --porcelain",
        "git -C <repo> branch -d -- <branch>",
        "git -C <repo> rev-parse --verify <branch_ref>",
        "git -C <repo> branch -D -- <branch>",
        "git -C <repo> branch -d -- <branch>",
    ]
    assert "not a ready command" in note




































@pytest.mark.parametrize(
    "failure",
    [
        "timeout", "unreaped-timeout", "reap-oserror", "wait-oserror", "count-fails", "fast", "timeout-text",
        "verify-timeout",
    ],
)
def test_assignment_add_timeout_keeps_checkout_and_branch(tmp_path, monkeypatch, capsys, failure):
    import contextlib
    import subprocess

    target = tmp_path / "checkout ; & $"
    store = SimpleNamespace(
        root=tmp_path,
        load_config=lambda: {"agents": ["lead", "dev"]},
        current_epoch=lambda: 0,
        _config_lock=contextlib.nullcontext,
    )
    state = {"branch": False, "registered": False}
    writes = []
    monkeypatch.setattr(cli, "_get_store", lambda args: store)
    monkeypatch.setattr(
        cli,
        "_load_domain_registry",
        lambda store: SimpleNamespace(
            data={"domains": {"core": {}}},
            registry_hash="a" * 64,
        ),
    )
    monkeypatch.setattr(cli, "_lane_resolve", lambda store, ref: "a" * 40)
    monkeypatch.setattr(cli, "_lane_assignment_fingerprint", lambda store: ())
    monkeypatch.setattr(cli, "_prepare_worktrees_root", lambda store, configured: tmp_path)
    monkeypatch.setattr(cli, "_mint_worktree_path", lambda *args: target)
    monkeypatch.setattr(cli.lane_mod, "load_lanes", lambda store: {"lanes": {}})
    saved = []
    monkeypatch.setattr(cli.lane_mod, "save_lanes", lambda *args: saved.append(args))

    def read(root, argv, **_options):
        if argv == ["worktree", "list", "--porcelain", "-z"]:
            listing = f"worktree {tmp_path.as_posix()}\0HEAD {'a' * 40}\0\0"
            if state["registered"]:
                listing += f"worktree {target.as_posix()}\0branch refs/heads/lane/slow\0\0"
            return 0, listing
        if argv == ["config", "--show-origin", "--get-regexp", r"^includeif\.onbranch:"]:  # #797: none
            return 1, ""
        if argv == ["config", "--bool", "--get", "core.ignoreStat"]:  # #797: read before anything is created
            return 1, ""  # not set
        assert argv == ["rev-parse", "--verify", "refs/heads/lane/slow^{commit}"]
        return (0, "a" * 40) if state["branch"] else (1, "")

    class TimedOutGit:
        calls = 0

        def communicate(self, timeout=None):
            self.calls += 1
            if self.calls == 1 or failure in {"unreaped-timeout", "wait-oserror"}:
                raise subprocess.TimeoutExpired("git", timeout)
            if failure == "reap-oserror":
                raise OSError("simulated pipe failure")
            return "", ""

        def kill(self):
            pass

        def wait(self, timeout=None):
            if failure == "wait-oserror":
                raise OSError("simulated wait failure")
            return -9

    monkeypatch.setattr(cli.subprocess, "Popen", lambda *args, **kwargs: TimedOutGit())
    real_write = cli._git_write

    def write(root, argv):
        writes.append(argv)
        if argv[:2] == ["worktree", "add"]:
            state["branch"] = True
            if failure == "fast":
                raise cli.GitWriteError("fast add failure")
            target.mkdir()
            (target / "tracked.txt").write_bytes(b"base\n")
            state["registered"] = True
            if failure == "timeout-text":
                raise cli.GitWriteError("mutating git timed out in unrelated diagnostic text")
            if failure == "verify-timeout":
                return 0, "", ""
            if failure == "count-fails":  # #920: Git's Windows job, whose live count cannot be read after the time-out
                from _git_job_fake import FakeWorld

                from agenttalk import git_job

                with pytest.MonkeyPatch.context() as patch:
                    FakeWorld().install(patch, (("timeout",), ("return", "", "")))
                    patch.setattr(git_job.GitJob, "count_after_stop", lambda job, deadline: 1 / 0)
                    return real_write(root, argv, timeout=0.01)
            return real_write(root, argv, timeout=0.01)
        if argv[:2] == ["worktree", "remove"]:
            (target / "tracked.txt").unlink()
            target.rmdir()
            state["registered"] = False
        else:
            assert argv == ["branch", "-D", "--", "lane/slow"]
            state["branch"] = False
        return 0, "", ""

    def verify(*args, **kwargs):
        try:
            raise subprocess.TimeoutExpired("verification", 1)
        except subprocess.TimeoutExpired as exc:
            raise cli.GitWriteError("verification failed") from exc

    monkeypatch.setattr(cli, "_git", read)
    monkeypatch.setattr(cli, "_git_write", write)
    monkeypatch.setattr(cli, "_verify_lane_worktree", verify)
    args = SimpleNamespace(
        lane_cmd="assign",
        id="slow",
        actor="lead",
        assignee="dev",
        domain="core",
        base="main",
        target="main",
        path=["src/"],
        force=False,
        notes=None,
    )
    assert cli.cmd_lane(args) == 2
    error = capsys.readouterr().err
    assert saved == []
    if failure in {"timeout", "unreaped-timeout", "reap-oserror", "wait-oserror", "count-fails"}:
        assert len(writes) == 1
        assert state == {"branch": True, "registered": True}
        assert (target / "tracked.txt").read_bytes() == b"base\n"
        assert "setup timed out" in error and "hook or checkout may still be running" in error
        assert "wait until nothing is running in " + cli.pc.line(str(target)) in error
        assert "save or move any work" in error
        assert "git -C <repo> -c status.showUntrackedFiles=all worktree remove -- <folder>" in error
        assert "git -C <repo> branch -d -- <branch>" in error
        assert "not a ready command" in error
        assert "if Git still lists the checkout as locked once nothing is running, first run" in error
        assert "git -C <repo> worktree unlock -- <folder>" in error
    else:
        assert state["branch"] is True
        assert state["registered"] is (failure != "fast")
        assert len(writes) == 1
        assert "not recorded" in error
        assert "hook or checkout may still be running" not in error


@pytest.mark.parametrize("present", [False, True])
@pytest.mark.parametrize("record", ["locked", "unlocked", "unreadable"])
def test_timeout_always_prints_conditional_unlock_and_never_mutates(tmp_path, monkeypatch, present, record):
    target = tmp_path / "checkout ; & $"
    if present:
        target.mkdir()
        (target / "precious.txt").write_bytes(b"keep these bytes")
    listing = f"worktree {target.as_posix()}\0branch refs/heads/lane/ours\0"
    listing += "locked initializing\0\0" if record == "locked" else "\0"
    writes, captured = [], []
    monkeypatch.setattr(cli, "_git", lambda *args: (-1, "") if record == "unreadable" else (0, listing))
    monkeypatch.setattr(cli, "_git_write", lambda root, argv: writes.append(argv) or (0, "", ""))
    real_cmds = cli.pc.cmds

    def capture(templates, **values):
        result = real_cmds(templates, **values)
        captured.append((templates, values, result))
        return result

    monkeypatch.setattr(cli.pc, "cmds", capture)
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path),
        lane_id="ours",
        base_sha="a" * 40,
        created_path=target,
        cleanup_branch=True,
        add_timed_out=True,
    )
    assert writes == []
    assert target.exists() == present
    if present:
        assert (target / "precious.txt").read_bytes() == b"keep these bytes"
    assert len(captured) == 1
    templates, values, (commands, _) = captured[0]
    assert templates == [
        "git -C {repo} worktree list --porcelain",
        "git -C {repo} worktree unlock -- {folder}",
        "git -C {folder} status --short --untracked-files=all",
        "git -C {folder} reset --mixed HEAD",
        "git -C {folder} checkout-index -a",
        "git -C {repo} -c status.showUntrackedFiles=all worktree remove -- {folder}",
        "git -C {repo} -c status.showUntrackedFiles=all worktree remove --force -- {folder}",
        "git -C {repo} rev-parse --verify {branch_ref}",
        "git -C {repo} branch -D -- {branch}",
        "git -C {repo} branch -d -- {branch}",
    ]
    assert values["folder"] == str(target) and values["branch"] == "lane/ours"
    assert values["branch_ref"] == "refs/heads/lane/ours"
    assert "wait until nothing is running in " + cli.pc.line(str(target)) in note
    assert "if Git still lists the checkout as locked once nothing is running, first run" in note
    assert all(f"`{command}`" in note for command in commands)
    assert note.index(f"`{commands[0]}`") < note.index(f"`{commands[1]}`") < note.index(f"`{commands[2]}`")
    assert len(note.splitlines()) == 1


def test_timeout_index_repair_is_conditional_and_content_safe(tmp_path, monkeypatch):
    captured = []
    real_cmds = cli.pc.cmds

    def capture(templates, **values):
        result = real_cmds(templates, **values)
        captured.append((templates, result[0]))
        return result

    monkeypatch.setattr(cli.pc, "cmds", capture)
    monkeypatch.setattr(cli, "_git_write", lambda *args: pytest.fail("timeout must not run any repair"))
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path),
        lane_id="ours",
        base_sha="a" * 40,
        created_path=tmp_path / "checkout ; & $",
        cleanup_branch=True,
        add_timed_out=True,
    )
    templates, commands = captured[0]
    assert "git -C {folder} reset --mixed HEAD" in templates
    assert all(
        "--hard" not in step and " checkout " not in step and "checkout-index -f" not in step and " clean" not in step
        for step in templates
    )
    reset = commands[templates.index("git -C {folder} reset --mixed HEAD")]
    condition = "if it shows staged deletions of files that are present"
    assert condition in note and note.index(condition) < note.index(f"`{reset}`")
    assert "confirmed this setup left an incomplete index" in note
    assert "working files are unchanged" in note and "mixed reset does not recreate missing files" in note
    force = commands[
        templates.index("git -C {repo} -c status.showUntrackedFiles=all worktree remove --force -- {folder}")
    ]
    confirmation = "only after you explicitly confirm all work is saved and this folder may be deleted"
    assert confirmation in note and note.index(confirmation) < note.index(f"`{force}`")
    assert "if changes or untracked files remain" in note
    assert "if the folder is gone or status shows no changes or untracked files" in note
    assert "after removal succeeds" in note and "no checkout uses the lane branch" in note


def test_timeout_note_explains_how_to_check_recovery_conditions(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "_git_write", lambda *args: pytest.fail("timeout advice must not mutate anything"))
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path),
        lane_id="ours",
        base_sha="a" * 40,
        created_path=tmp_path / "checkout ; & $",
        cleanup_branch=True,
        add_timed_out=True,
    )
    assert "a line beginning with locked in that checkout's record means it is locked" in note
    assert 'if unlock answers "is not locked", go on with the next step' in note
    assert "D in the first column means a staged deletion" in note
    assert "D in the second column means a missing tracked file" in note
    assert "?? means an untracked file" in note
    assert "only a successful status command with no output counts as clean" in note
    assert "inspect the planned folder directly to confirm whether it is gone" in note
    assert "verify the saved copies contain everything you want to keep" in note
    assert "no record may contain " + cli.pc.line("branch refs/heads/lane/ours") in note
    assert len(note.splitlines()) == 1


@pytest.mark.parametrize("timed_out", [False, True])
def test_recovery_deletes_unmerged_base_only_after_the_printed_tip_check(tmp_path, monkeypatch, timed_out):
    target = tmp_path / "checkout"
    target.mkdir()
    monkeypatch.setattr(cli, "_git", _after_owned_checkout(tmp_path, target, "retained", lambda *a: (-1, "")))
    monkeypatch.setattr(cli, "_git_write", lambda *a: (1, "", "kept"))
    captured, rendered = [], []
    real = cli.pc.cmds

    def capture(steps, **values):
        captured.extend(steps)
        result = real(steps, **values)
        rendered.extend(result[0])
        return result

    monkeypatch.setattr(cli.pc, "cmds", capture)
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path),
        lane_id="retained",
        base_sha="a" * 40,
        created_path=target,
        cleanup_branch=True,
        add_timed_out=timed_out,
    )
    assert captured[-3:] == [
        "git -C {repo} rev-parse --verify {branch_ref}",
        "git -C {repo} branch -D -- {branch}",
        "git -C {repo} branch -d -- {branch}",
    ]
    assert "only if it succeeds and prints exactly " + "a" * 40 in note
    assert "otherwise use" in note
    assert f"first run `{rendered[-1]}`; if it fails, run `{rendered[-3]}`" in note
    assert f"run `{rendered[-2]}`; otherwise use `{rendered[-1]}`" in note


@pytest.mark.parametrize("failure", ["timeout", "failed", "undecodable"])
def test_successful_remove_with_unreadable_listing_reports_removal_truthfully(tmp_path, monkeypatch, failure):
    target = tmp_path / "checkout"
    target.mkdir()
    writes = []

    def write(root, argv):
        writes.append(argv)
        target.rmdir()
        return 0, "", ""

    after = (-1, "") if failure != "undecodable" else (0, "worktree /bad\ufffd\0\0")
    monkeypatch.setattr(cli, "_git", _after_owned_checkout(tmp_path, target, "retained", lambda *a: after))
    monkeypatch.setattr(cli, "_git_write", write)
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path), lane_id="retained", base_sha="a" * 40, created_path=target, cleanup_branch=True
    )
    assert target.is_dir() and writes == []
    assert "not recorded" in note and "worktree list --porcelain" in note
    assert "worktree remove" in note and "branch -D" in note


def test_timeout_offers_only_missing_file_checkout_and_conditional_index_lock_advice(tmp_path, monkeypatch):
    captured = []
    real = cli.pc.cmds

    def capture(steps, **values):
        captured.extend(steps)
        return real(steps, **values)

    monkeypatch.setattr(cli.pc, "cmds", capture)
    monkeypatch.setattr(cli, "_git_write", lambda *a: pytest.fail("timeout advice must never mutate Git"))
    note = cli._cleanup_failed_provision(
        SimpleNamespace(root=tmp_path),
        lane_id="retained",
        base_sha="a" * 40,
        created_path=tmp_path / "checkout",
        cleanup_branch=True,
        add_timed_out=True,
    )
    restore = [step for step in captured if "checkout-index" in step]
    assert restore == ["git -C {folder} checkout-index -a"]
    assert "if status shows only ' D' lines" in note
    assert "refuses existing files and leaves untracked files alone" in note
    assert 'if reset reports "Unable to create' in note and "index.lock" in note
    assert "while status works" in note and "remove only that index.lock file" in note


@pytest.mark.parametrize("relative", [True, False], ids=["relative-root", "absolute-control"])
def test_timeout_recovery_uses_one_store_root_folder_from_a_subfolder(tmp_path, monkeypatch, relative):
    root = tmp_path / "repo"
    cwd = root / "subfolder"
    cwd.mkdir(parents=True)
    monkeypatch.chdir(cwd)
    store = SimpleNamespace(root=root)
    # Older or hand-made records may still contain a relative checkout path.
    # Assignment now makes it absolute before minting, so build that input directly.
    raw = Path("managed") / "relative-timeout-aaaaaaaaaaaa-legacy"
    assert not raw.is_absolute()
    actual, decoy = root / raw, cwd / raw
    assert actual != decoy
    for folder, content in [(actual, b"actual unfinished work"), (decoy, b"decoy unfinished work")]:
        folder.mkdir(parents=True)
        (folder / "precious.txt").write_bytes(content)
    captured = []
    real = cli.pc.cmds

    def capture(templates, **values):
        result = real(templates, **values)
        captured.append((templates, values, result[0]))
        return result

    def no_git(*args, **kwargs):
        pytest.fail("timeout advice must not read or mutate Git")

    monkeypatch.setattr(cli.pc, "cmds", capture)
    monkeypatch.setattr(cli, "_git", no_git)
    monkeypatch.setattr(cli, "_git_write", no_git)
    note = cli._cleanup_failed_provision(
        store,
        lane_id="relative-timeout",
        base_sha="a" * 40,
        created_path=raw if relative else actual,
        cleanup_branch=True,
        add_timed_out=True,
    )
    assert len(captured) == 1
    templates, values, commands = captured[0]
    assert Path(values["folder"]).is_absolute() and values["folder"] == str(actual)
    assert "wait until nothing is running in " + cli.pc.line(str(actual)) in note
    assert "save or move any work" in note and "index.lock" in note
    assert cli.pc.line(str(decoy)) not in note and str(decoy) not in values.values()
    folder_steps = [template for template in templates if "{folder}" in template]
    assert len(folder_steps) == 6
    assert any("remove --force" in template for template in folder_steps)
    for template, command in zip(templates, commands, strict=True):
        argv = [
            values[token[1:-1]] if token.startswith("<") and token.endswith(">") else token for token in command.split()
        ]
        if "{folder}" in template:
            assert str(actual) in argv
            assert str(decoy) not in argv and str(raw) not in argv
        assert f"`{command}`" in note
    assert (actual / "precious.txt").read_bytes() == b"actual unfinished work"
    assert (decoy / "precious.txt").read_bytes() == b"decoy unfinished work"
