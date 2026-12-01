"""Tests for scratch.py - per-seat scratch root resolution (#148)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agenttalk import scratch


def _init_project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / ".agenttalk").mkdir(parents=True)
    return project


def test_default_root_is_sibling_atk_scratch(tmp_path):
    project = _init_project(tmp_path)
    assert scratch.resolve_scratch_root(project) == tmp_path / "atk-scratch"


def test_no_config_file_uses_default(tmp_path):
    # No .agenttalk/ at all - resolution must not raise.
    project = tmp_path / "unconfigured"
    project.mkdir()
    assert scratch.resolve_scratch_root(project) == tmp_path / "atk-scratch"


def test_corrupt_config_stops_resolution(tmp_path):
    project = _init_project(tmp_path)
    (project / ".agenttalk" / "config.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(OSError, match="scratch settings"):
        scratch.resolve_scratch_root(project)


@pytest.mark.parametrize("problem", ["unreadable", "malformed", "deep", "[]", '{"scratch":5}', '{"scratch":[]}',
                                     '{"scratch":null}', '{"scratch":""}'])
@pytest.mark.parametrize("subcommand", ["root", "store"])
def test_bad_settings_stop_scratch_creation(tmp_path, monkeypatch, capsys, problem, subcommand):
    from agenttalk.cli import main

    project = _init_project(tmp_path)
    config = project / ".agenttalk" / "config.json"
    configured = tmp_path / "configured"
    config.write_text(json.dumps({"scratch": {"root": str(configured)}}), encoding="utf-8")
    if problem != "unreadable":
        config.write_text("{" if problem == "malformed" else "["*30000 + "]"*30000 if problem == "deep" else problem)
    else:
        read = Path.read_text
        def fail(path, *args, **kwargs):
            if path == config:
                raise PermissionError("test read failure")
            return read(path, *args, **kwargs)
        monkeypatch.setattr(Path, "read_text", fail)
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", str(tmp_path))
    assert main(["--root", str(project), "scratch", subcommand, "--for", "dev"]) == 2
    assert "scratch settings" in capsys.readouterr().err
    assert not configured.exists() and not (tmp_path / "atk-scratch").exists()
    with pytest.raises(OSError, match="scratch settings"):
        scratch.agent_scratch_dir(project, "dev")


def test_janitor_config_uses_one_settings_read(tmp_path, monkeypatch):
    from agenttalk import janitor

    project = _init_project(tmp_path)
    config = project / ".agenttalk" / "config.json"
    config.write_text(json.dumps({"scratch": {"root": str(tmp_path / "custom"), "keep_days": 7,
                                            "foreign": ["keep"], "default_branches": ["protected"]}}))
    read, calls = Path.read_text, []
    def once(path, *args, **kwargs):
        if path == config:
            calls.append(path)
            if len(calls) > 1:
                raise OSError("second settings read")
        return read(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", once)
    cfg = janitor.JanitorConfig.load(project)
    assert len(calls) == 1 and cfg.keep_days == 7 and cfg.scratch_root == tmp_path / "custom"
    assert cfg.foreign == ["keep"] and cfg.default_branches == ["protected"]


def test_uncertain_missing_settings_are_not_defaults(tmp_path, monkeypatch):
    project = _init_project(tmp_path)
    config = project / ".agenttalk" / "config.json"
    config.write_text("{}")
    read = Path.read_text
    def missing(path, *args, **kwargs):
        if path == config:
            raise FileNotFoundError("test ambiguous absence")
        return read(path, *args, **kwargs)
    monkeypatch.setattr(Path, "read_text", missing)
    with pytest.raises(OSError, match="scratch settings"):
        scratch.resolve_scratch_root(project)


def test_scratch_settings_fence_refusal_is_preserved(tmp_path, monkeypatch):
    from agenttalk import store

    project = _init_project(tmp_path)
    monkeypatch.setenv("AGENTTALK_STORE_FENCE", str(tmp_path / "other"))
    monkeypatch.setenv("AGENTTALK_STORE_FENCE_REPORT", str(tmp_path / "own-report.txt"))
    from agenttalk.cli import main
    assert main(["--root", str(project), "scratch", "root", "--for", "dev"]) == 2
    with pytest.raises(store.StoreFenceError):
        store.check_store_fence(project)
    assert str(project) in (tmp_path / "own-report.txt").read_text()


def test_short_form_string_config(tmp_path):
    project = _init_project(tmp_path)
    custom = tmp_path / "custom-scratch"
    (project / ".agenttalk" / "config.json").write_text(
        json.dumps({"scratch": str(custom)}), encoding="utf-8"
    )
    assert scratch.resolve_scratch_root(project) == custom.resolve()


def test_long_form_dict_config(tmp_path):
    project = _init_project(tmp_path)
    custom = tmp_path / "custom-scratch"
    (project / ".agenttalk" / "config.json").write_text(
        json.dumps({"scratch": {"root": str(custom), "keep_days": 7}}), encoding="utf-8"
    )
    assert scratch.resolve_scratch_root(project) == custom.resolve()
    assert scratch.resolve_keep_days(project) == 7


def test_keep_days_defaults_when_absent(tmp_path):
    project = _init_project(tmp_path)
    assert scratch.resolve_keep_days(project) == scratch.DEFAULT_KEEP_DAYS


def test_task_scratch_dir_creates_agent_and_task_dirs(tmp_path):
    project = _init_project(tmp_path)
    path = scratch.task_scratch_dir(project, "dev-2", "task148")
    assert path == tmp_path / "atk-scratch" / "dev-2" / "task148"
    assert path.is_dir()


def test_task_scratch_dir_defaults_task_to_default(tmp_path):
    project = _init_project(tmp_path)
    path = scratch.task_scratch_dir(project, "dev-2", None)
    assert path.name == "default"


def test_agent_scratch_dir_without_create(tmp_path):
    project = _init_project(tmp_path)
    path = scratch.agent_scratch_dir(project, "dev-2", create=False)
    assert not path.exists()
    assert path == tmp_path / "atk-scratch" / "dev-2"


@pytest.mark.parametrize("bad", ["", "..", "a/b", "a\\b", "-leading-dash", ".leading-dot"])
def test_validate_segment_rejects_unsafe_names(bad):
    with pytest.raises(ValueError):
        scratch.validate_segment(bad, label="agent name")


def test_validate_segment_accepts_safe_names():
    assert scratch.validate_segment("dev-2_task.148", label="agent name") == "dev-2_task.148"
