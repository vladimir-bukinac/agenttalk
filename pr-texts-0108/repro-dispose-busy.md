# Reproduction: a continuous wrapper ends when the set-aside step after the third failed turn meets a busy store

Run on main bcb17a19 by the contributor team's Claude developer, for the maintainers (reproduction only, no repair).

------------------------------------------------------------------------
Reproduced on main bcb17a19, by running it and not only by reading. Nothing was repaired, nothing was pushed, and no issue was filed. Time used: about one hour.

In plain words: after the third failed turn, the wrapper first records the warning to the operator, and that step survives a busy store. Then it sets the message aside, and that step has no protection. If the store lock stays busy longer than main's 10-second wait, or if a write fails there (file in use, disk full), the whole wrapper ends with exit code 2 and a one-line message. The recorded state is exactly the one the maintainers saw: escalated true, escalation_routed false, no dead letter. Nothing is lost in any row. A lock wait of 5 s is harmless: the set-aside step simply waits and finishes.

How it was run:
- main's real `agenttalk wrap --for worker --cli claude --loop --dead-letter-escalate-after 3`, from an LF export of bcb17a19, in a throwaway store.
- A stand-in provider fails every turn (class ambiguous_or_unknown).
- Only the provider start check (preflight_launch_runtime, select_runtime_mode) is replaced, as in the project's own wrap tests.
- One fault is added only after the third failed turn. For the lock rows, a second process of mine took main's message-publication lock right after the warning was recorded, that is, at the start of the set-aside step.
- "Disk full" and "file in use" are simulated errors raised inside the probe process. No disk was filled and no real file was held.
- Each row then runs a restart without the fault.

| Row (fault at the set-aside step) | Wrapper ends? Text, exit | Message after the end | Restart | Record after the end |
|---|---|---|---|---|
| none (baseline) | no; ran to the probe's time limit, exit 0 | set aside: file and its record in the dead-letter folder, cursor past it | not needed | cleared after the set-aside |
| publication lock held 5 s | no; the set-aside waited 5.0 s, then finished; exit 0 | set aside | not needed | escalated true, routed false before the set-aside; cleared after |
| publication lock held 15 s (main waits 10 s) | YES, exit 2: "agenttalk: could not acquire the generation guard for message publication at <store>\.agenttalk\.message-publication.generation after waiting 10.0 s" | still first in line: file in messages/, cursor not past, no dead letter | recovers: at start it sets the message aside without a new turn, exit 0 | escalated true, escalation_routed false, attempts 3, no dead letter |
| file in use (simulated WinError 32 when the file is moved, store.py:5913) | YES, exit 2: "agenttalk: [WinError 32] The process cannot access the file because it is being used by another process" | still first in line | recovers, as above | escalated true, routed false, no dead letter |
| disk full (simulated ENOSPC when the dead-letter record is written, store.py:5930) | YES, exit 2: "agenttalk: [Errno 28] No space left on device" | half set aside: the message file is already in the dead-letter folder, without its record; cursor NOT past it | does NOT finish it: the restart runs with no turn and no change, because the loop no longer sees a message that is not in messages/ | escalated true, routed false, attempt record stays |
| store.clear_attempt inside the set-aside (simulated ENOSPC, store.py:5938) | YES, exit 2, Errno 28 | set aside (file and record in the folder), cursor NOT past it | does not finish it (no change) | escalated true, routed false, attempt record stays |
| recv_api.commit, resolve-note branch (simulated ENOSPC, loop.py:1333) | YES, exit 2, Errno 28 | still first in line | recovers (cursor past, record cleared); the probe restart then ended exit 1 (see note 3) | escalated false (this branch does not warn, by design), attempt record stays |
| store.clear_attempt, resolve-note branch (simulated ENOSPC, loop.py:1334) | YES, exit 2, Errno 28 | consumed: cursor past it (a resolve note is meant to be skipped), nothing lost | runs normally, exit 0; the leftover attempt record stays | escalated false, attempt record stays |

The cause, in main bcb17a19:
1. **The set-aside step is not protected.** wrapper/loop.py:1342-1346: `_dispose` calls `commit_gate.validate_no_admission_authority(record, ..., side_effect=_put_aside)` directly. It does not go through `_await_lock` (loop.py:1089-1146), which retries a busy lock in place for the other gate steps. The plain branch at loop.py:1355 (`_put_aside()`) is not protected either. So any error in the set-aside leaves run_loop.
2. **Every continuous wrapper takes this path.** cli.py:16649 always builds the commit gate, and loop.py:1763-1773 sets `legacy_gate_resolution` when no checking policy is set. So the set-aside always runs inside `with self.store._message_publication_lock():` (wrapper/obligations.py:5819). That lock waits 10 s by default (store.py:2749). After that it raises LockContention (store.py:454), a TimeoutError and so an OSError.
3. **How the wrapper ends.** cli.py:16732-16737 (`_wrap_loop_mode`: `except BaseException: _record_exit_and_release(); raise`), then cli.py:22563 (`main`: `except (ValueError, FileNotFoundError, OSError)`) prints "agenttalk: <error>" and returns 2. This gives exit 2 with one line and no traceback.
4. **Why the record says escalated true and routed false.** `_escalate_once` (loop.py:1403-1420) swallows an error of the warning and writes escalated=true / routed=false before `_dispose` runs. The third-turn branch is loop.py:2831-2838; the watchdog branch at loop.py:2802-2809 goes through the same `_dispose`.
5. **Why a restart recovers the first rows.** At start, loop.py:2360-2367 warns again and sets the head aside without a paid turn (its comment: "a relaunch re-disposes here").
6. **Why the disk-full and clear_attempt rows stay half done.** `store.dead_letter` (store.py:5864-5941) moves the file first (5913), then writes the record (5930), clears (5938) and moves the cursor last (5939). After the move, the loop's next_record no longer sees the message, so a restart cannot finish the step. The cursor catches up only when a later message is committed, and the attempt record lingers. The method's own docstring calls this a known follow-up.

Notes:
1. In my probe, routed=false was written before the lock was taken: nothing routed the warning in the throwaway store. So the probe shows the recorded state, but not whether a busy store made the maintainers' warning go unrouted.
2. To reach "the third failed turn", the probe uses `--dead-letter-escalate-after 3`; the default is 20. The maintainers' state (escalated at the third turn) matches that branch or the watchdog branch, and both end in the same `_dispose`.
3. The exit 1 on the restart of the recv_api.commit row comes from my simulation, not from the product. The probe forces the resolve-note branch for an ordinary message that has no `dead_letter_msg_id`, and loop.py:1366 reads that key (KeyError). A real resolve note has it. That restart had already moved the cursor and cleared the record.
4. Throwaway stores: the baseline and the 15 s row each had their own store. The other six rows all ran in one throwaway store, the 5 s row's, because my loop's later `agenttalk scratch store` calls did not give new stores. Every fact in the table is read per message id, so the table is unaffected; only the total dead-letter counts added up across rows. I published lesson kn-c0aed0083f55 about this.
5. Rules: CPU was 28-57% before each row (77% on one early baseline try), all under 80%. Each process was started at below-normal priority with affinity 0x7FF. Its environment was built from scratch with a made-up secret, and that secret appears in no output. I stopped exactly one process, by its own id: the first baseline wrapper, which had no message to work on and ran until the runner's 240 s limit. Every other process ended by itself.

