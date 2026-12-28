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
print("PASS: 3/3, 2/2, 1/1; scoped read 3/3, 1/1, 1/1; zero rejected; hashes and mtimes unchanged")
