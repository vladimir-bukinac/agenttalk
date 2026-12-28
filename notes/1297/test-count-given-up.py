"""Prepare synthetic records in an isolated Agenttalk-created test store."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

source, root = map(Path, sys.argv[1:])
sys.dont_write_bytecode = True
sys.path.insert(0, str(source))
from agenttalk.wrapper.obligations import _new_ledger

folder = root / ".agenttalk"
sink = folder / "dead-letter"
fixtures = [
    ("beta", "task", "Codex usage limit reached", "2026-11-01"),
    ("beta", "review-request", "order withdrawn", "2026-11-02"),
    ("gamma", "task", "Cannot reach API server: ENOTFOUND", "2026-12-17"),
    ("delta", "review-request", "child executable could not start", "2026-11-04"),
    ("beta", "task", "could not acquire the generation guard", "2026-11-05"),
    ("gamma", "task", None, None),
    ("delta", "task", "DNS network failure", "2026-12-18"),
]
for i, (agent, kind, reason, date) in enumerate(fixtures, 1):
    name = f"20261101-00000{i}-000000-AA0{i}"
    target = (folder / "dead-letter-archive" / "20261219" / agent if i == 7 else sink / agent)
    target.mkdir(parents=True, exist_ok=True)
    payload = {"id": name, "ts": "2026-11-01T00:00:00Z", "from": "alpha", "to": agent,
               "kind": kind, "subject": "secret subject", "body": "secret body", "meta": {}}
    (target / f"{name}.json").write_text(json.dumps(payload), encoding="utf-8")
    if reason is not None:
        sidecar = {"agent": agent, "message_id": name, "kind": kind, "last_reason": reason,
                   "deadlettered_at": f"{date}T12:00:00Z"}
        (target / f"{name}.deadletter.json").write_text(json.dumps(sidecar), encoding="utf-8")

notice_id = "20261219-000001-000000-AA11"
notice = {"id": notice_id, "ts": "2026-12-19T00:00:00Z", "from": "beta", "to": "alpha",
          "kind": "question", "subject": "secret subject", "body": "[dead-letter] DEAD-LETTERED (kind=task). Reason: Codex usage limit reached  Inspect: omitted",
          "meta": {"dead_letter": "true", "dl_disposed": "true", "dl_msg_id": "20261101-000001-000000-AA01"}}
(folder / "messages" / f"{notice_id}.json").write_text(json.dumps(notice), encoding="utf-8")
notice_only_id = "20261220-000001-000000-AA13"
notice_only = {"id": notice_only_id, "ts": "2026-12-20T00:00:00Z", "from": "gamma", "to": "alpha",
               "kind": "question", "subject": "secret subject",
               "body": "[dead-letter] DEAD-LETTERED (kind=task). Reason: child executable could not start  Inspect: omitted",
               "meta": {"dead_letter": "true", "dl_disposed": "true", "dl_msg_id": "20261101-000008-000000-AA08"}}
(folder / "messages" / f"{notice_only_id}.json").write_text(json.dumps(notice_only), encoding="utf-8")
pending_id = "20261220-000002-000000-AA14"
pending = {**notice_only, "id": pending_id,
           "body": "[dead-letter] repeatedly FAILING (not yet dead-lettered) (kind=task)",
           "meta": {"dead_letter": "true", "dl_disposed": "false", "dl_msg_id": "20261101-000009-000000-AA09"}}
(folder / "messages" / f"{pending_id}.json").write_text(json.dumps(pending), encoding="utf-8")
legacy_id = "20261220-000003-000000-AA15"
legacy_pending = {**pending, "id": legacy_id,
                  "meta": {"dead_letter": "true", "dl_msg_id": "20261101-000010-000000-AA10"}}
(folder / "messages" / f"{legacy_id}.json").write_text(json.dumps(legacy_pending), encoding="utf-8")
archived = folder / "archived" / "session-one" / "messages"
archived.mkdir(parents=True, exist_ok=True)
archived_id = "20261221-000001-000000-AA16"
archived_notice = {**notice_only, "id": archived_id, "from": "delta", "ts": "2026-12-21T00:00:00Z",
                   "body": "[dead-letter] DEAD-LETTERED (kind=task). Reason: order withdrawn  Inspect: omitted",
                   "meta": {"dead_letter": "true", "dl_disposed": "true", "dl_msg_id": "20261101-000011-000000-AA11"}}
(archived / f"{archived_id}.json").write_text(json.dumps(archived_notice), encoding="utf-8")

# A failed-delivery row for a still-live task, without a dead-letter payload.
mid = "20261219-000002-000000-AA12"
message = {"id": mid, "ts": "2026-11-06T00:00:00Z", "from": "alpha", "to": "delta",
           "kind": "task", "subject": "secret subject", "body": "secret body", "meta": {}}
(folder / "messages" / f"{mid}.json").write_text(json.dumps(message), encoding="utf-8")
ledger = _new_ledger()
ledger["delivery_index"] = {"rid": [{"state": "delivery_failed", "inbound_id": mid,
                                       "responder": "delta", "reason": "HTTP 429 briefly throttled", "key_digest": "k"}]}
ledger["obligations"] = {"k": {"exhausted_at": "2026-11-06T12:00:00Z"}}
owed = folder / "state" / "owed-action"
owed.mkdir(parents=True, exist_ok=True)
(owed / "ledger.json").write_text(json.dumps(ledger), encoding="utf-8")


def snapshot():
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


before = snapshot()
script = Path(__file__).with_name("count-given-up.py")
result = subprocess.run([sys.executable, "-B", str(script), str(source), str(root), "--by-day"],
                        capture_output=True, text=True)
assert result.returncode == 0, result.stderr
lines = result.stdout.splitlines()
expected = {
    "allowance_or_usage_limit count=1 receivers=1 first=2026-11-01 last=2026-11-01 undated=0",
    "withdrawn count=2 receivers=2 first=2026-11-02 last=2026-12-21 undated=0",
    "connection count=2 receivers=2 first=2026-12-17 last=2026-12-18 undated=0",
    "start_failure count=2 receivers=2 first=2026-11-04 last=2026-12-20 undated=0",
    "store_busy count=1 receivers=1 first=2026-11-05 last=2026-11-05 undated=0",
    "other count=2 receivers=2 first=2026-11-06 last=2026-11-06 undated=1",
    "connection_day date=2026-12-17 count=1 receivers=1",
    "connection_day date=2026-12-18 count=1 receivers=1",
}
assert set(lines) == expected, lines
assert not result.stderr and "secret" not in result.stdout
assert before == snapshot()
regular = subprocess.run([sys.executable, "-B", str(script), str(source), str(root)],
                         capture_output=True, text=True)
assert regular.returncode == 0 and len(regular.stdout.splitlines()) == 6
assert "connection_day" not in regular.stdout and before == snapshot()
bad_sidecar = sink / "beta" / "20261101-000001-000000-AA01.deadletter.json"
saved = bad_sidecar.read_bytes()
bad_sidecar.write_text("{", encoding="utf-8")
damaged = snapshot()
bad = subprocess.run([sys.executable, "-B", str(script), str(source), str(root)], capture_output=True, text=True)
assert bad.returncode != 0 and not bad.stdout and "secret" not in bad.stderr
assert damaged == snapshot()
bad_sidecar.write_bytes(saved)
print("PASS: six causes, archive, orphan, duplicate and notice-only cases, live retry, ledger, daily counts, damaged input; hashes and mtimes unchanged")
