- **On Windows, a small program of an agent that ends at an unlucky moment no longer marks the agent's programs as invalid, when Windows confirms it is gone and nothing it started still runs (#1441).**
  To know which programs belong to an agent, the supervisor reads the computer's list of programs twice, about 150
  milliseconds apart. Before this, a program that ended between the two readings stayed in the list without its exact
  start time, the supervisor marked the agent's whole set of programs as invalid, and from then on it refused to start
  the agent again, even after a restart of the computer. Agents run many short programs, so this came sooner or later.
  Now a program without an exact start time gets a second look. It is left out of the list, as the next round would
  see it, only when both are true: Windows answers exactly "no process with this id", and no program still in the list
  was started by it. So an ended program whose own programs ended too (for example its console window host) is left
  out with them. An ended program with a program below it that still runs, at any depth, stays in the list without a
  time: the agent is held as before, rather than restarted while part of it may still run. Any other answer to the
  second look (the program is still there, access is denied, or an unexpected error) keeps the row without a time,
  and the agent is held as before; that includes a number that Windows gave to a new program between the two
  readings. If the second look itself breaks off, the whole reading counts as unavailable, exactly as any failed
  reading already does. Agents that were already marked stay marked after the update. To start such an agent again:
  1. Stop the supervisor and make sure none of the agent's old programs still runs. If the supervisor was stopped by
     force (a closed window, a restart of the computer), first let it run one round with `supervisor.ps1 -Once`; this
     clears what it left behind, and the agent stays held, so nothing starts.
  2. Create the file `.agenttalk\supervisor.kill`.
  3. Run `agenttalk supervise --reset-process-tree-ownership` with the hold's code that `agenttalk attention --json`
     shows and the agent's recorded launch code.
  4. Remove `.agenttalk\supervisor.kill` and run `agenttalk supervise --refresh-scripts`.
  5. Run `agenttalk request-restart --for <agent>` and start the supervisor; it starts the agent again.
