- **On Windows, a small program of an agent that ends at an unlucky moment no longer stops the supervisor from restarting that agent (#1441).**
  To know which programs belong to an agent, the supervisor reads the computer's list of programs twice, about 150
  milliseconds apart. Before this, a program that ended between the two readings stayed in the list without its exact
  start time, the supervisor marked the agent's whole set of programs as invalid, and from then on it refused to start
  the agent again, even after a restart of the computer. Agents run many short programs, so this came sooner or later.
  Now a program without an exact start time gets a second look: if it is gone, it is left out of the list, as the next
  round would see it anyway. If it is still there, its row stays without a time, as before, and the mark follows. That
  includes a number that Windows gave to a new program between the two readings: the new program has another start
  time, so it is kept without a time and the agent is held, as before. Agents that were already marked stay marked after
  the update; `agenttalk attention` shows how to start them again.
