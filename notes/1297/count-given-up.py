"""Count retained task and review delivery failures without writing the store."""

import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True

CAUSES = ("allowance_or_usage_limit", "withdrawn", "connection", "start_failure", "store_busy", "other")


def classify(*values):
    text = " ".join(value for value in values if isinstance(value, str)).casefold()
    rules = (
        ("withdrawn", r"rescind|withdrawn|withdrawal|order.{0,20}cancel(?:led|ed)"),
        ("allowance_or_usage_limit", r"usage[_ -]limit|allowance|quota|(?:five[_ -]hour|seven[_ -]day).{0,30}reject"),
        ("store_busy", r"(?:store|bus|ledger|lock|generation guard).{0,45}(?:busy|contention|contended|lock|refus|timeout)|(?:lock|contention).{0,20}(?:store|bus)|could not acquire.{0,30}generation guard|lockcontention"),
        ("connection", r"enotfound|eai_again|dns|name resolution|name lookup|connection|network|internet|cannot reach|can.t reach|econn|broken pipe"),
        ("start_failure", r"never.started|could not start|cannot start|failed to start|unable to (?:start|launch)|spawn|executable.{0,25}not found|filenotfound|no such file"),
    )
    return next((cause for cause, pattern in rules if re.search(pattern, text)), "other")


def day(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        when = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return when.astimezone(timezone.utc).date().isoformat()
    except (ValueError, OverflowError):
        return None


def tail_text(value):
    if not isinstance(value, dict) or not isinstance(value.get("lines"), list):
        return ""
    return " ".join(line.get("text", "") for line in value["lines"]
                    if isinstance(line, dict) and isinstance(line.get("text", ""), str))


def read_count(source, root):
    source = source.resolve()
    package_root = source if (source / "agenttalk").is_dir() else source / "src"
    if not (package_root / "agenttalk" / "__init__.py").is_file():
        raise ValueError("source unavailable")
    sys.path.insert(0, str(package_root))
    from agenttalk import signing
    from agenttalk.store import Message, Store, _is_dead_letter_payload, store_fence_allows, validate_agent_name
    from agenttalk.wrapper.obligations import DetectionCommitGate, PolicySnapshot

    root = root.resolve()
    if root.name == ".agenttalk":
        root = root.parent
    if not store_fence_allows(root):
        raise PermissionError("store fence")
    store = Store(root)
    config = store.load_config()
    roster = Store._known_roster(config)
    if not roster:
        raise ValueError("missing roster")
    require_signature = store.signing_enforced()
    project_id = store.project_id() if require_signature else None
    key = signing.load_key(project_id) if require_signature else None

    def checked(message):
        message.validate(roster)
        if require_signature:
            signing.verify_message(message.to_dict(), key, expected_key_id=project_id)
        return message

    if store.list_invalid_messages():
        raise ValueError("invalid live messages")
    messages = {message.id: message for message in store.valid_messages()}
    archived_dead = []
    for place, agent, folder, names in store._message_folders():
        if place == "purged":
            validate_agent_name(agent)
            for name in names():
                if _is_dead_letter_payload(name):
                    archived_dead.append((agent, folder / name))
        elif place in {"set aside by a reset", "compacted away", "archived by a reset"}:
            paths = [folder / name for name in names() if name.endswith(".json") or ".json." in name]
            if paths:
                scanned, invalid = store._scan_messages_with_paths(paths=paths, compacted=True)
                if invalid:
                    raise ValueError("invalid archived messages")
                for message, _ in scanned:
                    checked(message)
                    prior = messages.get(message.id)
                    if prior is not None and prior.to_dict() != message.to_dict():
                        raise ValueError("conflicting message copies")
                    messages[message.id] = message

    # Key by the receiver and the persisted payload name; each requeue gets a
    # new message ID, while a matching notice describes the same failure.
    failures = {}
    payload_by_id = {}

    def add(agent, ident, kind, timestamp, *reason):
        if kind not in {"task", "review-request"}:
            return
        validate_agent_name(agent)
        if not isinstance(ident, str) or not ident:
            raise ValueError("missing failure identity")
        failure = failures.setdefault((agent, ident), {"agent": agent, "date": None, "reason": []})
        recorded_day = day(timestamp)
        if recorded_day and (failure["date"] is None or recorded_day < failure["date"]):
            failure["date"] = recorded_day
        failure["reason"].extend(value for value in reason if isinstance(value, str))

    for entry in store.list_dead_letters():
        agent, ident = entry.get("agent"), entry.get("message_id")
        if entry.get("sidecar_unreadable"):
            raise ValueError("unreadable dead-letter details")
        data = store.read_dead_letter_payload(agent, ident)
        if data is None:
            raise ValueError("unreadable dead letter")
        message = checked(Message.from_raw(json.loads(data)))
        if message.recipient != agent:
            raise ValueError("dead-letter recipient mismatch")
        payload_by_id[(agent, ident)] = message
        add(agent, ident, message.kind, entry.get("deadlettered_at") or entry.get("last_at"),
            entry.get("class"), entry.get("last_reason"), tail_text(entry.get("child_output_tail")))

    for agent, path in archived_dead:
        ident = path.name[:-5]
        message = checked(Message.from_raw(json.loads(path.read_text(encoding="utf-8"))))
        if message.recipient != agent:
            raise ValueError("archived recipient mismatch")
        sidecar = path.with_name(ident + ".deadletter.json")
        try:
            entry = json.loads(sidecar.read_text(encoding="utf-8"))
        except FileNotFoundError:
            entry = {}
        if not isinstance(entry, dict):
            raise ValueError("invalid sidecar")
        payload_by_id[(agent, ident)] = message
        add(agent, ident, message.kind, entry.get("deadlettered_at") or entry.get("last_at"),
            entry.get("class"), entry.get("last_reason"), tail_text(entry.get("child_output_tail")))

    for message in messages.values():
        meta = message.meta or {}
        if str(meta.get("dead_letter", "")).casefold() != "true":
            continue
        disposed = str(meta.get("dl_disposed", "")).casefold()
        if disposed == "false" or (disposed != "true" and not re.search(
                r"\bDEAD-LETTERED\s+message\b", message.body)):
            continue
        ident = meta.get("dl_msg_id")
        if not isinstance(ident, str) or not ident:
            raise ValueError("unidentified notice")
        agent = message.sender
        original = payload_by_id.get((agent, ident)) or messages.get(ident)
        match = re.search(r"\bkind=(task|review-request)\b", message.body)
        kind = original.kind if original else (match.group(1) if match else None)
        if kind is None:
            raise ValueError("notice kind unavailable")
        # The rest of the notice contains boilerplate about unrelated causes.
        reason = re.search(r"\bReason:\s*(.*?)(?:\s+Inspect:|$)", message.body, re.DOTALL)
        add(agent, ident, kind, message.ts, reason.group(1) if reason else "")

    gate = DetectionCommitGate(store, roster[0], PolicySnapshot.inactive(), fence="read-only")
    if gate.path.exists() or gate.epoch_anchor_path.exists():
        ledger = gate._load(create=False)
        for rows in ledger["delivery_index"].values():
            if not isinstance(rows, list):
                raise ValueError("invalid delivery index")
            for row in rows:
                if not isinstance(row, dict) or row.get("state") != "delivery_failed":
                    continue
                agent, ident = row.get("responder"), row.get("inbound_id")
                original = messages.get(ident) or payload_by_id.get((agent, ident))
                if original is None:
                    raise ValueError("unidentified delivery failure")
                admission = ledger["obligations"].get(row.get("key_digest")) or {}
                if not isinstance(admission, dict):
                    raise ValueError("invalid delivery admission")
                add(agent, ident, original.kind, admission.get("exhausted_at"), row.get("reason"))
    return failures


def main():
    try:
        args = sys.argv[1:]
        if args.count("--by-day") > 1:
            raise ValueError("duplicate option")
        by_day = "--by-day" in args
        args = [arg for arg in args if arg != "--by-day"]
        if len(args) != 2:
            raise ValueError("expected source and store")
        failures = read_count(Path(args[0]), Path(args[1]))
    except Exception as exc:
        if isinstance(exc, PermissionError) or type(exc).__name__ == "StoreFenceError":
            print("Cannot count: access was refused.", file=sys.stderr)
        else:
            print("Cannot count: retained records are unavailable or invalid.", file=sys.stderr)
        return 2
    groups = defaultdict(list)
    for failure in failures.values():
        groups[classify(*failure["reason"])].append(failure)
    for cause in CAUSES:
        items = groups[cause]
        dates = sorted(item["date"] for item in items if item["date"])
        undated = len(items) - len(dates)
        print(f"{cause} count={len(items)} receivers={len({item['agent'] for item in items})} "
              f"first={dates[0] if dates else 'unknown'} last={dates[-1] if dates else 'unknown'} undated={undated}")
    if by_day:
        days = defaultdict(list)
        for item in groups["connection"]:
            days[item["date"] or "unknown"].append(item)
        for date, items in sorted(days.items()):
            print(f"connection_day date={date} count={len(items)} receivers={len({item['agent'] for item in items})}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
