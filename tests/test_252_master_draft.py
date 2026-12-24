"""Master's draft reservation is released when the final check skips a turn."""

import json

from agenttalk import reply_transport
from agenttalk.wrapper import draft_proof, unsent_drafts
from test_252_admission import _rescind, _run, _store, _task


def test_final_rescind_releases_an_offered_old_draft(tmp_path, monkeypatch):
    store = _store(tmp_path)
    store.set_role('alpha', 'lead')
    old = _task(store, rid='rq-old')
    store.advance_cursor('beta', old.id)
    draft = reply_transport.reply_draft_path(store, 'beta', old.id)
    draft.parent.mkdir(parents=True, exist_ok=True)
    def write_draft(_record):
        draft.write_text('unfinished answer', encoding='utf-8')
        return True

    draft_proof.proving(store, 'beta', write_draft)({'id': old.id})
    digest = unsent_drafts.discover(store, 'beta', draft, now=1767225600)['sha256']
    target = _task(store, rid='rq-next')
    offer = unsent_drafts.offer
    fired = []

    def cancel_after_offer(*args, **kwargs):
        result = offer(*args, **kwargs)
        if result:
            fired.append(_rescind(store, rid='rq-next'))
        return result

    monkeypatch.setattr(unsent_drafts, 'offer', cancel_after_offer)
    _, driven, _ = _run(store, clock=lambda: 0.0, now_iso=lambda: '2026-01-01T00:00:00+00:00')
    assert len(fired) == 1 and all(record['id'] != target.id for record in driven)
    state = json.loads(draft.with_suffix('.unsent.json').read_text(encoding='utf-8'))
    assert state['contents'][digest]['state'] == 'discovered'
