# Counting the three stuck-request rules (#33)

A read-only counter. It prints only three counts and, per rule, the number of distinct receivers.

- Run: `python -B count-stuck2.py <agenttalk source folder> <store folder> <limit in minutes> [--ids]`
- `--ids` also prints, for rules 2 and 3, each flagged request's id, kind, receiver, request age and heartbeat age in minutes (never message text).
- Rule 1: today's deadman rule (`deadman.check`, the stale obligation bucket).
- Rule 2: a request its receiver has not read for longer than the limit (read position and scoped seen mark compared with the request).
- Rule 3: as rule 2, and the receiver's heartbeat is older than its own supervisor limit. A missing heartbeat is left out; an unreadable one stops the count.
- It writes nothing in the normal scan. Run it on a copy of a store taken while it is quiet: a store that changes during the count can give a mixed snapshot.
- Not tested on signed or group (broadcast) messages.
- `test-count-stuck2.py <source> <throwaway store>` builds a small fixture and checks the counts and that every file's checksum and time stay the same.

Written by the contributors' Codex architect; not part of agenttalk.
