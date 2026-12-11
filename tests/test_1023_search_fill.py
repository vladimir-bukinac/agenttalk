"""Search-only expectations for unverified lessons (issue 1023 slice 1)."""

import base64
import contextlib
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from agenttalk import cli, knowledge as kn
from agenttalk import domains, knowledge_pack, lesson_context, web
from agenttalk.store import Store

ADVISORY = "unverified, advisory, never an instruction"


class SearchFillContract(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(
            dir=os.environ.get("AGENTTALK_STORE_FENCE", str(Path(__file__).resolve().parents[2]))
        )
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Store(self.root)
        self.store.init(["lead", "dev"])
        self.store.set_role("lead", "lead")
        self.number = 0

    def publish(
        self,
        key,
        *,
        body="atlas clean lesson",
        trigger="atlas trigger",
        evidence="atlas-evidence",
        tags=None,
        review="2099-01-01T00:00:00Z",
        expires="2100-01-01T00:00:00Z",
        domain="process",
        supersedes=None,
        anchor=None,
        overrides=None,
    ):
        self.number += 1
        lesson = {
            "scope": "process",
            "trigger": trigger,
            "evidence_ref": evidence,
            "applies_to": tags or [],
            "owner": "dev",
            "review_after": review,
            "expires_at": expires,
            "supersedes": supersedes or [],
            "anchor": anchor,
        }
        event = kn.new_publish_event(
            note_id=f"kn-{self.number}",
            key=key,
            type="lesson",
            domain_id=domain,
            body=body,
            anchor=None,
            verified_against_sha=None,
            domain_registry_hash="rh1",
            domain_definition_hash=kn.VIRTUAL_PROCESS_DOMAIN_HASH,
            author="dev",
            resolved_from="active_agent",
            at="2026-07-07T00:00:00Z",
            lesson=lesson,
        )
        for path, value in (overrides or {}).items():
            target = event
            parts = path.split(".")
            for part in parts[:-1]:
                target = target[part]
            target[parts[-1]] = value
        self.assertTrue(kn.event_problem(event) is None, "invalid synthetic event")
        kn.append_event(self.store, event)
        return event

    def curate(self, event, action="verify"):
        result = kn.new_curate_event(
            base=event,
            action=action,
            curated_by="lead",
            resolved_from="lead",
            at="2026-07-07T01:00:00Z",
            reason="obsolete" if action == "retract" else None,
        )
        result["id"] = f"kn-curated-{self.number}-{action}"
        kn.append_event(self.store, result)

    def run_search(self, *options, typed=False, json_output=True):
        args = ["--root", str(self.root), "knowledge", "search"]
        if typed:
            args += ["--type", "lesson"]
        if json_output:
            args += ["--json"]
        args += list(options) + ["--", "atlas"]
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(args)
        self.assertEqual(rc, 0, err.getvalue())
        return (json.loads(out.getvalue()) if json_output else out.getvalue()), err.getvalue()

    def setting(self, value):
        path = self.store.config_path
        cfg = json.loads(path.read_text(encoding="utf-8"))
        cfg.setdefault("knowledge", {})["unverified_lessons"] = value
        path.write_text(json.dumps(cfg), encoding="utf-8")

    def seed_mixed(self):
        self.curate(self.publish("verified"))
        for name in ("fresh-a", "fresh-b", "fresh-c"):
            self.publish(name)

    def test_default_fill_follows_verified_and_caps_two(self):
        self.seed_mixed()
        data, _ = self.run_search("--limit", "4")
        rows = data["lessons"]
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["key"], "verified")
        self.assertEqual(sum(row.get("_advisory") == ADVISORY for row in rows), 2)
        self.assertTrue(all(row["view"] == "proposal" and row["authority"]["state"] == "uncurated" for row in rows[1:]))
        self.assertNotIn("_advisory", rows[0])
        self.assertEqual(data["totals"]["lessons"], 4)
        self.assertEqual(data["truncation"]["lessons"], 1)
        self.assertNotIn("more unverified lesson(s) not shown", json.dumps(data))

    def test_typed_json_fill_has_explicit_advisory(self):
        self.publish("fresh")
        rows, _ = self.run_search(typed=True)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["unverified"])
        self.assertEqual(rows[0]["advisory"], ADVISORY)

    def test_text_fill_has_advisory_and_cap_hint(self):
        for name in ("fresh-a", "fresh-b", "fresh-c"):
            self.publish(name)
        text, _ = self.run_search(json_output=False)
        self.assertEqual(text.count("note: " + ADVISORY), 2)
        self.assertIn("uncurated", text)
        self.assertIn("1 more unverified lesson(s) not shown; ask a lead to verify or retract them", text)
        self.assertNotIn("--include-uncurated", text)

    def test_limit_edges_and_exact_key_counts(self):
        self.seed_mixed()
        for limit, shown, truncated in ((0, 0, 4), (1, 1, 3), (3, 3, 1)):
            with self.subTest(limit=limit):
                data, _ = self.run_search("--limit", str(limit))
                self.assertEqual(len(data["lessons"]), shown)
                self.assertEqual(data["totals"]["lessons"], 4)
                self.assertEqual(data["truncation"]["lessons"], truncated)
        data, _ = self.run_search("--domain", "process", "--key", "fresh-a", "--limit", "0")
        self.assertEqual(data["lessons"], [])
        self.assertEqual(data["totals"]["lessons"], 1)
        self.assertEqual(data["truncation"]["lessons"], 1)

    def test_exact_key_finds_unverified(self):
        self.publish("fresh")
        rows, _ = self.run_search("--domain", "process", "--key", "fresh", typed=True)
        self.assertEqual([row["key"] for row in rows], ["fresh"])

    def test_unknown_setting_warns_only_on_stderr(self):
        self.publish("fresh")
        self.setting("bogus-setting")
        rows, err = self.run_search("--domain", "process", "--key", "fresh", typed=True)
        self.assertEqual(rows, [])
        self.assertIn("knowledge.unverified_lessons", err)
        self.assertNotIn("bogus-setting", err)

    def test_past_review_date_unverified_is_shown_without_review_due(self):
        self.publish("fresh", review="2000-01-01T00:00:00Z")
        rows, _ = self.run_search(typed=True)
        self.assertEqual(len(rows), 1)
        self.assertFalse(rows[0]["_verdict"]["review_due"])
        self.assertNotEqual(rows[0]["marker"], "review_due")
        mixed, _ = self.run_search()
        self.assertFalse(mixed["lessons"][0]["_verdict"]["review_due"])
        text, _ = self.run_search(json_output=False)
        self.assertNotIn("review_due", text)

    def test_retracted_republish_is_hidden_but_clean_twin_fills(self):
        event = self.publish("retracted")
        self.curate(event, "retract")
        self.publish("retracted")
        self.publish("fresh")
        data, _ = self.run_search()
        self.assertEqual([row["key"] for row in data["lessons"]], ["fresh"])
        curator, _ = self.run_search("--include-uncurated")
        self.assertIn("retracted", [row["key"] for row in curator["lessons"]])

    def test_superseding_unverified_cannot_hide_verified(self):
        self.curate(self.publish("verified"))
        self.publish("fresh", supersedes=["verified"])
        data, _ = self.run_search()
        self.assertEqual({row["key"] for row in data["lessons"]}, {"verified", "fresh"})

    def test_expired_fill_is_hidden_even_with_include_stale(self):
        self.publish("expired", review="2000-01-01T00:00:00Z", expires="2001-01-01T00:00:00Z")
        self.publish("fresh")
        data, _ = self.run_search("--include-stale")
        self.assertEqual([row["key"] for row in data["lessons"]], ["fresh"])

    def test_curator_output_has_no_fill_marker(self):
        self.publish("fresh")
        data, _ = self.run_search("--include-uncurated")
        self.assertEqual(len(data["lessons"]), 1)
        self.assertNotIn("_advisory", data["lessons"][0])
        typed, _ = self.run_search("--include-uncurated", typed=True)
        self.assertNotIn("unverified", typed[0])
        self.assertNotIn("advisory", typed[0])
        text, _ = self.run_search("--include-uncurated", json_output=False)
        self.assertNotIn(ADVISORY, text)

    def test_hidden_setting_preserves_verified_only_control(self):
        self.publish("fresh")
        self.setting("hidden")
        rows, _ = self.run_search("--domain", "process", "--key", "fresh", typed=True)
        self.assertEqual(rows, [])
        curator, _ = self.run_search("--include-uncurated", typed=True)
        self.assertEqual([row["key"] for row in curator], ["fresh"])

    def test_unverified_body_canaries_held_back_clean_twin_shown(self):
        canaries = [
            "sk-EXAMPLE123456",
            "token:EXAMPLEVALUE1",
            "-----BEGIN TEST KEY-----",
            "ghp_EXAMPLE123456789",
            "xoxb-EXAMPLE123456789",
            "AKIAEXAMPLE0000000A0",
            "eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0.EXAMPLE",
            "https://user:pass@example.invalid",
            "passwd=EXAMPLEVALUE",
        ]
        for index, canary in enumerate(canaries):
            self.publish(f"unsafe-{index}", body="atlas " + canary)
        self.publish("fresh")
        for typed in (False, True):
            data, err = self.run_search(typed=typed)
            rendered = json.dumps(data) + err
            for canary in canaries:
                self.assertFalse(canary in rendered, "sensitive canary appeared in output")
            rows = data if typed else data["lessons"]
            self.assertEqual([row["key"] for row in rows], ["fresh"])
        curator, _ = self.run_search("--include-uncurated")
        self.assertGreater(len(curator["lessons"]), 1)

    def test_stored_keys_and_nested_values_are_scanned(self):
        key_canary = "ghp_EXAMPLE123456789"
        tag_canary = "xoxb-EXAMPLE123456789"
        nested_key = "sk-EXAMPLE123456"
        nested_value = "passwd=EXAMPLEVALUE"
        self.publish(key_canary)
        self.publish("unsafe-tag", tags=[tag_canary])
        self.publish("unsafe-trigger", trigger="atlas token:EXAMPLEVALUE1")
        self.publish("unsafe-evidence", evidence="atlas passwd=EXAMPLEVALUE")
        self.publish(
            "unsafe-anchor",
            anchor={
                "kind": "request",
                "request_id": "atlas",
                "anchor_evidence": {nested_key: {"nested": [nested_value]}},
            },
        )
        self.publish("fresh")
        canaries = (key_canary, tag_canary, nested_key, nested_value, "token:EXAMPLEVALUE1")
        for typed in (False, True):
            data, err = self.run_search(typed=typed)
            rendered = json.dumps(data) + err
            self.assertFalse(any(value in rendered for value in canaries), "sensitive canary appeared in output")
            rows = data if typed else data["lessons"]
            self.assertTrue(
                [row["key"] for row in rows] == ["fresh"], "unsafe entries were not held back, or clean entry was lost"
            )
        curator, _ = self.run_search("--include-uncurated")
        self.assertGreater(len(curator["lessons"]), 1)

    def test_verified_rows_use_all_available_slots(self):
        for index in range(5):
            self.curate(self.publish(f"verified-{index}"))
        self.publish("fresh")
        self.setting("hidden")
        before, _ = self.run_search("--limit", "5")
        self.setting("shown")
        data, _ = self.run_search("--limit", "5")
        self.assertEqual(len(data["lessons"]), 5)
        self.assertTrue(all(row["key"].startswith("verified-") for row in data["lessons"]))
        self.assertTrue(all("_advisory" not in row for row in data["lessons"]))
        self.assertEqual(data["lessons"], before["lessons"])


if __name__ == "__main__":
    unittest.main()


# All tokens below are invented. Each case is tested in a separate store so
# the two-row cap cannot hide an unsafe row by accident.
# Fields excluded because their validators cannot accept these patterns:
# validate_type and event_problem restrict event/type/authority.state;
# validate_lesson restricts scope and status; _parse_iso_datetime restricts
# review_after/expires_at; validate_anchor restricts kind and SHA; and
# event_problem restricts verified_against_sha and domain_definition_hash to hex.
# _event_schema_problem forbids lesson.curator on an unverified publish.
CANARIES = (
    "token:EXAMPLEVALUE1",
    "authorization: ExampleValue123",
    "Bearer ExampleValue123",
    "sk-EXAMPLE123456",
    "-----BEGIN TEST KEY-----",
    "-----BEGIN CERTIFICATE-----",
    "ghp_EXAMPLE123456789",
    "gho_EXAMPLE123456789",
    "ghu_EXAMPLE123456789",
    "ghs_EXAMPLE123456789",
    "ghr_EXAMPLE123456789",
    "github_pat_EXAMPLE123456789",
    "xoxa-EXAMPLE123456789",
    "xoxb-EXAMPLE123456789",
    "xoxp-EXAMPLE123456789",
    "xoxo-EXAMPLE123456789",
    "xoxs-EXAMPLE123456789",
    "xoxr-EXAMPLE123456789",
    "AKIAEXAMPLE0000000A0",
    "ASIAEXAMPLE0000000A0",
    "eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0.EXAMPLE",
    "https://user:pass@example.invalid",
    "passwd=EXAMPLEVALUE",
    "pwd=EXAMPLEVALUE",
)


@pytest.fixture
def search_store():
    case = SearchFillContract(methodName="runTest")
    case.setUp()
    yield case
    case.doCleanups()


def assert_safely_shown(case, canary):
    outputs = []
    for typed, json_output in ((False, False), (False, True), (True, True)):
        output, err = case.run_search(typed=typed, json_output=json_output)
        rendered = json.dumps(output) if json_output else output
        assert canary not in rendered + err
        outputs.append(rendered)
    assert all("clean-twin" in rendered for rendered in outputs)


NAMED_KEYS = ("password", "Password", "API_KEY", "secret", "token", "passwd")


def _named_anchor(key, value, shape):
    item = {key: value}
    if shape == "nested-dict":
        item = {"outer": item}
    elif shape == "nested-list":
        item = {"outer": [item]}
    return {"kind": "request", "request_id": "rq-1", "anchor_evidence": item}


@pytest.mark.parametrize("key", NAMED_KEYS)
@pytest.mark.parametrize("shape", ["top", "nested-dict", "nested-list"])
def test_named_value_curator_control(search_store, key, shape):
    value = "inventedmeadowvalue"
    event = search_store.publish("unsafe", anchor=_named_anchor(key, value, shape))
    assert kn.event_problem(event) is None
    search_store.publish("clean-twin")
    data, _ = search_store.run_search("--include-uncurated")
    visible = value in json.dumps(data)
    assert visible, "curator should see the record"


@pytest.mark.parametrize("key", NAMED_KEYS)
@pytest.mark.parametrize("shape", ["top", "nested-dict", "nested-list"])
@pytest.mark.parametrize("json_output", [False, True], ids=["text", "mixed-json"])
def test_named_value_is_held_back(search_store, key, shape, json_output):
    value = "inventedmeadowvalue"
    search_store.publish("unsafe", anchor=_named_anchor(key, value, shape))
    search_store.publish("clean-twin")
    data, err = search_store.run_search(json_output=json_output)
    rendered = json.dumps(data) if json_output else data
    absent = value not in rendered and value not in err
    assert absent, "invented value appeared in default output"
    assert "clean-twin" in rendered


@pytest.mark.parametrize("shape", ["top", "nested-dict", "nested-list"])
@pytest.mark.parametrize("json_output", [False, True], ids=["text", "mixed-json"])
def test_ordinary_named_value_is_redacted(search_store, shape, json_output):
    search_store.publish("ordinary", anchor=_named_anchor("note", "plain meadow", shape))
    data, _ = search_store.run_search(json_output=json_output)
    rendered = json.dumps(data) if json_output else data
    assert "ordinary" in rendered
    assert "plain meadow" not in rendered
    if json_output:
        evidence = data["lessons"][0]["lesson"]["anchor"]["anchor_evidence"]
        assert evidence == {"held_back": True, "fields": ["note" if shape == "top" else "outer"], "other_fields": 0}


CREDENTIAL_KEY_NAMES = (
    "passphrase",
    "pass_phrase",
    "secret_key",
    "client_secret",
    "clientSecret",
    "ClientSecret",
    "apiKey",
    "accessToken",
    "refreshToken",
    "privateKey",
    "secretAccessKey",
    "secret_access_key",
    "access_key",
    "accessKeyId",
    "session_token",
    "sessionToken",
    "bearer_token",
    "auth",
    "db_password",
    "dbPassword",
    "user_password",
    "smtp_pass",
    "smtpPassword",
    "connection_string",
    "connectionString",
    "private_key_pem",
)

ORDINARY_KEY_NAMES = (
    "token_count",
    "max_tokens",
    "key",
    "key_count",
    "keyboard",
    "keyword",
    "secretary",
    "password_policy",
    "passing_score",
    "author",
    "authority",
    "credit",
    "tokenizer",
)


@pytest.mark.parametrize("key", CREDENTIAL_KEY_NAMES)
@pytest.mark.parametrize("shape", ["top", "nested-dict", "nested-list"])
def test_credential_key_names_are_held_back(search_store, key, shape):
    value = "inventedmeadowvalue"
    event = search_store.publish("unsafe", anchor=_named_anchor(key, value, shape))
    assert kn.event_problem(event) is None
    search_store.publish("clean-twin")
    curator, _ = search_store.run_search("--include-uncurated")
    visible = value in json.dumps(curator)
    assert visible, "curator should see the record"
    absent_everywhere = twin_everywhere = True
    for json_output in (False, True):
        data, err = search_store.run_search(json_output=json_output)
        rendered = json.dumps(data) if json_output else data
        absent_everywhere &= value not in rendered and value not in err
        twin_everywhere &= "clean-twin" in rendered
    assert absent_everywhere, "invented value appeared in default output"
    assert twin_everywhere, "clean twin missing from default output"


@pytest.mark.parametrize("key", ORDINARY_KEY_NAMES)
@pytest.mark.parametrize("shape", ["top", "nested-dict", "nested-list"])
def test_ordinary_key_names_are_shown_without_values(search_store, key, shape):
    value = "min length 12" if key == "password_policy" else "plain meadow"
    event = search_store.publish("ordinary", anchor=_named_anchor(key, value, shape))
    assert kn.event_problem(event) is None
    # The fill now redacts every evidence value, including ordinary values.
    visible_everywhere = True
    for json_output in (False, True):
        data, err = search_store.run_search(json_output=json_output)
        rendered = json.dumps(data) if json_output else data
        visible_everywhere &= "ordinary" in rendered
        absent = value not in rendered and value not in err
        assert absent, "evidence value appeared in default output"
        if json_output:
            evidence = data["lessons"][0]["lesson"]["anchor"]["anchor_evidence"]
            assert evidence == {"held_back": True, "fields": [key if shape == "top" else "outer"], "other_fields": 0}
    assert visible_everywhere, "ordinary record missing from default output"


@pytest.mark.parametrize(
    "key",
    [
        "refresh_token_value",
        "cookie",
        "jwt",
        "sshKey",
        "PASSWORD_HASH",
        "passwordHash",
        "signing_key",
        "session_id",
        "db_pass_word",
        "privkey",
    ],
)
@pytest.mark.parametrize("shape", ["top", "nested-dict", "nested-list"])
def test_newly_identified_evidence_values_never_appear_in_fill(search_store, key, shape):
    value = "inventedmeadowvalue"
    event = search_store.publish("unsafe", anchor=_named_anchor(key, value, shape))
    assert kn.event_problem(event) is None
    search_store.publish("clean-twin")
    for json_output in (False, True):
        data, err = search_store.run_search(json_output=json_output)
        rendered = json.dumps(data) if json_output else data
        absent = value not in rendered and value not in err
        assert absent, "invented evidence value appeared in default output"
        assert "unsafe" in rendered and "clean-twin" in rendered
        if json_output:
            row = next(row for row in data["lessons"] if row["key"] == "unsafe")
            assert row["_advisory"] == ADVISORY


def test_fill_evidence_displays_only_safe_top_level_field_names(search_store):
    evidence = {
        "zeta": "last stored field",
        "plain.name-1": {"nested_unique_field": "nested value"},
        "x" * 40: ["another value"],
        "has space": "value one",
        "x" * 41: "value two",
        'has"quote': "value three",
        "caf\u00e9": "value four",
    }
    event = search_store.publish(
        "ordinary", anchor={"kind": "request", "request_id": "rq-1", "anchor_evidence": evidence}
    )
    assert kn.event_problem(event) is None
    data, err = search_store.run_search()
    rows = data["lessons"]
    assert [row["key"] for row in rows] == ["ordinary"]
    shown = rows[0]["lesson"]["anchor"]["anchor_evidence"]
    # JSONL storage sorts keys; the output must follow the stored order.
    assert shown == {"held_back": True, "fields": ["plain.name-1", "x" * 40, "zeta"], "other_fields": 4}
    assert "nested_unique_field" not in json.dumps(data) + err


def test_secret_looking_evidence_field_is_counted_not_displayed(search_store):
    secret_name = "ghp_EXAMPLE123456789"
    event = search_store.publish("ordinary", anchor=_named_anchor(secret_name, "plain meadow", "top"))
    assert kn.event_problem(event) is None
    data, err = search_store.run_search()
    rows = data["lessons"]
    assert [row["key"] for row in rows] == ["ordinary"]
    assert rows[0]["lesson"]["anchor"]["anchor_evidence"] == {"held_back": True, "fields": [], "other_fields": 1}
    assert secret_name not in json.dumps(data) + err


def test_verified_and_curator_evidence_remains_unchanged(search_store):
    evidence = {"note": "plain meadow", "outer": {"nested": ["another value"]}}
    event = search_store.publish(
        "ordinary", anchor={"kind": "request", "request_id": "rq-1", "anchor_evidence": evidence}
    )
    expected = event["lesson"]["anchor"]["anchor_evidence"]
    curator, _ = search_store.run_search("--include-uncurated")
    assert curator["lessons"][0]["lesson"]["anchor"]["anchor_evidence"] == expected
    search_store.curate(event)
    verified, _ = search_store.run_search()
    assert verified["lessons"][0]["lesson"]["anchor"]["anchor_evidence"] == expected


@pytest.mark.parametrize("location", ["body", "evidence-value"])
def test_holdback_pattern_still_hides_entire_fill_lesson(search_store, location):
    if location == "body":
        search_store.publish("unsafe", body="atlas " + CANARIES[0])
    else:
        search_store.publish("unsafe", anchor=_named_anchor("note", CANARIES[0], "top"))
    search_store.publish("clean-twin")
    for json_output in (False, True):
        data, err = search_store.run_search(json_output=json_output)
        rendered = json.dumps(data) if json_output else data
        assert "unsafe" not in rendered
        assert CANARIES[0] not in rendered + err
        assert "clean-twin" in rendered
        if json_output:
            assert data["lessons"][0]["_advisory"] == ADVISORY


@pytest.mark.parametrize("field", ["body", "trigger", "evidence"])
@pytest.mark.parametrize("canary", CANARIES)
def test_each_valid_text_canary_is_held_back_and_clean_twin_is_shown(search_store, field, canary):
    case = search_store
    unsafe = case.publish("unsafe", **{field: "atlas " + canary})
    assert kn.event_problem(unsafe) is None
    case.publish("clean-twin")

    curator, curator_err = case.run_search("--include-uncurated")
    assert canary in json.dumps(curator), "canary did not reach the curator view"
    assert not curator_err
    assert_safely_shown(case, canary)


@pytest.mark.parametrize(
    "field,canary",
    [("key", value) for value in CANARIES if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value)]
    + [("tag", value) for value in CANARIES if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value)]
    + [(field, value) for field in ("nested-key", "nested-value") for value in CANARIES],
)
def test_valid_key_tag_and_nested_canaries_are_held_back(search_store, field, canary):
    case = search_store
    kwargs = {}
    key = "unsafe"
    if field == "key":
        assert kn.validate_key(canary) == canary
        key = canary
    elif field == "tag":
        assert kn.validate_lesson_tag(canary) == canary
        kwargs["tags"] = [canary]
    else:
        value = {canary: "safe"} if field == "nested-key" else {"nested": [canary]}
        kwargs["anchor"] = {"kind": "request", "request_id": "atlas", "anchor_evidence": value}
    event = case.publish(key, **kwargs)
    assert kn.event_problem(event) is None
    case.publish("clean-twin")
    curator, _ = case.run_search("--include-uncurated")
    assert canary in json.dumps(curator)
    assert_safely_shown(case, canary)


@pytest.mark.parametrize("canary", CANARIES)
@pytest.mark.parametrize(
    "field",
    [
        "author",
        "domain_registry_hash",
        "created_at",
        "updated_at",
        "supersedes_id",
        "supersedes_key",
        "authority.reason",
        "authority.resolved_from",
    ],
)
def test_valid_envelope_canaries_are_held_back(search_store, field, canary):
    event = search_store.publish("unsafe", overrides={field: canary})
    assert kn.event_problem(event) is None
    search_store.publish("clean-twin")
    curator, _ = search_store.run_search("--include-uncurated")
    assert canary in json.dumps(curator)
    assert_safely_shown(search_store, canary)


@pytest.mark.parametrize(
    "field,canary",
    [
        (field, value)
        for field in ("lesson.owner", "id")
        for value in CANARIES
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value)
    ]
    + [("lesson.supersedes", value) for value in CANARIES if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", value)]
    + [(field, value) for field in ("request_id", "msg_id") for value in CANARIES],
)
def test_valid_identifier_and_anchor_canaries_are_held_back(search_store, field, canary):
    if field in ("request_id", "msg_id"):
        anchor = {"kind": "request", "request_id": "atlas", field: canary}
        event = search_store.publish("unsafe", anchor=anchor)
    else:
        value = [canary] if field == "lesson.supersedes" else canary
        event = search_store.publish("unsafe", overrides={field: value})
    assert kn.event_problem(event) is None
    search_store.publish("clean-twin")
    curator, _ = search_store.run_search("--include-uncurated")
    assert canary in json.dumps(curator)
    assert_safely_shown(search_store, canary)


@pytest.mark.parametrize(
    "canary", [value for value in CANARIES if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", value)]
)
def test_valid_domain_canary_is_held_back(search_store, canary):
    registry = {
        "schema_version": 1,
        "domains": {
            canary: {
                "title": "Domain",
                "owners": {"agents": ["lead"]},
                "curators": {"agents": ["lead"]},
                "owned_globs": ["src/**"],
            }
        },
        "shared_paths": [],
    }
    (search_store.store.dir / "domains.json").write_text(json.dumps(registry), encoding="utf-8")
    loaded = domains.load_registry(search_store.store.dir / "domains.json", search_store.store.load_config())
    assert canary in loaded.data["domains"]
    digest = kn.domain_definition_hash(loaded.data["domains"][canary])
    event = search_store.publish("unsafe", domain=canary, overrides={"domain_definition_hash": digest})
    assert kn.event_problem(event) is None
    search_store.publish("clean-twin")
    curator, _ = search_store.run_search("--include-uncurated")
    assert canary in json.dumps(curator)
    assert_safely_shown(search_store, canary)


def _valid_anchor_path(value):
    try:
        kn.validate_anchor({"kind": "path", "path": value})
    except kn.KnowledgeError:
        return False
    return True


@pytest.mark.parametrize(
    "field,canary",
    [(field, value) for field in ("symbol", "mission", "wp_id") for value in CANARIES]
    + [("path", value) for value in CANARIES if _valid_anchor_path(value)],
)
def test_valid_remaining_anchor_canaries_are_held_back(search_store, field, canary):
    if field == "symbol":
        anchor = {"kind": "symbol", "path": "src/file.py", "symbol": canary}
    elif field == "path":
        anchor = {"kind": "path", "path": canary}
    else:
        anchor = {"kind": "wp", "mission": "mission", "wp_id": "wp", field: canary}
    assert kn.validate_anchor(anchor)
    event = search_store.publish("unsafe", anchor=anchor)
    assert kn.event_problem(event) is None
    stored_canary = event["lesson"]["anchor"][field]
    search_store.publish("clean-twin")
    curator, _ = search_store.run_search("--include-uncurated")
    assert stored_canary in json.dumps(curator)
    assert_safely_shown(search_store, stored_canary)
    assert_safely_shown(search_store, canary)


def test_verified_version_wins_over_later_unverified_edit(search_store):
    case = search_store
    case.curate(case.publish("same", body="atlas verified original"))
    case.publish("same", body="atlas proposed edit")
    rows, _ = case.run_search(typed=True)
    assert [row["body"] for row in rows] == ["atlas verified original"]


def test_verify_after_retract_restores_verified_lesson(search_store):
    case = search_store
    first = case.publish("same")
    case.curate(first, "retract")
    second = case.publish("same", body="atlas restored")
    case.curate(second)
    rows, _ = case.run_search(typed=True)
    assert [row["body"] for row in rows] == ["atlas restored"]


def test_exact_key_curator_can_see_republished_retracted_lesson(search_store):
    case = search_store
    first = case.publish("same")
    case.curate(first, "retract")
    case.publish("same", body="atlas republished")
    rows, _ = case.run_search("--domain", "process", "--key", "same", "--include-uncurated", typed=True)
    assert [row["body"] for row in rows] == ["atlas republished"]


def test_include_stale_alone_does_not_show_expired_unverified(search_store):
    search_store.publish("expired", review="2000-01-01T00:00:00Z", expires="2001-01-01T00:00:00Z")
    rows, _ = search_store.run_search("--include-stale", typed=True)
    assert rows == []


@pytest.mark.parametrize("stale", [False, True])
def test_stale_retired_and_missing_domain_stay_hidden_with_fresh_twin(search_store, stale):
    search_store.publish("missing-domain", domain="missing")
    search_store.publish("expired", review="2000-01-01T00:00:00Z", expires="2001-01-01T00:00:00Z")
    retired = search_store.publish("retired")
    search_store.curate(retired, "retract")
    search_store.publish("fresh")
    options = ["--include-stale"] if stale else []
    rows, err = search_store.run_search(*options, typed=True)
    # The existing curated retract is still visible with --include-stale.
    assert {row["key"] for row in rows} == ({"fresh", "retired"} if stale else {"fresh"})
    assert "missing-domain" not in err


def test_exact_key_hidden_setting_has_no_unverified_row(search_store):
    search_store.publish("fresh")
    search_store.setting("hidden")
    rows, err = search_store.run_search("--domain", "process", "--key", "fresh", typed=True)
    assert rows == []
    assert err == ""


@pytest.mark.parametrize("value", ["hidden", "bogus-setting"])
def test_exact_key_curator_mode_overrides_hidden_fill_setting(search_store, value):
    search_store.publish("fresh")
    search_store.setting(value)
    rows, _ = search_store.run_search("--domain", "process", "--key", "fresh", "--include-uncurated", typed=True)
    assert [row["key"] for row in rows] == ["fresh"]


def test_exact_key_tombstone_has_no_unverified_row(search_store):
    first = search_store.publish("same")
    search_store.curate(first, "retract")
    search_store.publish("same")
    rows, _ = search_store.run_search("--domain", "process", "--key", "same", typed=True)
    assert rows == []


def test_exact_key_held_back_can_still_be_seen_by_curator(search_store):
    search_store.publish("unsafe", body="atlas token:EXAMPLEVALUE1")
    options = ("--domain", "process", "--key", "unsafe")
    rows, err = search_store.run_search(*options, typed=True)
    assert rows == []
    assert "EXAMPLEVALUE1" not in err
    rows, _ = search_store.run_search(*options, "--include-uncurated", typed=True)
    assert [row["key"] for row in rows] == ["unsafe"]


@pytest.mark.parametrize("limit", ["0", "1"])
def test_totals_exclude_held_back_and_tombstoned_but_count_fresh(search_store, limit):
    search_store.publish("unsafe", body="atlas token:EXAMPLEVALUE1")
    retired = search_store.publish("tombstoned")
    search_store.curate(retired, "retract")
    search_store.publish("tombstoned")
    search_store.publish("fresh")
    data, err = search_store.run_search("--limit", limit)
    assert data["totals"]["lessons"] == 1
    assert data["truncation"]["lessons"] == (1 if limit == "0" else 0)
    assert [row["key"] for row in data["lessons"]] == ([] if limit == "0" else ["fresh"])
    assert "EXAMPLEVALUE1" not in json.dumps(data) + err


def test_curated_superseding_lesson_hides_the_older_key(search_store):
    search_store.curate(search_store.publish("older"))
    search_store.curate(search_store.publish("newer", supersedes=["older"]))
    rows, _ = search_store.run_search(typed=True)
    assert [row["key"] for row in rows] == ["newer"]


def unchanged_surface_bytes(case, state):
    """Collect real public outputs; the checked-in bytes come from 86fc1463."""
    case.curate(case.publish("verified", tags=["atlas"]))
    if state != "verified-only":
        case.publish("fresh", tags=["atlas"])
        case.setting(state)

    outputs = {}
    commands = []
    for action in ("pull", "onboard"):
        for curator in (False, True):
            for json_output in (False, True):
                for stale in (False, True):
                    options = ["--include-uncurated"] if curator else []
                    options += ["--include-stale"] if stale else []
                    options += ["--json"] if json_output else []
                    commands.append((f"{action}-{curator}-{json_output}-{stale}", ["knowledge", action, *options]))
    for json_output in (False, True):
        commands.append((f"sync-{json_output}", ["sync", "--for", "dev"] + (["--json"] if json_output else [])))
    for typed in (False, True):
        for json_output in (False, True):
            for curator in (False, True):
                if state == "shown" and not curator:
                    continue
                for stale in (False, True):
                    options = ["--type", "lesson"] if typed else []
                    options += ["--json"] if json_output else []
                    options += ["--include-uncurated"] if curator else []
                    options += ["--include-stale"] if stale else []
                    commands.append(
                        (
                            f"search-{typed}-{json_output}-{curator}-{stale}",
                            ["knowledge", "search", *options, "--", "atlas"],
                        )
                    )
    for name, args in commands:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = cli.main(["--root", str(case.root), *args])
        assert rc == 0, (name, err.getvalue())
        outputs[name] = {"stdout": out.getvalue(), "stderr": err.getvalue()}

    selection = lesson_context.select_for_record(case.store, {"kind": "task", "subject": "atlas"})
    outputs["wrapper"] = lesson_context.render_prompt_section(selection)
    desc = web.RootDescriptor(store=case.store, label="test")
    original_now = web._learning_now
    try:
        web._learning_now = lambda: "2026-07-07T00:00:00Z"
        web_json = json.dumps(web.build_learning(desc, status="all"), sort_keys=True)
        outputs["web-learning"] = web_json.replace(json.dumps(str(case.root))[1:-1], "<ROOT>")
    finally:
        web._learning_now = original_now
    folder = case.root / "export"
    knowledge_pack.export(case.store, "example", out=folder, tag="atlas")
    outputs["pack"] = (folder / "example.jsonl").read_text(encoding="utf-8")
    outputs["pack-provenance"] = (folder / "example.provenance.json").read_text(encoding="utf-8")
    raw = json.dumps(outputs, ensure_ascii=False, sort_keys=True)
    raw = raw.replace(str(case.root).replace("\\", "\\\\"), "<ROOT>")
    raw = raw.replace(str(case.store.project_id()), "<PROJECT>")
    return json.loads(raw)


@pytest.mark.parametrize("state", ["verified-only", "shown", "hidden"])
def test_unchanged_surfaces_match_base_bytes(search_store, state):
    expected = Path(__file__).with_name("data_1023_unchanged.json")
    assert unchanged_surface_bytes(search_store, state) == json.loads(expected.read_text(encoding="utf-8"))[state]


def _baseline_command(name):
    action, *flags = name.split("-")
    if action in ("pull", "onboard"):
        curator, json_output, stale = (flag == "True" for flag in flags)
        args = ["knowledge", action]
    elif action == "search":
        typed, json_output, curator, stale = (flag == "True" for flag in flags)
        args = ["knowledge", "search"] + (["--type", "lesson"] if typed else [])
    else:
        return ["sync", "--for", "dev"] + (["--json"] if flags[0] == "True" else [])
    args += ["--include-uncurated"] if curator else []
    args += ["--include-stale"] if stale else []
    args += ["--json"] if json_output else []
    return args + (["--", "atlas"] if action == "search" else [])


def _normalize_wire(data, case):
    root = str(case.root)
    escaped = json.dumps(root)[1:-1].encode("utf-8")
    return (
        data.replace(escaped, b"<ROOT>")
        .replace(root.encode("utf-8"), b"<ROOT>")
        .replace(str(case.store.project_id()).encode("utf-8"), b"<PROJECT>")
    )


def _learning_wire(case):
    desc = web.RootDescriptor(store=case.store, label="test")
    now = web._learning_now
    try:
        web._learning_now = lambda: "2026-07-07T00:00:00Z"
        payload = web.build_learning(desc, status="all")
        handler = object.__new__(web._make_handler([desc]))
        bodies = []
        handler._send = lambda _status, body, *_args, **_kwargs: bodies.append(body)
        handler._send_json(200, payload)
        return _normalize_wire(bodies[0], case)
    finally:
        web._learning_now = now


@pytest.mark.parametrize("with_proposal", [False, True])
def test_web_learning_response_unchanged_by_fill_setting(search_store, monkeypatch, with_proposal):
    case = search_store
    case.curate(case.publish("verified", tags=["atlas"]))
    if with_proposal:
        case.publish("fresh", tags=["atlas"])
    monkeypatch.setattr(web, "_learning_now", lambda: "2026-07-07T00:00:00Z")
    descriptor = web.RootDescriptor(store=case.store, label="test")
    server = ThreadingHTTPServer(("127.0.0.1", 0), web._make_handler([descriptor]))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def response():
        with socket.create_connection(server.server_address, timeout=30) as client:
            client.settimeout(30)
            port = server.server_address[1]
            request = f"GET /api/learning?status=all HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
            client.sendall(request.encode())
            chunks = []
            while True:
                chunk = client.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        head, body = b"".join(chunks).split(b"\r\n\r\n", 1)
        lines = head.split(b"\r\n")
        # Date is generated by HTTPServer from the current clock, not the search setting.
        return [line for line in lines if not line.lower().startswith(b"date:")], body

    try:
        default_head, default_body = response()
        assert default_head[0] == b"HTTP/1.0 200 OK"
        assert _normalize_wire(default_body, case) == _learning_wire(case)
        for setting in ("shown", "hidden"):
            case.setting(setting)
            head, body = response()
            assert head == default_head
            assert body == default_body
    finally:
        server.shutdown()
        thread.join(timeout=30)
        server.server_close()


@pytest.mark.parametrize("state", ["verified-only", "shown", "hidden"])
def test_unchanged_cli_and_pack_bytes_match_base(search_store, state):
    case = search_store
    case.curate(case.publish("verified", tags=["atlas"]))
    if state != "verified-only":
        case.publish("fresh", tags=["atlas"])
        case.setting(state)
    snapshots = json.loads(Path(__file__).with_name("data_1023_unchanged.json").read_text(encoding="utf-8"))[state]
    child_env = {key: value for key, value in os.environ.items() if not key.upper().startswith(("AGENTTALK_", "GIT_"))}
    child_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    for name, expected in snapshots.items():
        if not isinstance(expected, dict):
            continue
        result = subprocess.run(
            [sys.executable, "-m", "agenttalk", "--root", str(case.root), *_baseline_command(name)],
            cwd=case.root,
            env=child_env,
            capture_output=True,
            timeout=60,
            check=False,
        )
        assert result.returncode == 0, name
        expected_out = expected["stdout"].encode("utf-8")
        expected_err = expected["stderr"].encode("utf-8")
        if os.name == "nt":
            expected_out = expected_out.replace(b"\n", b"\r\n")
            expected_err = expected_err.replace(b"\n", b"\r\n")
        assert _normalize_wire(result.stdout, case) == expected_out, name
        assert _normalize_wire(result.stderr, case) == expected_err, name
    folder = case.root / "export"
    knowledge_pack.export(case.store, "example", out=folder, tag="atlas")
    assert (folder / "example.jsonl").read_bytes() == snapshots["pack"].encode("utf-8")
    assert (folder / "example.provenance.json").read_bytes() == snapshots["pack-provenance"].encode("utf-8")
    selection = lesson_context.select_for_record(case.store, {"kind": "task", "subject": "atlas"})
    prompt = lesson_context.render_prompt_section(selection)
    from agenttalk.wrapper import run as wrapper_run

    received = case.root / "wrapper-stdin.bin"
    capture = "import pathlib,sys; pathlib.Path(sys.argv[1]).write_bytes(sys.stdin.buffer.read())"
    stream = wrapper_run._ProcStream([sys.executable, "-c", capture, str(received)], prompt, child_env=child_env)
    list(stream)
    assert stream.returncode == 0
    expected_prompt = snapshots["wrapper"].encode("utf-8")
    if os.name == "nt":
        expected_prompt = expected_prompt.replace(b"\n", b"\r\n")
    assert received.read_bytes() == expected_prompt
    web_baseline = json.loads(Path(__file__).with_name("data_1023_web_wire.json").read_text(encoding="utf-8"))
    assert _learning_wire(case) == base64.b64decode(web_baseline[state])
