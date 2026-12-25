# Matrix: open-questions list and bare request numbers (#1319, #1320)

Measured by our Codex architect with real agenttalk commands on throwaway stores.
Versions: the released 0.108.0 (tag v0.108.0) and batch/last-pkg 9401d054 (the final head c8fe1f29 adds only a wrapper retry fix).

- matrix.md: the table, one row per history, both versions side by side, and the method.
- matrix.py, matrix_extra.py: the runner; pass the export folder of a version (its src is put on the path).
- marks.json: the marks per row (R right, W silently wrong under the test intention, F+ refused with a working printed command, F? refused without one that worked, U not assessed).
- *-raw.jsonl: raw output per version. Local folder names are replaced by <scratch>.
