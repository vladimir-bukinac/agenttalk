# Probes for the third package (0f001349), by our Codex reviewer, 2026-12-24

Run against an export of 0f001349 with its src on the path. Replace SCRATCH_DIR by an empty folder of your own and EXPORT_DIR by the export.

- delivery-probe.py: a sent answer kept in archived/compacted with an old file date is reported as never delivered (P1a).
- delivery-reset.py: a sent answer kept in a reset aside folder is reported as never delivered (P1b).
- delivery-retry.py: the search before an automatic retry.
- cleanup-suffix.py: dated archive copies when the plain name is absent (P2, later list).
- probe.py, matrix.py, stops.py, text-probe.py, extra.py: the reset probes again (missing and null id, second reset, init --force, refusals, stops, wording).
