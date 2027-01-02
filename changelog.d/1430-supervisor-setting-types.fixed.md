- **A setting in the supervisor's file that is written the wrong way no longer starts an agent with more than was written (#1430).**
  Before this, a misspelled or wrongly written setting in `supervisor.json` could quietly give an agent a wider
  permission mode, restart an agent that was meant to stay off (`"auto_restart": "false"` counted as on), stop and
  restart a stuck agent the operator had left without an activity hook (`"activity_hook": "false"` counted as on),
  drop its restart limit, or start helper reviewers without their limits or their revision pin. Now such a setting
  starts nothing for that agent (or for helper reviewers), and the supervisor, `agenttalk supervise --bootstrap-check`
  and `agenttalk doctor` name the agent, the setting and the value. An agent that is already running goes on; only
  new starts wait. **After you update, an agent with a true/false setting written as text (for example
  `"wrapped": "true"`) does not start until the file is corrected:** write `true` or `false` without quotation marks.
  One change in meaning: an empty allow-list for helper reviewers (`"allowed_skills": []` and the like) now means
  "nobody"; until now it meant "no limit". A list that is left out keeps its meaning. A name the supervisor does not
  know only gives a warning (names that begin with `_` are comments), except a name that looks like a misspelled
  `claude_permission_mode`, which starts nothing. If an agent no longer starts after you update: read the setting the
  message names, and compare your file with a fresh one from `agenttalk supervise --init`.
