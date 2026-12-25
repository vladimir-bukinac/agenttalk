# Probe for the two left-out #1194 cases (A: retry, B: restart / interrupted resume)

Built by our Claude developer while moving the #1256 piece onto batch/last-pkg 64d1fa37
(fork fix/1256-on-last, head 432ad5c6). Run it as a pytest file inside a checkout of that head:
copy probe_cases.py into tests/ and run `python -m pytest -q tests/probe_cases.py`.
It drives agenttalk's own wrapper loop and gate on a throwaway store (a stand-in agent program,
the stop written to the ledger) and writes probe-cases.jsonl next to where you run it.
probe-cases.jsonl here is the output of our run: one line per step, with agenttalk status --json
and commit-gate status for the agent.
