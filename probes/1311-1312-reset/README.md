# Probes for #1311 and #1312 (reset), by our Codex reviewer, 2026-12-24

Run against an export of cce19d06 with its src on the path. Replace SCRATCH_DIR by an empty folder of your own.

- probe.py: missing session id; the state move and the undo of messages are refused; then finish_stopped_reset deletes the message (P1).
- matrix.py: 16 forward and undo refusals with a valid session id (all files kept).
- stops.py: 18 stop points in forward and undo steps (all files kept).
- text-probe.py: the archive-rename refusal and the full-disk wording (the two P2).
