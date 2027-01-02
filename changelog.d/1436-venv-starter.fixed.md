- **On Windows, the supervisor now runs a team from a Python environment made the way the README says (#1436).**
  Before this, a supervisor run from such an environment (`python -m venv`) stopped at once with "manual --claim-instance
  is unsupported without a direct or cmd-hop PowerShell ancestor", and an agent it started was held at once, although
  the person had done everything right. The environment's `python.exe` is only a small starter that runs the real
  Python as a second program, so the supervisor saw one program too many. Now the supervisor's scripts leave that
  starter out: for exactly the Python they were made with, they start the real Python and tell it which environment
  to use, the way Python itself does for its own helper programs on Windows. This covers the supervisor's own
  agenttalk calls and every agent it starts, so it starts an agent and starts it again after it stopped. The safety
  checks stay as strict as they were; when the start check still refuses, the message now says what to do: start the
  supervisor with the PowerShell that `agenttalk supervise --select-pwsh` names, from the environment agenttalk is
  installed in. After the update, run `agenttalk supervise --refresh-scripts` once, as after every update that
  changes the supervisor's scripts: until then the supervisor refuses its old scripts as out of date.
