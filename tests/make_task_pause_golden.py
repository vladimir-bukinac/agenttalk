"""Make tests/golden/task_pause_unpaused_89457248.json (#1027 part 1, test g).

Run once against the BASE code (master 89457248, before any pause code), from the repository root:

    PYTHONPATH=src python tests/make_task_pause_golden.py

It builds the unpaused store of ``tests/test_task_pause.py`` in a throwaway folder, captures every view in text and
JSON, normalizes the parts that change from run to run (ids, times, ages, the folder), and writes the golden file.
Re-making it from changed code would bless the change, so do not.
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import test_task_pause as pause_tests  # noqa: E402


class _Capture:
    """The two calls of pytest's capsys that the capture helper uses."""

    def __init__(self) -> None:
        self._out, self._err = io.StringIO(), io.StringIO()
        self._saved = (sys.stdout, sys.stderr)
        sys.stdout, sys.stderr = self._out, self._err

    def readouterr(self):
        out, err = self._out.getvalue(), self._err.getvalue()
        self._out.seek(0)
        self._out.truncate()
        self._err.seek(0)
        self._err.truncate()
        return type("Captured", (), {"out": out, "err": err})()

    def close(self) -> None:
        sys.stdout, sys.stderr = self._saved


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="pause-golden-") as folder:
        capture = _Capture()
        try:
            captured = pause_tests._capture_unpaused(capture, Path(folder))
        finally:
            capture.close()
    pause_tests.GOLDEN.write_text(
        json.dumps(captured, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"wrote {pause_tests.GOLDEN}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
