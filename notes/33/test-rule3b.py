"""Exercise real runtime observations with synthetic process probes only."""

import hashlib
import contextlib
import importlib.util
import io
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

source, root = map(Path, sys.argv[1:])
sys.dont_write_bytecode = True
sys.path.insert(0, str(source / 'src' if (source / 'src' / 'agenttalk').is_dir() else source))
from agenttalk import store, wrapper_runtime

spec = importlib.util.spec_from_file_location('counter', Path(__file__).with_name('count-stuck2.py'))
counter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(counter)
state = root / '.agenttalk' / 'state'
old = (datetime.now(timezone.utc) - timedelta(hours=7)).isoformat()
(state / 'delta.heartbeat').write_text(old, encoding='utf-8')
(state / 'gamma.heartbeat').write_text(datetime.now(timezone.utc).isoformat(), encoding='utf-8')
(state / 'gamma.threadstate.json').write_text('{}', encoding='utf-8')
path = wrapper_runtime.runtime_path(state, 'delta')
start, child = '2025-01-01T00:00:00.000000Z', '2025-01-01T00:00:01.000000Z'


def record(phase):
    active = phase == 'active'
    return {'schema_version': 2, 'agent': 'delta', 'wrapper_pid': 8881,
            'wrapper_start': start, 'wrapper_generation': 'fake', 'phase': phase,
            'turn_generation': 0 if phase == 'idle' else 1,
            'turn_id': None if phase == 'idle' else 'turn', 'message_id': None,
            'cli_launcher_pid': 8882 if active else None,
            'cli_launcher_start': child if active else None, 'cli_launcher_lifetime': None,
            'progress_sequence': 0, 'last_progress_at': None,
            'last_outcome': 'success' if phase == 'terminal' else None,
            'updated_at': datetime.now(timezone.utc).isoformat()}


def snapshot():
    return {p.relative_to(root).as_posix(): (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
            for p in root.rglob('*') if p.is_file()}


for phase, wrapper, child_state, expected in (
    ('starting', 'alive', 'alive', 'none'), ('active', 'alive', 'alive', 'none'),
    ('idle', 'alive', 'alive', 'alarm'), ('terminal', 'alive', 'alive', 'alarm'),
    ('active', 'alive', 'dead', 'unknown'), ('idle', 'dead', 'alive', 'alarm'),
    ('idle', 'unknown', 'alive', 'unknown'), ('missing', 'unknown', 'alive', 'unknown'),
    ('idle', 'reused', 'alive', 'alarm'),
):
    if phase == 'missing':
        path.unlink(missing_ok=True)
    else:
        path.write_text(json.dumps(record(phase)), encoding='utf-8')
    before = snapshot()
    def liveness(pid):
        return (store.PROC_ALIVE if wrapper == 'reused' else wrapper) if pid == 8881 else child_state
    def token(pid):
        return ('2025-01-01T00:00:02.000000Z' if wrapper == 'reused' else start) if pid == 8881 else child
    with patch.object(store, '_process_liveness', side_effect=liveness), patch.object(store, '_process_start_token', side_effect=token), patch.object(wrapper_runtime, 'process_start_token', side_effect=token):
        observed = wrapper_runtime.observe_turn(state, 'delta')
        totals, recipients, details = counter.count(source, root, 15, include_ids=True, rule3b=True)
    assert (totals[3], totals[4]) == ((1, 0) if expected == 'alarm' else (0, 1) if expected == 'unknown' else (0, 0)), (phase, wrapper, totals, observed)
    assert len(recipients[3]) == totals[3] and len(recipients[4]) == totals[4]
    assert len(details[3]) == totals[3] and len(details[4]) == totals[4]
    assert before == snapshot()

path.write_text(json.dumps(record('idle')), encoding='utf-8')
before = snapshot()
with patch.object(store, '_process_liveness', return_value=store.PROC_DEAD), patch.object(store, '_process_start_token', return_value=None), patch.object(wrapper_runtime, 'process_start_token', return_value=None):
    out = io.StringIO()
    with patch.object(sys, 'argv', ['count-stuck2.py', str(source), str(root), '15', '--rule3b', '--ids']), contextlib.redirect_stdout(out):
        assert counter.main() == 0
    text = out.getvalue()
    assert 'rule 3b: 1 requests, 1 receivers; unknown: 0 requests, 0 receivers' in text
    assert 'rule 3b state=alert id=20251201-000003-000000-AA03 kind=question receiver=delta' in text
    assert 'request_age_minutes=' in text and 'heartbeat_age_minutes=' in text and 'private' not in text
    out = io.StringIO()
    with patch.object(sys, 'argv', ['count-stuck2.py', str(source), str(root), '15']), contextlib.redirect_stdout(out):
        assert counter.main() == 0
    assert len(out.getvalue().splitlines()) == 3 and 'rule 3b' not in out.getvalue()
assert before == snapshot()

# A wrapper record replaced between the two reads must not become a gone alarm.
view = wrapper_runtime.read_runtime(state, 'delta')
changed = dict(view, record={**view['record'], 'wrapper_generation': 'replacement'})
before = snapshot()
with patch.object(store, '_process_liveness', return_value=store.PROC_DEAD), patch.object(store, '_process_start_token', return_value=None), patch.object(wrapper_runtime, 'process_start_token', return_value=None), patch.object(wrapper_runtime, 'read_runtime', side_effect=[view, changed]):
    totals, _, _ = counter.count(source, root, 15, rule3b=True)
assert (totals[3], totals[4]) == (0, 1)
assert before == snapshot()

print('PASS: rule 3b runtime states, uncertain and absent wrapper, PID reuse; no process queries; store unchanged')
