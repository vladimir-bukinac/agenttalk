"""Populate an Agenttalk-created throwaway store with synthetic unsigned data."""

import hashlib
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

source, root = map(Path, sys.argv[1:])
folder = root / ".agenttalk"
messages = folder / "messages"
state = folder / "state"
now = datetime.now(timezone.utc)
old = (now - timedelta(hours=7)).isoformat()
fresh = now.isoformat()
ids = []
for index, receiver in enumerate(("beta", "gamma", "delta", "epsilon"), 1):
    ident = f"20251201-00000{index}-000000-AA0{index}"
    ids.append(ident)
    msg = {"id": ident, "ts": fresh if receiver == "epsilon" else old,
           "from": "alpha", "to": receiver, "kind": "question",
           "subject": "private subject", "body": "private content",
           "meta": {"request_id": f"q-{index}"}}
    (messages / f"{ident}.json").write_text(json.dumps(msg), encoding="utf-8")
(state / "beta.cursor").write_text(ids[0], encoding="utf-8")
(state / "gamma.threadstate.json").write_text("{}", encoding="utf-8")
(state / "gamma.heartbeat").write_text(fresh, encoding="utf-8")
(state / "delta.heartbeat").write_text(old, encoding="utf-8")


def snapshot():
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob("*") if p.is_file()}


before = snapshot()
result = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("count-stuck2.py")),
                         str(source), str(root), "15"], capture_output=True, text=True)
assert result.returncode == 0, result.stderr
assert result.stdout.splitlines() == ["rule 1: 3 requests, 3 receivers",
                                      "rule 2: 2 requests, 2 receivers",
                                      "rule 3: 1 requests, 1 receivers"]
assert not result.stderr
assert before == snapshot()
detail = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("count-stuck2.py")),
                         str(source), str(root), "15", "--ids"], capture_output=True, text=True)
assert detail.returncode == 0, detail.stderr
lines = detail.stdout.splitlines()
assert lines[:3] == result.stdout.splitlines()
assert len(lines) == 6
for line, rule, index, receiver, heartbeat_old in (
    (lines[3], "2", 1, "gamma", False),
    (lines[4], "2", 2, "delta", True),
    (lines[5], "3", 2, "delta", True),
):
    parts = dict(item.split("=", 1) for item in line.split()[2:])
    assert line.startswith(f"rule {rule} ")
    assert set(parts) == {"id", "kind", "receiver", "request_age_minutes", "heartbeat_age_minutes"}
    assert parts["id"] == ids[index] and parts["kind"] == "question" and parts["receiver"] == receiver
    assert 419 <= float(parts["request_age_minutes"]) <= 421
    assert (419 <= float(parts["heartbeat_age_minutes"]) <= 421) if heartbeat_old else (0 <= float(parts["heartbeat_age_minutes"]) < 1)
assert "private" not in detail.stdout and not detail.stderr
assert before == snapshot()

# A missing heartbeat is displayed as unknown, and never enters rule 3.
epsilon = messages / f"{ids[3]}.json"
value = json.loads(epsilon.read_text(encoding="utf-8"))
value["ts"] = old
epsilon.write_text(json.dumps(value), encoding="utf-8")
before_unknown = snapshot()
unknown = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("count-stuck2.py")),
                          str(source), str(root), "15", "--ids"], capture_output=True, text=True)
assert unknown.returncode == 0, unknown.stderr
unknown_rows = [line for line in unknown.stdout.splitlines() if f"id={ids[3]} " in line]
assert len(unknown_rows) == 1 and unknown_rows[0].startswith("rule 2 ")
assert "heartbeat_age_minutes=unknown" in unknown_rows[0]
assert before_unknown == snapshot()
value["ts"] = fresh
epsilon.write_text(json.dumps(value), encoding="utf-8")
(state / "gamma.threadstate.json").write_text(
    json.dumps({"q-2": {"seen_msg_id": ids[1]}}), encoding="utf-8")
before = snapshot()
scoped = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("count-stuck2.py")),
                         str(source), str(root), "15"], capture_output=True, text=True)
assert scoped.returncode == 0, scoped.stderr
assert scoped.stdout.splitlines() == ["rule 1: 3 requests, 3 receivers",
                                      "rule 2: 1 requests, 1 receivers",
                                      "rule 3: 1 requests, 1 receivers"]
assert before == snapshot()
invalid = subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("count-stuck2.py")),
                          str(source), str(root), "0"], capture_output=True, text=True)
assert invalid.returncode == 2 and not invalid.stdout
assert before == snapshot()
print("PASS: default counts, --ids fields and unknown heartbeat, scoped read, zero limit; store hashes and mtimes unchanged")
