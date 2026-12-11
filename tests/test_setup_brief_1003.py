"""The first-team instructions must give safe, usable choices."""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from agenttalk import cli
from agenttalk.store import Store

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
BRIEF = (ROOT / "docs/LEAD-SETUP-BRIEF.md").read_text(encoding="utf-8")


def section(text: str, start: str, end: str) -> str:
    return " ".join(text.split(start, 1)[1].split(end, 1)[0].lower().split())


def test_readme_offers_alternative_setup_routes():
    text = section(README, "## Get started", "Once the team runs")
    assert "choose one route" in text
    assert "manual" in text and "brief" in text and "do not also" in text
    tag = re.search(r"agenttalk\.git@(v\d+\.\d+\.\d+)", README).group(1)
    assert f"/blob/{tag}/docs/LEAD-SETUP-BRIEF.md" in README


def test_existing_store_decision_is_explicit():
    text = section(BRIEF, "### 2c.", "```powershell")
    for phrase in ("parent", "join", "roster", "owner", "move aside", "outside", "another folder", "skip the init"):
        assert phrase in text
    assert "do not delete" in text
    assert "do not use `init --force`" in text
    assert "if init suggests --force, stop and ask your human" in text


def test_joining_preserves_the_existing_team():
    text = section(BRIEF, "### 2c.", "```powershell")
    assert "after joining, stop and ask your human and the store's owner which of steps 3 to 5 apply" in text
    assert "never change the existing lead, contact or roles" in text
    assert "add only your own missing names with `roster add`" in text
    assert "do not overwrite existing scripts" in text


def test_tools_are_available_in_the_launch_environment():
    text = section(BRIEF, '"Not found" is not', "**Signed in")
    for phrase in ("full path", "$codex", "--cli codex", "portable", "path", "start script", "git --version"):
        assert phrase in text
    assert "`codex_bin`" in text and "%userprofile%\\.local\\bin" in text and "~/.local/bin" in text


def test_portable_git_path_examples_are_local_to_each_script():
    windows = BRIEF.split("### 5b.", 1)[1].split("### 5c.", 1)[0]
    unix = BRIEF.split("### 5c.", 1)[1].split("### 5d.", 1)[0]
    assert "$env:PATH = '<portable Git folder>;' + $env:PATH" in windows
    assert 'export PATH="<portable Git folder>:$PATH"' in unix


def test_separate_account_access_check_is_not_a_guarantee():
    for start, end in (("## Step 1.", "Then, **inside"), ("**Options to offer", "> **Tell your human:**")):
        text = section(BRIEF, start, end)
        for phrase in ("shared drives", "read or write", "inherited", "not proof of isolation"):
            assert phrase in text
        assert "do not change" in text
        assert "every signed-in user" in text


def test_current_release_comes_from_readme_and_record_stays_historical():
    text = section(BRIEF, "**Covers:**", "## Run the first-team wizard")
    assert "release tag" in text and "readme" in text and "--version" in text and "--help" in text
    assert "if it does not say `0.101.1`" not in text
    assert "older release" in text and "historical" in BRIEF.lower()
    assert "what this brief was checked against" in text


def test_documented_command_shapes_parse():
    parser = cli.build_parser()
    commands = BRIEF.split("### 2c.", 1)[1].split("Since 0.101.1", 1)[0]
    shown = re.findall(r"-m agenttalk (.+)", commands)
    init = parser.parse_args(shlex.split(shown[0]))
    status = parser.parse_args(shlex.split(shown[1]))
    assert init.path == "<team>" and init.agents == "lead,builder-1,builder-2,reviewer"
    assert status.root == "<team>"
    args = parser.parse_args(
        ["wrap", "--for", "reviewer", "--cli", "codex", "--loop", "--", "C:/tools with spaces/codex.exe"]
    )
    assert args.cmd[-1] == "C:/tools with spaces/codex.exe"


def test_init_existing_store_keeps_roster_and_rejects_nested(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    assert cli.main(["init", "--path", str(tmp_path), "--agents", "first", "--no-packs"]) == 0
    assert cli.main(["init", "--path", str(tmp_path), "--agents", "second", "--no-packs"]) == 0
    assert Store(tmp_path).load_config()["agents"] == ["first"]
    child = tmp_path / "child"
    assert cli.main(["init", "--path", str(child), "--agents", "second", "--no-packs"]) == 2
    assert not (child / ".agenttalk").exists()
    capsys.readouterr()


def test_python_child_finds_git_on_its_supplied_path(tmp_path):
    """Check PATH lookup in a child, without claiming to run a team start script."""
    portable = tmp_path / "portable tools"
    portable.mkdir()
    fake_git = portable / ("git.cmd" if os.name == "nt" else "git")
    fake_git.write_text("@echo off\r\n" if os.name == "nt" else "#!/bin/sh\n", encoding="utf-8")
    if os.name != "nt":
        fake_git.chmod(0o755)
    child_env = {"PATH": str(portable)}
    if os.name == "nt":
        child_env.update(SystemRoot=os.environ["SystemRoot"], PATHEXT=".COM;.EXE;.BAT;.CMD")
    code = "import shutil,sys; sys.exit(0 if shutil.which('git') else 1)"
    command = [sys.executable, "-c", code]
    assert subprocess.run(command, env=child_env, check=False).returncode == 0
    child_env["PATH"] = str(tmp_path)
    assert subprocess.run(command, env=child_env, check=False).returncode == 1
