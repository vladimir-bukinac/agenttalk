"""Real Git regressions for lane-only conditional ignoreStat settings."""

import subprocess
from pathlib import Path

import pytest

from agenttalk import lanes
from agenttalk.store import Store
from test_lanes import _786_assign_args, _git, _repo, _run_raw
from test_hidden_work_797 import _lane_traces


def _project(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return _repo(root)


def _config(root, key, value):
    subprocess.run(["git", "-C", str(root), "config", "--add", key, value], check=True, capture_output=True)


def _include(root, section, path):
    _config(root, f"includeIf.{section}.path", path)


def _refuse_without_traces(root, base, capsys):
    before = _lane_traces(root, "stat")
    capsys.readouterr()
    code = _run_raw(_786_assign_args(root, base, "stat"), root)
    captured = capsys.readouterr()
    assert code == 2, captured.err
    assert _lane_traces(root, "stat") == before
    assert "stat" not in (lanes.load_lanes(Store(root)).get("lanes") or {})
    return captured.err


def _assign(root, base, capsys):
    capsys.readouterr()
    code = _run_raw(_786_assign_args(root, base, "stat"), root)
    captured = capsys.readouterr()
    assert code == 0, captured.err
    lane = lanes.load_lanes(Store(root))["lanes"]["stat"]
    return Path(lane["worktree_path"])


def _file(path, text):
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("case", ["gitdir", "gitdir-i", "plain-nested", "conditional-nested", "relative"])
def test_985_lane_only_enabled_includes_refuse_before_creation(tmp_path, capsys, case):
    root, base = _project(tmp_path)
    setting = _file(tmp_path / "danger.gitconfig", "[core]\nignoreStat = true\n")
    section = "gitdir/i:**/.git/worktrees/**" if case == "gitdir-i" else "gitdir:**/.git/worktrees/**"
    target = setting
    if case in ("plain-nested", "conditional-nested"):
        target = tmp_path / "outer.gitconfig"
        if case == "plain-nested":
            _file(target, f"[include]\npath = {setting.as_posix()}\n")
        else:
            _file(target, f'[includeIf "gitdir:**/.git/worktrees/**"]\npath = {setting.as_posix()}\n')
    elif case == "relative":
        target = _file(root / ".git" / "relative.gitconfig", "[core]\nignoreStat = true\n")
    _include(root, section, target.name if case == "relative" else target.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "core.ignoreStat" in err and "nothing was created" in err
    expected = setting.name if case in ("plain-nested", "conditional-nested") else target.name
    assert "gitdir" in err.lower() and expected in err


@pytest.mark.parametrize("case", ["plain", "ordinary", "email", "false", "missing", "nested-safe"])
def test_985_harmless_settings_allow_lane_and_visible_edit(tmp_path, capsys, case):
    root, base = _project(tmp_path)
    if case != "plain":
        target = tmp_path / "harmless.gitconfig"
        if case in ("ordinary", "email"):
            _file(target, "[user]\nemail = example@example.invalid\n")
        elif case == "false":
            _file(target, "[core]\nignoreStat = false\n")
        elif case == "nested-safe":
            child = _file(tmp_path / "child.gitconfig", "[user]\nname = example\n")
            _file(target, f"[include]\npath = {child.as_posix()}\n")
        if case == "ordinary":
            _config(root, "include.path", target.as_posix())
        else:
            _include(root, "gitdir:**/.git/worktrees/**", target.as_posix())
    wt = _assign(root, base, capsys)
    (wt / "src/core/a.py").write_text("visible change\n", encoding="utf-8")
    assert "src/core/a.py" in _git(wt, "status", "--porcelain")
    code = _run_raw(["lane", "check", "--id", "stat"], root)
    assert code != 0


def test_985_main_checkout_precedes_new_check_and_keeps_797_wording(tmp_path, capsys):
    root, base = _project(tmp_path)
    target = _file(tmp_path / "on.gitconfig", "[core]\nignoreStat = true\n")
    _include(root, f"gitdir:{root.as_posix()}/", target.as_posix())
    assert _git(root, "config", "--bool", "--get", "core.ignoreStat").strip() == "true"
    assert "core.ignoreStat is on in this repository" in _refuse_without_traces(root, base, capsys)


def test_985_unreadable_boolean_refuses_before_creation(tmp_path, capsys):
    root, base = _project(tmp_path)
    target = _file(tmp_path / "invalid.gitconfig", "[core]\nignoreStat = maybe\n")
    _include(root, "gitdir:**/.git/worktrees/**", target.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "could not be read" in err and target.name in err and "gitdir" in err.lower()


@pytest.mark.parametrize("pattern", ["lane/**", "release/**"])
def test_985_existing_onbranch_refusal_is_unchanged(tmp_path, capsys, pattern):
    root, base = _project(tmp_path)
    target = _file(tmp_path / "branch.gitconfig", "[core]\nignoreStat = true\n")
    _include(root, "onbranch:" + pattern, target.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert 'includeIf "onbranch:"' in err and "cannot be known before" in err


def test_985_nested_lane_onbranch_within_gitdir_is_refused(tmp_path, capsys):
    root, base = _project(tmp_path)
    setting = _file(tmp_path / "branch.gitconfig", "[core]\nignoreStat = true\n")
    outer = _file(tmp_path / "outer.gitconfig", f'[includeIf "onbranch:lane/**"]\npath = {setting.as_posix()}\n')
    _include(root, "gitdir:**/.git/worktrees/**", outer.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "ignoreStat" in err and "nothing was created" in err


@pytest.mark.parametrize("pattern", ["***", "lane/***", "lane/***/stat"])
def test_985_many_stars_match_git_and_refuse_nested_include(tmp_path, capsys, pattern):
    root, base = _project(tmp_path)
    setting = _file(tmp_path / "branch.gitconfig", "[core]\nignoreStat = true\n")
    original_head = _git(root, "symbolic-ref", "HEAD").strip()
    key = f"includeIf.onbranch:{pattern}.path"
    _config(root, key, setting.as_posix())
    try:
        subprocess.run(
            ["git", "-C", str(root), "symbolic-ref", "HEAD", "refs/heads/lane/stat"], check=True, capture_output=True
        )
        assert _git(root, "config", "--bool", "--get", "core.ignoreStat").strip() == "true"
    finally:
        subprocess.run(["git", "-C", str(root), "symbolic-ref", "HEAD", original_head], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(root), "config", "--unset-all", key], check=True, capture_output=True)
    outer = _file(tmp_path / "outer.gitconfig", f'[includeIf "onbranch:{pattern}"]\npath = {setting.as_posix()}\n')
    _include(root, "gitdir:**/.git/worktrees/**", outer.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "ignoreStat" in err and "nothing was created" in err


def test_985_matching_hasconfig_is_seen_by_main_check(tmp_path, capsys):
    root, base = _project(tmp_path)
    subprocess.run(
        ["git", "-C", str(root), "remote", "add", "origin", "https://example.invalid/team/repo"],
        check=True,
        capture_output=True,
    )
    target = _file(tmp_path / "remote.gitconfig", "[core]\nignoreStat = true\n")
    _include(root, "hasconfig:remote.*.url:https://example.invalid/**", target.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "core.ignoreStat is on in this repository" in err


def test_985_nested_other_branch_does_not_refuse(tmp_path, capsys):
    root, base = _project(tmp_path)
    setting = _file(tmp_path / "branch.gitconfig", "[core]\nignoreStat = true\n")
    outer = _file(tmp_path / "outer.gitconfig", f'[includeIf "onbranch:release/**"]\npath = {setting.as_posix()}\n')
    _include(root, "gitdir:**/.git/worktrees/**", outer.as_posix())
    wt = _assign(root, base, capsys)
    assert _git(wt, "config", "--bool", "--get", "core.ignoreStat").strip() != "true"


def test_985_nested_hasconfig_can_reach_lane_and_is_refused(tmp_path, capsys):
    root, base = _project(tmp_path)
    subprocess.run(
        ["git", "-C", str(root), "remote", "add", "origin", "https://example.invalid/team/repo"],
        check=True,
        capture_output=True,
    )
    setting = _file(tmp_path / "remote.gitconfig", "[core]\nignoreStat = true\n")
    outer = _file(
        tmp_path / "outer.gitconfig",
        f'[includeIf "hasconfig:remote.*.url:https://example.invalid/**"]\npath = {setting.as_posix()}\n',
    )
    _include(root, "gitdir:**/.git/worktrees/**", outer.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "ignoreStat" in err and "nothing was created" in err


def test_985_nested_branch_condition_uses_lane_not_current_branch(tmp_path, capsys):
    root, base = _project(tmp_path)
    subprocess.run(["git", "-C", str(root), "branch", "-m", "release/main"], check=True, capture_output=True)
    setting = _file(tmp_path / "branch.gitconfig", "[core]\nignoreStat = true\n")
    outer = _file(tmp_path / "outer.gitconfig", f'[includeIf "onbranch:release/**"]\npath = {setting.as_posix()}\n')
    _include(root, "gitdir:**/.git/worktrees/**", outer.as_posix())
    wt = _assign(root, base, capsys)
    assert _git(wt, "config", "--bool", "--get", "core.ignoreStat").strip() != "true"


def test_985_branch_patterns_agree_with_real_git(tmp_path):
    from agenttalk import cli

    root, _base = _project(tmp_path)
    subprocess.run(["git", "-C", str(root), "switch", "-c", "lane/stat"], check=True, capture_output=True)
    target = _file(tmp_path / "branch.gitconfig", "[core]\nignoreStat = true\n")
    for pattern in (
        "lane/**",
        "release/**",
        "lane/*",
        "lane/s?at",
        "lane/[!s]tat",
        "lane/[^s]tat",
        "lane/[[:digit:]]tat",
        "lane/[[:alpha:]]tat",
        "lane/[sS]tat",
        "lane/**/stat",
        "lane/",
    ):
        key = f"includeIf.onbranch:{pattern}.path"
        _config(root, key, target.as_posix())
        observed = _git(root, "config", "--bool", "--get", "core.ignoreStat").strip() == "true"
        assert cli._lane_branch_may_match(pattern, "lane/stat") == observed, pattern
        subprocess.run(["git", "-C", str(root), "config", "--unset-all", key], check=True, capture_output=True)


@pytest.mark.parametrize("scope", ["global", "environment"])
def test_985_include_from_other_scopes_is_checked(tmp_path, capsys, monkeypatch, scope):
    root, base = _project(tmp_path)
    target = _file(tmp_path / "danger.gitconfig", "[core]\nignoreStat = true\n")
    section = "gitdir:**/.git/worktrees/**"
    if scope == "global":
        config = _file(tmp_path / "global.gitconfig", f'[includeIf "{section}"]\npath = {target.as_posix()}\n')
        monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    else:
        monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
        monkeypatch.setenv("GIT_CONFIG_KEY_0", f"includeIf.{section}.path")
        monkeypatch.setenv("GIT_CONFIG_VALUE_0", target.as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "core.ignoreStat" in err and target.name in err


def test_985_nonmatching_hasconfig_does_not_refuse(tmp_path, capsys):
    root, base = _project(tmp_path)
    subprocess.run(
        ["git", "-C", str(root), "remote", "add", "origin", "https://example.invalid/team/repo"],
        check=True,
        capture_output=True,
    )
    setting = _file(tmp_path / "remote.gitconfig", "[core]\nignoreStat = true\n")
    _include(root, "hasconfig:remote.*.url:https://another.invalid/**", setting.as_posix())
    wt = _assign(root, base, capsys)
    assert _git(wt, "config", "--bool", "--get", "core.ignoreStat").strip() != "true"


def test_985_relative_command_scope_include_refuses_safely(tmp_path, capsys, monkeypatch):
    root, base = _project(tmp_path)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "includeIf.gitdir:**/.git/worktrees/**.path")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "unplaceable.gitconfig")
    err = _refuse_without_traces(root, base, capsys)
    assert "could not be checked" in err and "nothing was created" in err


@pytest.mark.parametrize("depth", [10, 11])
def test_985_nested_condition_depth_is_bounded(tmp_path, capsys, depth):
    root, base = _project(tmp_path)
    paths = [tmp_path / f"level-{i}.gitconfig" for i in range(depth)]
    for index, path in enumerate(paths):
        if index + 1 == depth:
            _file(path, "[core]\nignoreStat = true\n")
        else:
            _file(path, f'[includeIf "gitdir:**/.git/worktrees/**"]\npath = {paths[index + 1].as_posix()}\n')
    _include(root, "gitdir:**/.git/worktrees/**", paths[0].as_posix())
    err = _refuse_without_traces(root, base, capsys)
    assert "nothing was created" in err
    assert ("ignoreStat" if depth == 10 else "too deeply nested") in err


def test_985_unreadable_setting_in_other_branch_is_not_lane_setting(tmp_path, capsys):
    root, base = _project(tmp_path)
    subprocess.run(["git", "-C", str(root), "branch", "-m", "release/main"], check=True, capture_output=True)
    setting = _file(tmp_path / "bad-branch.gitconfig", "[core]\nignoreStat = maybe\n")
    outer = _file(tmp_path / "outer.gitconfig", f'[includeIf "onbranch:release/**"]\npath = {setting.as_posix()}\n')
    _include(root, "gitdir:**/.git/worktrees/**", outer.as_posix())
    wt = _assign(root, base, capsys)
    assert _git(wt, "config", "--bool", "--get", "core.ignoreStat").strip() != "true"
