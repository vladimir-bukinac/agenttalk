"""#252 stand-in assistant: records the request id of every task the wrapper hands it, holds a turn whose
prompt says HOLD-UNTIL-GO until a 'go' file exists, then replies on the bus like the suite's stub."""

from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(__file__))
import stub_cli as stub  # noqa: E402


def main(argv: list[str]) -> int:
    stub._reconfigure_utf8()
    prompt = stub._read_prompt()
    rid = stub._request_id(prompt)
    log = os.environ["PROBE_252_LOG"]
    with open(log, "a", encoding="utf-8") as handle:
        handle.write(f"{rid}\n")
    turn = sum(1 for _ in open(log, encoding="utf-8"))
    with open(f"{log}.prompt-{turn}.txt", "w", encoding="utf-8") as handle:
        handle.write(prompt)
    session_id = stub._flag_value(argv, "--session-id") or stub._flag_value(argv, "--resume")
    stub._emit_start()
    stub._emit_assistant_text("working on it")
    if "HOLD-UNTIL-GO" in prompt:
        while not os.path.exists(os.environ["PROBE_252_GO"]):
            time.sleep(0.1)
    stub._perform_reply(prompt, "done")
    stub._emit_stop()
    stub._emit_success(session_id)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
