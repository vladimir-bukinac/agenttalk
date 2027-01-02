- **On Windows, the supervisor now runs a team from a Python environment made the way the README says (#1436).**
  Before this, a supervisor run from such an environment (`python -m venv`) stopped at once with "manual --claim-instance
  is unsupported without a direct or cmd-hop PowerShell ancestor", and an agent it started was held at once, although
  the person had done everything right. The environment's `python.exe` is only a small starter that runs the real
  Python as a second program, so the supervisor saw one program too many. Now two places leave that starter out: the
  project's command file `.agenttalk\bin\agenttalk.cmd`, which the supervisor uses for its agenttalk calls, and the
  start of each agent in `.agenttalk\supervisor.ps1`. For exactly the environment's own `python.exe` (or
  `pythonw.exe`) they start the real Python named in the environment's `pyvenv.cfg` and tell it which environment to
  use, the way Python itself does for its own helper programs on Windows; the setting is cleared right after that one
  start. So the supervisor starts an agent and starts it again after it stopped. In every other case, for example an
  unreadable `pyvenv.cfg` or a real Python that is missing, they start the environment's `python.exe` as before. The
  safety checks stay as strict as they were; when the start check still refuses, the message now says what to do:
  start the supervisor with the PowerShell that `agenttalk supervise --select-pwsh` names, from the environment
  agenttalk is installed in, and make that environment from a python.org Python, not a Microsoft Store Python. If the
  real Python moved after the scripts were made, the supervisor starts nothing: it refuses its scripts as out of date
  until `agenttalk supervise --refresh-scripts`, or, if the environment itself can no longer find its Python, the
  environment's `python.exe` says which Python it cannot find. An update of Python in the same folder is not reported:
  the scripts name only the path of Python, and start the program that stands there. After this update, run
  `agenttalk supervise --refresh-scripts` once, as after every update that changes the supervisor's scripts.
