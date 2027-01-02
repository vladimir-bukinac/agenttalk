"""#1240 gap 3: resetting a stopped agent whose stop record is damaged (and has no safety copy) must explain itself.

The Codex developer's trial on the real CLI and the same record file `commit-gate reset` reads; changed only to use
pytest's tmp_path and to accept any plain wording for "damaged" (a repair that says "cannot be read" is fine too).
Typed at a real prompt, the same command prints a Python traceback and exits 1.
"""

import subprocess
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from unittest.mock import patch

from agenttalk import cli
from agenttalk.store import Store
from agenttalk.wrapper.obligations import DetectionCommitGate


def test_reset_explains_a_damaged_stop_record_without_a_traceback(tmp_path, monkeypatch):
    monkeypatch.delenv("AGENTTALK_ROOT", raising=False)
    root = tmp_path / "team"
    with patch.object(subprocess, "Popen", side_effect=AssertionError("process start forbidden")):
        store = Store(root)
        store.init(["lead", "worker"])
        store.set_role("lead", "lead")
        store.set_operator_facing("lead")
        gate = DetectionCommitGate.from_environment(store, "worker", fence="operator-cli")
        gate.path.parent.mkdir(parents=True, exist_ok=True)
        gate.path.write_text("{damaged", encoding="utf-8")
        assert not gate.checkpoint_path.exists(), "The safety copy should be missing in this case."
        out = StringIO()
        try:
            with redirect_stdout(out), redirect_stderr(out):
                code = cli.main(
                    [
                        "--root",
                        str(root),
                        "commit-gate",
                        "--for",
                        "worker",
                        "reset",
                        "--from",
                        "lead",
                        "--reason",
                        "restore service",
                    ]
                )
        except Exception as exc:
            raise AssertionError(
                f"Resetting a stopped agent ended in a technical error instead of an explanation: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
    text = out.getvalue().lower()
    assert code != 0 and any(word in text for word in ("damaged", "unreadable", "cannot be read")), (
        f"The damaged stop record needs a clear message that says what to do; exit={code}, output={out.getvalue()!r}"
    )
