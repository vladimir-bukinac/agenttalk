"""The advisory "next move overdue" pilot (#1019, slice 1): how long each seat's owed move has waited.

It times two kinds of pairwise work only: an owed task (the clock starts at the message that last handed the
seat the move) and an unread reply (the clock starts at the oldest unread event). Broadcasts, open relays and
other owed kinds are only counted, never timed. Progress notes, chatter and heartbeats never move a clock.

Read-only: it never sends, writes, wakes or raises for bad data. A failed read or a bad setting becomes a
problem, which the caller shows; it never turns into silence.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone

from agenttalk import lead_relay
from agenttalk import threads as _threads
from agenttalk.store import OPENER_KINDS, Message, Store

DEFAULT_LIMIT_SECONDS = 1800
_TIMED_ACTIONS = ("reply", "read-reply")


@dataclass(frozen=True)
class NextMoveRow:
    seat: str
    request_id: str
    action: str
    kind: str  # owed-task | unread-reply | broadcast | relay | other
    coverage: str  # covered | outside
    clock_msg_id: str
    age_seconds: float | None
    age_unknown: bool
    title: str | None


@dataclass(frozen=True)
class NextMoveProblem:
    code: str  # history_unreadable | seat_state_damaged | setting_invalid
    seat: str | None
    detail: str


@dataclass(frozen=True)
class NextMoveReport:
    limit_seconds: float | None
    rows: list[NextMoveRow]
    problems: list[NextMoveProblem]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _limit(config: dict) -> float | None:
    """``overdue.next_move_seconds``: missing or null is the default; only a finite positive number counts."""
    overdue = config.get("overdue")
    if overdue is None:
        return DEFAULT_LIMIT_SECONDS
    value = overdue.get("next_move_seconds") if isinstance(overdue, dict) else "invalid"
    if value is None:
        return DEFAULT_LIMIT_SECONDS
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        return None
    return value


def _limit_text(limit: float) -> str:
    return f"{int(limit // 60)}m" if limit % 60 == 0 else f"{limit:g}s"


def _opener_id(group: list[Message]) -> str:
    return next((m.id for m in group if m.kind in OPENER_KINDS), group[0].id if group else "")


def collect(
    store: Store, *, valid_messages: list[Message], problems: list[dict], now: datetime | None = None
) -> NextMoveReport:
    """The pilot's rows and problems from the caller's one checked scan (``validated_messages_with_problems``)."""
    now = now or _now()
    found: dict[tuple[str, str | None], NextMoveProblem] = {}

    def problem(code: str, seat: str | None, detail: object) -> None:
        found.setdefault((code, seat), NextMoveProblem(code, seat, str(detail)[:200]))

    for p in problems:
        problem("history_unreadable", None, f"{p.get('reason')}: {p.get('id')}")
    limit = _limit(store.load_config())
    if limit is None:
        problem("setting_invalid", None, "overdue.next_move_seconds must be a finite positive number")
    retired = set(store.retired_agents())
    grouped = _threads.group_messages_by_request_id(valid_messages)
    broadcast = {
        rid
        for rid, group in grouped.items()
        if any(m.kind in OPENER_KINDS and (m.meta or {}).get("broadcast_id") for m in group)
    }
    rows: list[NextMoveRow] = []
    seats = [seat for seat in store.active_agents() if seat not in retired]
    for seat in seats:
        cursor, cursor_problem = store.cursor_checked(seat)
        state, state_problem = store.read_threadstate_checked(seat)
        damaged = cursor_problem or state_problem
        if damaged:
            problem("seat_state_damaged", seat, damaged)
        closed = {rid for rid, entry in state.items() if isinstance(entry, dict) and entry.get("closed") is True}
        for t in _threads.derive_threads(
            valid_messages, agent=seat, cursor=cursor, now=now, closed_rids=closed, retired=retired, grouped=grouped
        ):
            if t.next_action not in _TIMED_ACTIONS:
                continue
            if t.is_broadcast or t.request_id in broadcast:
                kind = "broadcast"
            elif t.next_action == "read-reply":
                kind = "unread-reply"
            else:
                kind = "owed-task" if t.opener_kind == "task" else "other"
            if kind in ("broadcast", "other"):
                rows.append(
                    NextMoveRow(
                        seat,
                        t.request_id,
                        "reply",
                        kind,
                        "outside",
                        _opener_id(grouped.get(t.request_id, [])),
                        None,
                        False,
                        None,
                    )
                )
                continue
            if limit is None:
                continue
            unknown = bool(damaged) or t.clock_at is None
            age = None if unknown else (now - t.clock_at).total_seconds()
            if age is not None and age <= limit:
                continue
            move = f'{seat}\'s move on "{t.subject or t.request_id}"'
            title = (
                f"elapsed time unknown: {move}"
                if unknown
                else f"elapsed time requiring a check (limit {_limit_text(limit)}): {move}"
            )
            rows.append(
                NextMoveRow(
                    seat,
                    t.request_id,
                    t.next_action,
                    kind,
                    "covered",
                    t.clock_msg_id or t.last_msg_id,
                    age,
                    unknown,
                    title,
                )
            )
    for lead in seats:
        if lead_relay.is_lead_like(store, lead):
            for ob in lead_relay.open_obligations(lead_relay.derive(valid_messages, lead, retired=retired)):
                rows.append(
                    NextMoveRow(lead, ob.request_id, "reply", "relay", "outside", ob.declaration_id, None, False, None)
                )
    rows.sort(key=lambda r: (r.clock_msg_id, r.seat, r.request_id))
    return NextMoveReport(limit, rows, list(found.values()))
