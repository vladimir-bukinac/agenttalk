# Plan #1304, first rule: a refused command that the agent corrected in the same turn no longer fails the turn

Plan only; the architect does not build it. Read from the 0.112.0 candidate (011b6ea9), read only. To be built by a Codex developer.

## Which rule

The issue proposes two rules; the first is "a refused reply that was then corrected no longer makes the turn fail". The maintainers' comment of 24 December widens it to `send` and `escalate` and sets four conditions:

1. agenttalk knows for certain that the refusal sent nothing;
2. a later command of the same kind in the same turn worked;
3. both carry the same text;
4. nothing else went wrong in the turn.

The second rule (a bare number may not answer another message) waits.

Earlier work: the message log, read through `agenttalk tail --from-start` and not by opening the team folder (rule 1), holds nothing on #1304. The only hits are this task and a release check saying that no release commit names issues 1238 to 1304.

## Where the wrapper decides a turn failed and retries it

- `wrapper/run.py:1512-1530` `_note_bus_failure` keeps this turn's failed bus commands. Today a failure is settled only by the same line, letter by letter, run again with exit 0 (#1282). A corrected line differs (another name, `--to-id` instead of `--to-request`), so its refusal stays on the list. It is called for message turns (run.py:3418) and cadence turns (run.py:4056).
- `run.py:3498` then sets `ok = ended_normally and bus_failure is None`, and the cadence turn does the same at 4083-4088. `run.py:2543-2545` classes the leftover refusal as `ambiguous_or_unknown`.
- `wrapper/loop.py:2740-2756` takes the turn as failed, records the attempt and gives the same message again. At the try limit (`noninfra_sub_ceiling`, three for us, loop.py:3061-3066) it gives up and the lead is told.
- The certain refusals are already listed: the #1257 refusals (`run.py:1327-1340`: unknown recipient, wrong `--from`, unknown request, empty body, bad `--meta`, several questions or askers under one number), the #1299 refusals before any write (`run.py:206-212`) and an argparse usage error. Each counts only for a single proven command (`_is_one_agenttalk_call`) with exit 2, which arrives as 1 through PowerShell.

## The smallest change

All of it is inside `_note_bus_failure`.

1. Each failed entry also keeps a "same text" key: the verb plus the exact text after `-m`/`--message` or `--file`. There is no key when the text comes from a variable (`$x`, `$(...)`, or `$` inside double quotes), because the same word can hold another message.
2. When a sending command (`reply`, `send`, `escalate`) succeeds as one proven command with exit 0, it also removes earlier entries that pass three checks: the entry is a certain refusal (a #1257 `refusal`, or a #1299 `agenttalk_validation` or `argparse` subtype); it has the same verb; it has the same, non-empty key.
3. Everything else stays failed:
   - an unknown failure, which may have written;
   - a failed `check`;
   - a setup hold;
   - a different text, or a different verb;
   - a refusal that comes after the success;
   - two commands on one line;
   - Claude's commands, which the wrapper cannot prove (#1267).

   `ended_normally` is unchanged, so a crash, a watchdog kill or a provider error still fails the turn.
4. The two `kinds` lines (run.py:3421 and 4059) read the longer entry. A change note goes in `changelog.d/1304-corrected-refusal-settles.fixed.md`.

Checked agents stay as they are: the message log still decides first (loop.py:2236-2250). Relay commands are out of scope; the operator contact has its own rule (#1202). A refusal that #384 adds to these lists is covered without more work.

## What a person sees

**Before:** a Codex agent mistypes a colleague's name. The command is refused, the agent corrects it, and the message goes out. The turn counts as failed, so the same note comes back up to three times. Each repeat can send the message again (the stand-in model sent it three times), and the lead is told that the turn failed. With two questions under one number, the second turn can answer the wrong question.

**After:** the same turn counts as finished. The message goes out once, there is no repeat and no false alarm. A refusal the agent did not correct, or corrected with a different text, still fails the turn and is retried, as today.

## Tests

The tests go in a new file `tests/test_1304_corrected_refusal_settles.py`, built on the `_turn` helper of test_1282 and the real CLI of test_1257. They are written first; "red" marks the ones that fail on 011b6ea9.

1. A `send` to an unknown name is refused, then the same text goes to the right name with exit 0. The turn is ok. Run for the recorded PowerShell form, the bare form and the parts form. Red.
2. **The three-copies case.** `run_loop` with a stand-in Codex model that repeats itself, through `run.make_drive` and the real CLI, an unchecked seat, a plain message and a try limit of 3.
   - Base: three turns, three stored copies and one give-up notice.
   - After: one turn, one copy and no notice.
   - Red.
3. The issue's reply case: two questions under one number. A bare-number reply is refused, then the agent corrects to `--to-id` Q2 with the same `--file`. One turn, Q2 answered once, Q1 untouched. Red.
4. One cadence turn with the same rule. Red.
5. Each of these still fails, one case per row:
   - a different text;
   - a different verb (reply refused, then a send);
   - a body given by a variable;
   - an unknown failure ("could not acquire the generation guard") then another line;
   - a failed check;
   - two commands on one line;
   - a refusal after the success;
   - a refusal that was not corrected;
   - a refusal plus a non-zero exit at the end;
   - a checked seat whose correction was not the owed answer.

   Each is green on base and stays green.
6. The command text is never saved or shown, as in test_1282.

**Mutation check:** remove step 2 of the change, and tests 1-4 turn red.

**Existing tests:** none should change. `test_1282_repeat_settles.py` uses an unknown failure or two-command lines. `test_1257_refused_send_checked_seat.py` corrects in a second turn. `test_1299_refusal_words.py` and `test_1288_windows_refusal.py` test classification only. The builder runs all four.

## Risks

- **A different message hiding a lost one:** this is guarded by the same-text key. One gap remains: a reused `--file` path whose content changed between the two commands. The refused command sent nothing, so nothing is half-sent; at worst the first text is never sent, which matches what the agent did.
- **Hiding a real failure:** only certain refusals settle, and only through a proven single command with exit 0. Unknown failures and failed checks never settle, and the turn's own end must still be clean.
- **A turn that also left a reply draft:** it now counts as clean, so the wrapper also publishes the draft (loop.py:2756). I did not check whether today's landed check stops a second copy here. The builder adds one test: a draft plus a corrected command gives one answer.
- **A widened refusal list** (#384, later issues) widens this rule too. Each new refusal must still be one made before any write.

## Size

- Program: about 25-35 lines added and 4-8 changed, all in run.py.
- **Cap: 45 added / 12 removed in program code** (the maintainers' own top estimate). Stop and re-plan if the log has to be read.
- Tests: 160-230 lines.
