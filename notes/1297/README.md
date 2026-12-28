# Counting given-up tasks and review requests by cause (#1297)

A read-only counter. It prints only fixed cause labels, counts, the number of distinct receivers and UTC dates; no message text, subjects, names or paths.

- Run: `python -B count-given-up.py <agenttalk source folder> <store folder> [--by-day]`
- Causes: allowance or usage limit, withdrawn order taken for a failure, connection or name lookup lost, AI program could not start, message store busy, other. They are recognised by patterns in the recorded reason and error text, so a case can land in "other".
- It reads live and archived messages, the dead-letter records and the failed-delivery records with agenttalk's own readers; a requeued message counts once per failure; notices that say the message is still being retried are left out.
- `--by-day` prints the connection cause per day.
- Run it on a copy of a store taken while it is quiet. Not tested on signed or group messages.
- `test-count-given-up.py <source> <throwaway store>` builds a small fixture and checks the counts and that every file's checksum and time stay the same.

Written by the contributors' Codex architect; not part of agenttalk.
