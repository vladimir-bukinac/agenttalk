"""Count old obligations using the supplied Agenttalk source; read-only."""

import math
import sys
from datetime import datetime, timezone
from pathlib import Path

# Importing Python source must not create __pycache__ in the supplied tree.
sys.dont_write_bytecode = True


def count(source, root, minutes, include_ids=False, rule3b=False):
    if not math.isfinite(minutes) or minutes <= 0:
        raise ValueError("invalid limit")
    source = source.resolve()
    package_root = source if (source / "agenttalk").is_dir() else source / "src"
    if not (package_root / "agenttalk" / "__init__.py").is_file():
        raise ValueError("source not found")
    sys.path.insert(0, str(package_root))
    from agenttalk import deadman, supervisor, threads
    from agenttalk.store import Store, _ID_RE, store_fence_allows
    if rule3b:
        from agenttalk import store as store_module, wrapper_runtime

    root = root.resolve()
    if root.name == ".agenttalk":
        root = root.parent
    if not store_fence_allows(root):
        raise PermissionError("store is outside the permitted fence")
    store = Store(root)
    now = datetime.now(timezone.utc)
    seconds = minutes * 60
    _, report = deadman.check(store, threshold_seconds=seconds, now=now)
    if report.get("status") not in {"ok", "alarm"}:
        raise ValueError("deadman scan failed")
    obligations = report["buckets"]["stale_obligation"]
    totals = [len(obligations), 0, 0, 0, 0]
    recipients = [{item["agent"] for item in obligations}, set(), set(), set(), set()]
    details = [[], [], [], [], []]

    # All input messages pass the same roster and signature checks as deadman.
    messages = store.valid_messages()
    grouped = threads.group_messages_by_request_id(messages)
    roster = store.load_config().get("agents") or []
    retired = set(store.retired_agents())
    sup_path = store.dir / "supervisor.json"
    sup = supervisor.load_supervisor_config(sup_path) if sup_path.exists() else {}
    sup_agents = sup.get("agents", {})
    if not isinstance(sup_agents, dict):
        raise ValueError("invalid supervisor config")
    for agent in roster:
        # Unlike the legacy tolerant cursor helper, an unreadable/malformed file
        # cannot safely be interpreted as an empty read position.
        cursor_path = store.state_dir / f"{agent}.cursor"
        try:
            cursor = cursor_path.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            cursor = ""
        if cursor and not _ID_RE.fullmatch(cursor):
            raise ValueError("invalid cursor")
        state = store._threadstate_or_none(agent)
        if state is None:
            raise ValueError("unreadable thread state")
        closed = {rid: entry.get("closed_through") for rid, entry in state.items()
                  if isinstance(entry, dict) and entry.get("closed") is True}
        rows = threads.derive_threads(messages, agent=agent, cursor=cursor, now=now,
                                      grouped=grouped, closed_rids=closed, retired=retired)
        for row in rows:
            if row.state != "owed-inbound":
                continue
            copies = [m for m in grouped[row.request_id]
                      if m.kind == row.opener_kind and m.sender == row.opener_sender
                      and m.recipient == agent]
            if not copies:
                continue
            request = max(copies, key=lambda m: m.id)
            entry = state.get(row.request_id, {})
            if not isinstance(entry, dict):
                raise ValueError("invalid thread state")
            seen = entry.get("seen_msg_id", "")
            if not isinstance(seen, str) or (seen and not _ID_RE.fullmatch(seen)):
                raise ValueError("invalid scoped read position")
            issued = deadman._parse_ts(request.ts)
            if issued is None:
                raise ValueError("invalid request time")
            request_age = (now - issued).total_seconds()
            if request.id <= max(cursor, seen) or request_age < seconds:
                continue
            totals[1] += 1
            recipients[1].add(agent)
            heartbeat, unreadable = store.read_heartbeat_status(agent)
            if unreadable:
                raise ValueError("unreadable heartbeat")
            if heartbeat is None:
                if include_ids:
                    details[1].append((request.id, request.kind, agent, request_age, None))
                continue  # No measured age; do not claim it is older than a limit.
            agent_cfg = sup_agents.get(agent) or {}
            if not isinstance(agent_cfg, dict):
                raise ValueError("invalid agent config")
            skew = supervisor.resolve_health_timing(sup, agent_cfg)["heartbeat_skew_seconds"]
            age = supervisor.authoritative_heartbeat_age_seconds(
                heartbeat, now_epoch=now.timestamp(), heartbeat_skew_seconds=skew)
            threshold = supervisor.resolve_stuck_after(sup, agent_cfg)
            if age is None or not math.isfinite(threshold) or threshold <= 0:
                raise ValueError("untrusted heartbeat or limit")
            if include_ids:
                detail = (request.id, request.kind, agent, request_age, age)
                details[1].append(detail)
            if age > threshold:
                totals[2] += 1
                recipients[2].add(agent)
                if include_ids:
                    details[2].append(detail)
                if rule3b:
                    view, facts = wrapper_runtime.observe_turn(store.state_dir, agent)
                    turn = facts.get("state") if isinstance(facts, dict) else None
                    outcome = None
                    if turn in {"waiting", "finished"}:
                        outcome = 3
                    elif turn not in {"running", "starting"}:
                        outcome = 4
                        record = view.get("record") if view.get("status") == wrapper_runtime.STATUS_VALID else None
                        if turn != "ended" and record and store_module._start_token_kind(record.get("wrapper_start")):
                            identity = store_module._probe_owner_identity(record["wrapper_pid"], record["wrapper_start"])
                            again = wrapper_runtime.read_runtime(store.state_dir, agent)
                            if again.get("record") == record and identity in {
                                    store_module.OWNER_IDENTITY_DEAD, store_module.OWNER_IDENTITY_PID_REUSED}:
                                outcome = 3
                    if outcome is not None:
                        totals[outcome] += 1
                        recipients[outcome].add(agent)
                        if include_ids:
                            details[outcome].append(detail)
    return totals, recipients, details


def main():
    try:
        args = sys.argv[1:]
        if args.count("--ids") > 1 or args.count("--rule3b") > 1:
            raise ValueError("duplicate option")
        include_ids = "--ids" in args
        rule3b = "--rule3b" in args
        args = [arg for arg in args if arg not in {"--ids", "--rule3b"}]
        if len(args) != 3:
            raise ValueError("expected source, store, minutes")
        totals, recipients, details = count(Path(args[0]), Path(args[1]), float(args[2]), include_ids, rule3b)
    except Exception as exc:  # No paths, names or message content in error output.
        if isinstance(exc, PermissionError) or type(exc).__name__ == "StoreFenceError":
            print("Cannot count: store access was refused.", file=sys.stderr)
        else:
            print("Cannot count: input, trust, or store state is unavailable or invalid.", file=sys.stderr)
        return 2
    for index in range(3):
        print(f"rule {index + 1}: {totals[index]} requests, {len(recipients[index])} receivers")
    if rule3b:
        print(f"rule 3b: {totals[3]} requests, {len(recipients[3])} receivers; "
              f"unknown: {totals[4]} requests, {len(recipients[4])} receivers")
    for index in (1, 2):
        for message_id, kind, receiver, request_age, heartbeat_age in details[index]:
            heartbeat = "unknown" if heartbeat_age is None else f"{heartbeat_age / 60:.2f}"
            print(f"rule {index + 1} id={message_id} kind={kind} receiver={receiver} "
                  f"request_age_minutes={request_age / 60:.2f} heartbeat_age_minutes={heartbeat}")
    if rule3b:
        for index, state in ((3, "alert"), (4, "unknown")):
            for message_id, kind, receiver, request_age, heartbeat_age in details[index]:
                print(f"rule 3b state={state} id={message_id} kind={kind} receiver={receiver} "
                      f"request_age_minutes={request_age / 60:.2f} heartbeat_age_minutes={heartbeat_age / 60:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
