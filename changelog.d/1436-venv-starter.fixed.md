- **On Windows, the supervisor now starts from a Python environment made the way the README says (#1436).** Before this,
  a supervisor run from such an environment (`python -m venv`) stopped at once with "manual --claim-instance is unsupported
  without a direct or cmd-hop PowerShell ancestor", although the person had done everything right. The environment's
  `python.exe` is only a small starter that runs the real Python as a second program, and the supervisor's check on who
  started it allowed only PowerShell, or PowerShell with `cmd.exe` in between. Now the check also accepts that one starter,
  but only the starter of the environment agenttalk itself runs in: the same file on disk, not just the same name. Any
  other program in between is still refused, and the refusal now says what to do: start the supervisor with the
  PowerShell that `agenttalk supervise --select-pwsh` names, from the environment agenttalk is installed in.
  One limit remains: an agent that the supervisor itself launches through that same starter (its `windows_file` in
  `supervisor.json`) is still held after it starts, because the supervisor records the starter while the agent
  reports the real Python. Until that is fixed, start such agents with `agenttalk wrap` yourself.
