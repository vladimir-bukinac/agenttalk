# Plan #1238: read reports and closed error output

**Proposed; for the builder and reviewers.** After #1237, make read reports point to the right project, clear hidden page tails safely, and preserve exit codes if error output disappears. Update the help and odd-date warning. No product change is built here.

**Impact:** `cli.py` receipt, page selection, parser and error handling; `README.md`; `store.py` odd-ID warning; read and CLI tests. Preserve text/JSON, `--quiet`, `--include-control`, Windows and embedded `main()` behavior. Leave `store.py` lines 780–1100 untouched.

1. **Wrong-project hints, cap 18 program lines.** `_consuming_read_receipt` and `_do_recv` omit `--root` from their recovery/ack commands. Pass the arguments and reuse `_cmd_here`: hints name the chosen root, or a safe placeholder when it cannot be rendered. Red tests: two stores; run from outside the chosen root and execute the safe hint; exercise spaces and unsafe characters. Inventory other hints separately.

2. **Hidden tail, cap 14.** `_recv_prefix_length` ends at the Nth visible message, leaving following composing/progress records unread. Extend the same snapshot's prefix through consecutive hidden controls, stopping before the next visible message; commit the tail only after successful output. Red tests: bounded drain and `recv --ack`, text and JSON, hidden-only, interleaved/trailing controls, `--include-control`, next visible message and output failure. Update the existing paging test's cursor assertions; never consume arrivals outside the snapshot.

3. **Help, cap 0.** README code 7 also covers `wait` when an operator question is already resolved. `recv --limit` help must say `--ack --since` ahead of the cursor also marks earlier unread messages. Red help assertions and an ahead-floor test; behavior stays.

4–5. **Closed stderr, shared cap 50.** Invalid `ack`, an unbounded consuming pipe, peek, unknown `check`, and parser errors can lose their intended status when stderr breaks. A repair was reported checked at `d95a9c96`; this candidate still has direct writes, so test its actual base before duplicating that repair. In `cmd_ack`, the guard, `cmd_check`, parser and `main`/`console_main`, use a bounded safe-error path and real-entry-point flush handling, preserving status for immediate failures, buffered shutdown and argparse `SystemExit`. Red subprocess tests: disconnected stderr buffered/unbuffered; expect ack/guard/usage 2, unknown check 4 and peek 0, with cursors unchanged. Preserve normal stderr and existing 7/130 outcomes.

6. **No `flush`, cap 4.** `console_main`'s final flush assumes the method exists. Treat absence as unavailable without closing a working embedded stream. Red test a successful consuming read with a write-only error stream; retain flush-failure tests.

7. **Odd-ID wording, cap 2.** `store.py`'s warning asks about a cancelled request even for an ordinary message. Say “ask the sender about the message”; keep the cautious backup advice. Update `test_1112_odd_ids.py` for ordinary and request messages; change no validation.

**Order:** build 1–3 together (cap 32 lines), then 4–6 (cap 54), then 7 (cap 2). Total hard cap **88 program lines**, excluding tests and prose; split and re-estimate if necessary. Existing receipt tests cover hidden-only input, partial writes and disconnected stderr. All new tests are failing-first; none were run for this plan.
