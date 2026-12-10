"""Validate and replay a member's pause without changing task completion."""

STATE_RULE = "pause_state must be paused and paired with pause_reason on an accepted task-response"
REASON_RULE = "pause_reason must be one printable line of 1 to 64 UTF-8 bytes"


class PauseHistory(list):
    """Validated messages with their independent publication-order evidence."""


def with_order(messages, store):
    if not any("pause_state" in m.meta or "pause_reason" in m.meta for m in messages):
        return messages
    result = PauseHistory(messages)
    result.pause_order, result.pause_durable = store.publication_ordered_messages_with_durability(messages)
    return result


def validate(kind, meta):
    if "pause_state" not in meta and "pause_reason" not in meta:
        return False
    if (
        kind != "task-response"
        or meta.get("status") != "accepted"
        or meta.get("pause_state") != "paused"
        or "pause_reason" not in meta
    ):
        raise ValueError(STATE_RULE)
    reason = meta["pause_reason"]
    try:
        valid = (
            isinstance(reason, str)
            and bool(reason.strip())
            and reason.isprintable()
            and len(reason.encode("utf-8")) <= 64
        )
    except UnicodeEncodeError:
        valid = False
    if not valid:
        raise ValueError(REASON_RULE)
    return True


def projection(messages, opener, durable=True):
    """Return the pause and whether this member's pause window is open."""
    messages = [
        m
        for m in messages
        if isinstance(getattr(m, "meta", None), dict)
        and all(isinstance(getattr(m, field, None), str) for field in ("id", "kind", "sender", "recipient"))
    ]
    rid, requester, member = opener.meta.get("request_id"), opener.sender, opener.recipient
    member_openers = set()
    pause, closed, changes = None, True, []
    replaced = any(m.kind == "task" and m.meta.get("supersedes") == rid for m in messages)
    for m in messages:
        if m.meta.get("request_id") != rid:
            continue
        if m.kind == "task" and m.sender == requester and m.recipient == member:
            member_openers.add(m.id)
            closed, pause, changes = False, None, []
        elif m.kind == "rescind" and m.sender == requester:
            closed, pause, changes = True, None, []
        elif m.kind == "task-response" and m.sender == member and m.recipient == requester:
            status = m.meta.get("status")
            if status in ("done", "declined") or (status is None and m.meta.get("verdict")):
                closed, pause, changes = True, None, []
            elif status == "accepted" and not closed:
                try:
                    is_pause = validate(m.kind, m.meta)
                except ValueError:
                    continue
                if is_pause and m.meta.get("in_reply_to") not in member_openers:
                    continue
                changes.append(is_pause)
                pause = {"state": "paused", "since": m.ts, "reason": m.meta["pause_reason"]} if is_pause else None
    if not durable and not closed and True in changes and False in changes:
        pause = {"state": "unknown"}
    return (None if replaced else pause), not closed
