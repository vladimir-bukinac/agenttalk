"""#1430: a setting in supervisor.json written the wrong way never switches on the most open choice.

A known setting with the wrong type starts nothing for the agent (or the helper reviewers) it belongs to, and the
message names the setting. An unknown name inside ephemeral_reviewers starts no helper; an unknown name elsewhere
only warns (bootstrap-check and doctor), and names that begin with _ are comments. Nothing here starts an agent or
the supervisor loop: the tests read the plan, the helper-reviewer admission, bootstrap-check and doctor.
"""

import copy
import json

import pytest
import test_ephemeral_reviewers as helpers
from test_supervisor import _HOOK_CODEX_CONFIG, NOW, _auth_marker, _clear_marker, _plan, _ready, _report, _snap

from agenttalk import doctor, ephemeral as eph, supervisor as sup

STARTS = (sup.RELAUNCH, sup.STUCK_RECOVER)


def _config(top: dict | None = None, **agent) -> dict:
    """One Claude agent, `worker`, with a manual restart request waiting: a valid file relaunches it."""
    worker = {"auto_restart": True, "cli": "claude", **agent}
    return {"root": "D:\\agenttalk-test-root", "agents": {"worker": worker}, **(top or {})}


def _relaunch_plan(config: dict) -> dict:
    state = {"agents": {"worker": _ready(backoff_next_epoch=NOW + 9999)}}
    return _plan(_report(restart_request=_auth_marker()), state, snapshot=_snap(cli="claude"), config=config)


def _helper_plan(config: dict) -> dict:
    plan = sup.plan_actions(helpers._report(helpers._marker()), {}, config, now_epoch=NOW, snapshot=[])
    return plan["launch_requests"]["lr-1"]


def _helper_config(**changes) -> dict:
    config = helpers._cfg()
    block = config["ephemeral_reviewers"]
    for key, value in changes.items():
        if value is _LEFT_OUT:
            block.pop(key)
        else:
            block[key] = value
    return config


_LEFT_OUT = object()


# Point 1: claude_permission_mode.


def test_a_valid_claude_permission_mode_still_starts_the_agent():
    """The control: the plan relaunches the agent in the mode that is written."""
    plan = _relaunch_plan(_config({"claude_permission_mode": "default"}))
    assert plan["action"] == sup.RELAUNCH and plan["perm_mode"] == "default", plan["reason"]


WRONG_FORMS = [["default"], 5, None, []]


@pytest.mark.parametrize("value", WRONG_FORMS, ids=["list", "number", "null", "empty-list"])
@pytest.mark.parametrize("level", ["top", "agent"])
def test_a_wrong_claude_permission_mode_starts_nothing_and_names_the_setting(level, value):
    """Before #1430 each of these gave bypassPermissions, the mode in which Claude asks nothing. A wrong value for one
    agent does not fall back to the value for all (here a valid "default")."""
    config = (
        _config({"claude_permission_mode": value})
        if level == "top"
        else _config({"claude_permission_mode": "default"}, claude_permission_mode=value)
    )
    plan = _relaunch_plan(config)
    assert plan["action"] not in STARTS, f"started in {plan['perm_mode']!r}: {plan['reason']}"
    assert "claude_permission_mode" in plan["reason"], plan["reason"]


@pytest.mark.parametrize("name", ["claude_permision_mode", "claude_permissions_mode", "Claude_Permission_Mode"])
@pytest.mark.parametrize("level", ["top", "agent"])
def test_a_misspelled_claude_permission_mode_starts_nothing(level, name):
    """A misspelled name leaves the real one out, and left out it means bypassPermissions."""
    config = _config({name: "default"}) if level == "top" else _config(**{name: "default"})
    plan = _relaunch_plan(config)
    assert plan["action"] not in STARTS, f"started in {plan['perm_mode']!r}: {plan['reason']}"
    assert name in plan["reason"], plan["reason"]


@pytest.mark.parametrize("name", ["codex_permission_mode", "claude_session_mode", "permission_mode"])
def test_only_a_near_copy_of_claude_permission_mode_blocks_other_unknown_names_warn(name):
    """The exception is for claude_permission_mode only: another unknown name, even a similar one, only warns."""
    config = _config({name: "default", "claude_permission_mode": "default"})
    assert _relaunch_plan(config)["action"] == sup.RELAUNCH
    assert [(agent, blocks) for agent, _text, blocks in sup.setting_problems(config)] == [(None, False)]


def test_a_running_agent_is_not_stopped_when_its_settings_become_wrong():
    """A mistake in the file blocks the next start; an agent that is running goes on. The control: with a valid file a
    stale agent with an activity hook is stopped and started again (stuck recovery)."""
    wrong = copy.deepcopy(_HOOK_CODEX_CONFIG)
    wrong["agents"]["worker"]["restart_budget"] = {"max_relaunches": "2"}
    stale, state = _report(heartbeat_stale=True), {"agents": {"worker": _ready(backoff_next_epoch=0)}}
    assert _plan(stale, state, config=_HOOK_CODEX_CONFIG)["action"] == sup.STUCK_RECOVER
    for report in (stale, _report()):  # stale, and healthy
        plan = _plan(report, copy.deepcopy(state), snapshot=_snap(), config=wrong)
        assert plan["action"] == sup.NONE and not plan["kill_first"] and not plan["kill_targets"], plan


# Point 2: ephemeral_reviewers.


def test_a_valid_helper_reviewer_block_still_starts_a_helper():
    """The control: a valid request under a valid block is launched."""
    assert _helper_plan(_helper_config())["action"] == eph.ACTION_LAUNCH


def test_a_left_out_allow_list_keeps_its_meaning_of_today():
    """A list that is left out on purpose still means "no limit", as before."""
    config = _helper_config(allowed_skills=_LEFT_OUT, allowed_roles=_LEFT_OUT, allowed_groups=_LEFT_OUT)
    assert _helper_plan(config)["action"] == eph.ACTION_LAUNCH


@pytest.mark.parametrize("value", ["false", "no", "off"])
def test_helper_reviewers_enabled_as_text_start_no_helper(value):
    """Before #1430 the text "false" switched the helpers ON, and they use the AI subscription."""
    plan = _helper_plan(_helper_config(enabled=value))
    assert plan["action"] == eph.ACTION_DENY and "ephemeral_reviewers.enabled" in plan["reason"], plan


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"allowed_skills": "review-code"}, "allowed_skills"),
        ({"allowed_skills": []}, "allowed_skills"),
        ({"allowed_skills": None}, "allowed_skills"),
        ({"allowed_skills": 5}, "allowed_skills"),
        ({"allowed_skills": ""}, "allowed_skills"),
        ({"allowed_roles": "reviewer"}, "allowed_roles"),
        ({"allowed_groups": 5}, "allowed_groups"),
        ({"allowed_skills": _LEFT_OUT, "allowed_skill": ["review-code"]}, "allowed_skill"),
    ],
    ids=["skills-text", "skills-empty", "skills-null", "skills-number", "skills-empty-text", "roles-text",
         "groups-number", "skills-misspelled"],
)  # fmt: skip
def test_a_wrong_or_misspelled_allow_list_starts_no_helper(changes, named):
    """Before #1430 each of these meant "no limit at all"."""
    plan = _helper_plan(_helper_config(**changes))
    assert plan["action"] == eph.ACTION_DENY and f"ephemeral_reviewers.{named}" in plan["reason"], plan


# Point 1: auto_restart.


def _agent_plan(auto_restart) -> dict:
    config = _config()
    if auto_restart is _LEFT_OUT:
        config["agents"]["worker"].pop("auto_restart")
    else:
        config["agents"]["worker"]["auto_restart"] = auto_restart
    report = _report(restart_request=_auth_marker())
    return sup.plan_actions(report, {"agents": {"worker": _ready()}}, config, now_epoch=NOW, snapshot=[])["agents"]


@pytest.mark.parametrize("value", ["false", "no", None])
def test_auto_restart_as_text_starts_nothing_for_that_agent(tmp_path, value):
    """Before #1430 the plan took the agent in (and relaunched it) while bootstrap-check said it would not. Fix
    round 1: the supervisor's plan names the refusal too, instead of leaving the agent out without a word."""
    config = _config()
    config["agents"]["worker"]["auto_restart"] = value
    plan = _agent_plan(value)
    assert plan["worker"]["action"] not in STARTS and plan["worker"]["state"] == "SETTING_REFUSED", plan
    assert "agents.worker.auto_restart" in plan["worker"]["reason"], plan
    store = helpers._store(tmp_path)
    config["agents"]["dev"] = config["agents"].pop("worker")
    rows = sup.bootstrap_check(store, now_epoch=NOW, supervisor_config=config)["checks"]
    assert any(r["status"] == "error" and "agents.dev.auto_restart" in r["detail"] for r in rows), rows


@pytest.mark.parametrize("value", [False, _LEFT_OUT], ids=["false", "left-out"])
def test_auto_restart_false_or_left_out_keeps_the_agent_out_of_the_plan_as_today(value):
    assert "worker" not in _agent_plan(value)


# Point 3: unknown names elsewhere only warn.


def test_an_unknown_name_warns_in_bootstrap_check_and_doctor_and_the_start_goes_on(tmp_path):
    top = {"colour": "blue", "_note": "a comment"}
    plan = _relaunch_plan(_config(top, shade="green", _why="a comment"))
    assert plan["action"] == sup.RELAUNCH, plan["reason"]

    store = helpers._store(tmp_path)
    config = _config(top, shade="green", _why="a comment")
    config["agents"]["dev"] = config["agents"].pop("worker")
    rows = sup.bootstrap_check(store, now_epoch=NOW, supervisor_config=config)["checks"]
    warned = [r["detail"] for r in rows if r["status"] == "warn" and "not a setting" in r["detail"]]
    assert any("colour" in d for d in warned) and any("agents.dev.shade" in d for d in warned), rows
    assert not any(r["status"] == "error" and "not a setting" in r["detail"] for r in rows), rows
    assert not any("_note" in r["detail"] or "_why" in r["detail"] for r in rows), rows

    (store.dir / "supervisor.json").write_text(json.dumps(config), encoding="utf-8")
    checks = [c for c in doctor.run(tmp_path).checks if "colour" in (c.details or "")]
    assert checks and checks[0].status == "warn" and "agents.dev.shade" in checks[0].details, checks
    assert "_note" not in checks[0].details and "_why" not in checks[0].details


# Point 4: the limits written as text.


@pytest.mark.parametrize(
    ("top", "agent", "named"),
    [
        ({"restart_budget": {"max_relaunches": "2"}}, {}, "restart_budget.max_relaunches"),
        ({"restart_budget": {"window_seconds": "3600"}}, {}, "restart_budget.window_seconds"),
        ({}, {"restart_budget": {"max_relaunches": "2"}}, "agents.worker.restart_budget.max_relaunches"),
        ({"restart_budget": "4"}, {}, "restart_budget"),
    ],
    ids=["top-max-relaunches", "top-window", "agent-max-relaunches", "top-block-text"],
)
def test_a_restart_budget_written_as_text_starts_nothing(top, agent, named):
    """Before #1430 this quietly became the default budget (4 relaunches an hour), seen in the code only."""
    plan = _relaunch_plan(_config(copy.deepcopy(top), **copy.deepcopy(agent)))
    assert plan["action"] not in STARTS and named in plan["reason"], plan["reason"]


@pytest.mark.parametrize("limit", ["max_concurrent", "max_per_hour", "max_per_day"])
def test_a_helper_limit_written_as_text_starts_no_helper(limit):
    """Before #1430 "2" quietly became the default (1 at a time, 4 an hour, 16 a day), seen in the code only."""
    plan = _helper_plan(_helper_config(**{limit: "2"}))
    assert plan["action"] == eph.ACTION_DENY and f"ephemeral_reviewers.{limit}" in plan["reason"], plan


# Fix round 1: the two other helper limits and the revision pin of the supervise --init template.

_WRONG_HELPER_FORMS = {"default_timeout_seconds": "60", "max_prompt_bytes": "1000", "current_revision": 5}


@pytest.mark.parametrize(
    ("setting", "ask"),
    [
        ("default_timeout_seconds", {"timeout_seconds": 1000}),
        ("max_prompt_bytes", {"prompt": "x" * 5000}),
        ("current_revision", {}),
    ],
)
def test_a_helper_limit_or_revision_pin_written_the_wrong_way_starts_no_helper(setting, ask):
    """Before fix round 1 the text "60" became 1800 seconds and "1000" became 12000 bytes, so this longer or larger
    request was admitted; a revision pin that is not text switched the pin off."""
    config = _helper_config(**{setting: _WRONG_HELPER_FORMS[setting]})
    plan = sup.plan_actions(helpers._report(helpers._marker(**ask)), {}, config, now_epoch=NOW, snapshot=[])
    reason = plan["launch_requests"]["lr-1"]["reason"]
    assert plan["launch_requests"]["lr-1"]["action"] == eph.ACTION_DENY, reason
    assert f"ephemeral_reviewers.{setting}" in reason, reason


@pytest.mark.parametrize("pin", [None, helpers.SHA], ids=["null", "the-revision"])
def test_a_revision_pin_left_empty_or_written_as_text_still_starts_a_helper(pin):
    """The control: null (what supervise --init writes) and a revision written as text are valid."""
    assert _helper_plan(_helper_config(current_revision=pin))["action"] == eph.ACTION_LAUNCH


def test_bootstrap_check_and_doctor_name_the_helper_limits_written_the_wrong_way(tmp_path):
    store = helpers._store(tmp_path)
    config = _helper_config(**_WRONG_HELPER_FORMS)
    rows = sup.bootstrap_check(store, now_epoch=NOW, supervisor_config=config)["checks"]
    errors = " ".join(r["detail"] for r in rows if r["status"] == "error")
    assert all(f"ephemeral_reviewers.{name}" in errors for name in _WRONG_HELPER_FORMS), rows

    (store.dir / "supervisor.json").write_text(json.dumps(config), encoding="utf-8")
    checks = [c for c in doctor.run(tmp_path).checks if c.name == "supervisor_settings"]
    assert checks and checks[0].status == "error", checks
    assert all(f"ephemeral_reviewers.{name}" in checks[0].details for name in _WRONG_HELPER_FORMS), checks


# Fix round 2: every true/false setting of an agent (zteam's three conditions on #1430).

_AGENT_SWITCHES = [
    "auto_restart_protected",
    "activity_hook",
    "requires_brain_pid",
    "codex_home_isolation",
    "allow_launcher_self",
    "wrapped",
    "allow_low_stuck_after",
    "turn_watchdog.enabled",
    "turn_watchdog.allow_low_turn_elapsed",
]


def _with(config: dict, setting: str, value) -> dict:
    config = copy.deepcopy(config)
    entry = config["agents"]["worker"]
    block, _, key = setting.rpartition(".")
    (entry.setdefault(block, {}) if block else entry)[key] = value
    return config


def test_a_stale_agent_whose_activity_hook_is_the_text_false_is_not_stopped_and_restarted():
    """Before fix round 2 the text "false" counted as an installed hook, so a stale agent the operator left without one
    was stopped and started again (stuck recovery). With the value false it is only warned about."""
    stale, state = _report(heartbeat_stale=True), {"agents": {"worker": _ready(backoff_next_epoch=0)}}
    plan = _plan(stale, state, snapshot=_snap(), config=_with(_HOOK_CODEX_CONFIG, "activity_hook", "false"))
    assert plan["action"] != sup.STUCK_RECOVER and not plan["kill_first"] and not plan["kill_targets"], plan
    assert plan["state"] == "SETTING_REFUSED" and "agents.worker.activity_hook" in plan["reason"], plan


def test_a_codex_start_gets_the_hook_trust_bypass_only_for_a_real_true():
    """Before fix round 2 the text "false" added --dangerously-bypass-hook-trust to a Codex start, and the plan
    relaunched that agent with it."""
    flag = "--dangerously-bypass-hook-trust"
    assert flag in sup.session_args("codex", "fresh", None, {"cli": "codex", "activity_hook": True})
    assert flag not in sup.session_args("codex", "fresh", None, {"cli": "codex", "activity_hook": "false"})
    plan = _relaunch_plan(_with(_config(cli="codex"), "activity_hook", "false"))
    assert plan["action"] not in STARTS and flag not in (plan.get("session_args") or []), plan


def test_allow_launcher_self_as_the_text_false_starts_nothing_and_names_the_setting():
    """The text "false" let the launcher itself count as the agent, which changes which process is watched and
    stopped."""
    plan = _relaunch_plan(_with(_config(cli="codex"), "allow_launcher_self", "false"))
    assert plan["action"] not in STARTS and "agents.worker.allow_launcher_self" in plan["reason"], plan


def test_a_running_agent_with_wrapped_as_the_text_true_keeps_running_and_only_a_new_start_waits():
    """zteam's condition 1: "wrapped": "true" works today, and somebody may have it in their file. After the upgrade
    the agent that runs is neither stopped nor restarted; the supervisor names the setting, and nothing new is started
    for that agent until the file says true."""
    config = _with(_HOOK_CODEX_CONFIG, "wrapped", "true")
    state = {"agents": {"worker": _ready(backoff_next_epoch=0)}}
    for report in (_report(), _report(heartbeat_stale=True), _report(restart_request=_auth_marker())):
        plan = _plan(report, copy.deepcopy(state), snapshot=_snap(), config=config)
        assert plan["action"] == sup.NONE and not plan["kill_first"] and not plan["kill_targets"], plan
        assert plan["state"] == "SETTING_REFUSED" and "agents.worker.wrapped" in plan["reason"], plan


@pytest.mark.parametrize("setting", ["auto_restart", *_AGENT_SWITCHES])
def test_the_message_names_the_agent_the_setting_and_the_value_and_says_how_to_write_it(setting):
    """zteam's condition 2: the message makes the repair easy."""
    rows = sup.setting_problems(_with(_config(), setting, "false"))
    texts = [text for agent, text, blocks in rows if blocks and agent == "worker"]
    assert len(texts) == 1, rows
    assert texts[0] == (
        f'agents.worker.{setting} has the wrong form "false"; nothing is started for worker; '
        "write true or false without quotation marks"
    )


def test_everything_agenttalk_writes_itself_passes_the_rule():
    """zteam's condition 3: the file `supervise --init` writes, with its two sample agents, and the one the lead
    set-up brief has the lead write for Codex on Linux or macOS, start everything they name."""
    assert sup.setting_problems(json.loads(sup.CONFIG_TEMPLATE)) == []
    assert sup.setting_problems({"reply_shell": "bash"}) == []


# zteam's read of 451a5d9c, point 1: a wrong number neither blocks a harmless clear nor hides a deliberate stop.


def _window_as_text() -> dict:
    config = copy.deepcopy(_HOOK_CODEX_CONFIG)
    config["restart_budget"] = {"window_seconds": "60"}
    return config


def test_an_authorised_clear_of_the_restart_limit_goes_through_despite_a_wrong_number():
    """Clearing the limit starts nothing, so it goes first; the next start still waits for the file to be fixed."""
    held = _ready(restart_budget_relaunches=[NOW - 10] * 4, restart_budget_hold={"count": 4, "notified_epoch": NOW})
    plan = _plan(
        _report(heartbeat_stale=True, restart_request=_clear_marker()),
        {"agents": {"worker": held}},
        snapshot=_snap(),
        config=_window_as_text(),
    )
    assert (plan["action"], plan["state"], plan["clear_marker"]) == (sup.CLEAR_MARKER, "RESTART_BUDGET_CLEARED", "rr-c")
    later = _plan(
        _report(heartbeat_stale=True),
        {"agents": {"worker": plan["next_state"]}},
        now=NOW + 60,
        snapshot=_snap(),
        config=_window_as_text(),
    )
    assert (later["action"], later["state"]) == (sup.NONE, "SETTING_REFUSED"), later


def test_an_agent_stopped_on_purpose_stays_stood_down_despite_a_wrong_number():
    report = _report(heartbeat_stale=True, lead_loop_exit={"state": "stood_down"})
    plan = _plan(report, {"agents": {"worker": _ready()}}, snapshot=_snap(), config=_window_as_text())
    assert (plan["action"], plan["state"]) == (sup.NONE, "LEAD_LOOP_STOOD_DOWN"), plan
    assert "restart_budget.window_seconds" in plan["reason"]
    seen = sup.project_coordination_availability("worker", report["agents"]["worker"], plan, {})
    assert seen["subtype"] == "stood_down", seen


# Point 2: the health timing names also work inside one agent's entry (resolve_health_timing).


def test_health_timing_inside_one_agent_is_not_called_ignored():
    config = _config(health_ttl_seconds=19, health_heartbeat_skew_seconds=7)
    assert sup.resolve_health_timing(config, config["agents"]["worker"]) == {
        "ttl_seconds": 19.0,
        "heartbeat_skew_seconds": 7.0,
    }
    assert sup.setting_problems(config) == []


# Point 3: a similar name beside the right one only warns.


@pytest.mark.parametrize("level", ["top", "agent"])
def test_a_similar_name_beside_the_right_claude_permission_mode_only_warns(level):
    names = {"claude_permission_mode": "default", "claude_permission_mode_old": "default"}
    config = _config(names) if level == "top" else _config(**names)
    assert _relaunch_plan(config)["action"] == sup.RELAUNCH
    assert [blocks for _agent, _text, blocks in sup.setting_problems(config)] == [False]


# Point 4: one planning round checks the file once, however many agents it has.


def test_one_planning_round_checks_the_settings_once(monkeypatch):
    calls = []
    real = sup.setting_problems
    monkeypatch.setattr(sup, "setting_problems", lambda config: calls.append(1) or real(config))
    names = [f"w{i}" for i in range(20)]
    config = {"root": "D:\\agenttalk-test-root", "agents": {n: {"auto_restart": True, "cli": "claude"} for n in names}}
    report = _report()
    report["agents"] = dict.fromkeys(names, report["agents"]["worker"])
    assert len(sup.plan_actions(report, {}, config, now_epoch=NOW, snapshot=[])["agents"]) == 20
    assert len(calls) == 1


# Point 5: a name is shown the same safe way as a value.


@pytest.mark.parametrize("level", ["top", "agent"])
def test_a_line_break_in_an_unknown_name_is_not_printed_as_it_is(level):
    config = _config({"bad\nname": 1}) if level == "top" else _config(**{"bad\nname": 1})
    (text,) = [text for _agent, text, _blocks in sup.setting_problems(config)]
    assert "\n" not in text and "bad\\nname" in text, text
