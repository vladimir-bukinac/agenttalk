- **An agent that gets the same message a second time is now told that it has already answered (#1328).** This
  happens when a turn is cut off after the answer went out, for example by a used-up allowance or a restart. Before:
  the agent saw the message as new, and could do the work again and answer twice. Now: when agenttalk finds the
  earlier answer, the turn starts with a short note that gives the time and the id of that answer and says not to
  send it again. For a task that was only accepted, the note says that the result is still owed. A question the
  agent asked back, or a task, review request or proposal it sent about the message, is not an answer. agenttalk looks
  from the second try on, and on the first turn of every message that was already waiting when the agent's program
  started. This is for agents whose answers are not checked; checked agents have their own record of answers.
  Limits: an answer that clean-up has moved to the archive is not found, and when a sender's clock runs ahead, the
  look at the start can be missed for messages sent in that time. Then the agent simply gets no note, as before.
  Nothing to do.
