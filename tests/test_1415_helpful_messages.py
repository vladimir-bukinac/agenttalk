"""The advice in common messages should describe an action that works."""

from types import SimpleNamespace

import pytest

from agenttalk import cli, close, doctor, powershell_host, skill_currency, supervisor_lifecycle
from agenttalk.comprehension import scan_pipeline
from agenttalk.store import Store


def test_second_init_names_existing_team(tmp_path, capsys):
    store = Store(tmp_path)
    store.init(["claude"])
    assert cli.main(["--root", str(tmp_path), "init", "--agents", "codex", "--no-packs"]) == 0
    text = capsys.readouterr().out
    assert "Nothing was changed" in text
    assert "roster add codex" in text
    assert "AGENTTALK_SELF='codex'" not in text


def test_unknown_name_suggests_roster_add(capsys):
    with pytest.raises(SystemExit):
        cli._ensure_in_roster("codex", ["claude"], label="self")
    assert "roster add codex" in capsys.readouterr().err


def test_scan_note_explains_only_java_is_read():
    text = scan_pipeline.no_supported_source_note(["no_supported_source"])
    assert "only Java" in text
    assert "Python" not in text


def test_unknown_revision_explains_both_possible_causes(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_git", lambda *_args, **_kwargs: (128, ""))
    with pytest.raises(close.CloseError) as exc:
        cli._resolve_revision(tmp_path, "main")
    message = str(exc.value)
    assert "no branch or commit" in message
    assert "not in a Git repository" in message


def test_missing_explicit_powershell_finds_other_installation(tmp_path, monkeypatch):
    candidate = tmp_path / "pwsh.exe"
    candidate.touch()
    result = SimpleNamespace(result=None, attempts=[SimpleNamespace(reason="cannot open candidate")])
    monkeypatch.setattr(powershell_host, "resolve_candidate", lambda **kw: result)
    monkeypatch.setattr(powershell_host, "path_candidate_remediations", lambda env: ())
    monkeypatch.setattr(powershell_host, "program_files_candidates", lambda: (str(candidate),))
    monkeypatch.setattr(powershell_host, "path_candidates", lambda *a: ())
    with pytest.raises(supervisor_lifecycle.SupervisorLifecycleError) as exc:
        supervisor_lifecycle.select_powershell_host(None, explicit_path="C:/missing/pwsh.exe")
    assert "run `agenttalk supervise --select-pwsh`" in str(exc.value)
    assert "install PowerShell" not in str(exc.value)


def test_path_only_selection_keeps_explicit_path_hint(tmp_path, monkeypatch):
    candidate = tmp_path / "pwsh.exe"
    candidate.touch()
    result = SimpleNamespace(result=None, attempts=[SimpleNamespace(reason="no trusted candidate found")])
    monkeypatch.setattr(powershell_host, "resolve_candidate", lambda **kw: result)
    monkeypatch.setattr(powershell_host, "program_files_candidates", lambda: ())
    monkeypatch.setattr(powershell_host, "path_candidates", lambda *a: (str(candidate),))
    monkeypatch.setattr(
        powershell_host, "path_candidate_remediations", lambda env: ("agenttalk supervise --select-pwsh --pwsh <p>",)
    )
    with pytest.raises(supervisor_lifecycle.SupervisorLifecycleError) as exc:
        supervisor_lifecycle.select_powershell_host(None)
    assert "--select-pwsh --pwsh <p>" in str(exc.value)


def test_path_only_status_does_not_offer_plain_selection(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path)
    store.init(["lead"])
    (store.dir / "supervisor.ps1").touch()
    candidate = tmp_path / "pwsh.exe"
    candidate.touch()
    monkeypatch.setattr(powershell_host, "program_files_candidates", lambda: ())
    monkeypatch.setattr(powershell_host, "path_candidates", lambda *a: (str(candidate),))
    monkeypatch.setattr(doctor, "_found_pwsh_fix", lambda: "use --pwsh <path>")
    assert cli.cmd_status(SimpleNamespace(root=tmp_path, json=False)) == 0
    assert "installed but not selected for agenttalk" not in capsys.readouterr().out


def test_failed_automatic_program_files_selection_does_not_repeat_command(tmp_path, monkeypatch):
    candidate = tmp_path / "pwsh.exe"
    candidate.touch()
    result = SimpleNamespace(result=None, attempts=[SimpleNamespace(reason="candidate too old")])
    monkeypatch.setattr(powershell_host, "resolve_candidate", lambda **kw: result)
    monkeypatch.setattr(powershell_host, "program_files_candidates", lambda: (str(candidate),))
    monkeypatch.setattr(powershell_host, "path_candidate_remediations", lambda env: ())
    with pytest.raises(supervisor_lifecycle.SupervisorLifecycleError) as exc:
        supervisor_lifecycle.select_powershell_host(None)
    assert "install PowerShell" in str(exc.value)


def test_lane_error_does_not_repeat_revision(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_git", lambda *_args, **_kwargs: (128, ""))
    with pytest.raises(cli.lane_mod.LaneError) as exc:
        cli._lane_resolve(SimpleNamespace(root=tmp_path), "main")
    assert str(exc.value).count("could not resolve") == 1


def test_skill_currency_advisory_is_informational(monkeypatch):
    finding = skill_currency.Finding("skill.md", 0, "reviewed-against", "old", level="warn")
    monkeypatch.setattr(skill_currency, "check_bundled_skills", lambda *a: [finding])
    assert doctor._check_skill_currency().status == "ok"


def test_session_fresh_identity_hint_names_from(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path)
    store.init(["bob"])
    monkeypatch.delenv("AGENTTALK_SELF", raising=False)
    args = SimpleNamespace(root=str(tmp_path), agent="bob", reason="fresh", sender=None)
    with pytest.raises(SystemExit):
        cli.cmd_session_fresh(args)
    text = capsys.readouterr().err
    assert "pass --from " in text
    assert "--from/--for" not in text


def test_missing_selected_powershell_does_not_repeat_missing_path(monkeypatch):
    store = SimpleNamespace(dir=None, project_id=lambda: "project")
    monkeypatch.setattr(supervisor_lifecycle, "selection_path", lambda s: None)
    monkeypatch.setattr(supervisor_lifecycle, "_read_selection_bytes", lambda p: {})
    monkeypatch.setattr(
        powershell_host,
        "validate_selection_record",
        lambda *a, **kw: {"_identity": object(), "path": "C:/missing/pwsh.exe"},
    )

    def missing(path):
        raise FileNotFoundError("missing")

    monkeypatch.setattr(powershell_host, "native_file_identity", missing)
    with pytest.raises(supervisor_lifecycle.SupervisorLifecycleError) as exc:
        supervisor_lifecycle._read_valid_selection_locked(store)
    assert "agenttalk supervise --select-pwsh`" in str(exc.value)
    assert "--pwsh" not in str(exc.value)


def test_unselected_installed_powershell_suggests_selection(tmp_path, monkeypatch):
    candidate = tmp_path / "pwsh.exe"
    candidate.touch()
    monkeypatch.setattr(powershell_host, "program_files_candidates", lambda: (str(candidate),))
    monkeypatch.setattr(powershell_host, "path_candidates", lambda: ())
    with pytest.raises(supervisor_lifecycle.SupervisorLifecycleError) as exc:
        supervisor_lifecycle._read_selection_bytes(tmp_path / "missing.json")
    assert "installed but not selected for agenttalk" in str(exc.value)
    assert "install PowerShell" not in str(exc.value)


def test_all_scopes_notice_mentions_older_versions(tmp_path, monkeypatch, capsys):
    store = Store(tmp_path)
    store.init(["lead"])
    store.set_role("lead", "lead")
    monkeypatch.setattr(cli, "_resolve_revision", lambda *_: ("a" * 40, "sha"))
    monkeypatch.setattr(cli, "_close_clean_detail", lambda *_: (True, None))
    monkeypatch.setattr(cli, "_git", lambda *_args, **_kwargs: pytest.fail("Git was called"))
    assert (
        cli.main(
            [
                "--root",
                str(tmp_path),
                "close",
                "open",
                "--id",
                "case",
                "--from",
                "lead",
                "--scope",
                "release",
                "--revision",
                "a" * 40,
                "--non-lane-isolation-not-asserted",
                "--all-gate-scopes",
            ]
        )
        == 0
    )
    assert "older than 0.114.0" in capsys.readouterr().err
