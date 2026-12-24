# Lane deliveries: a file set aside can always be found, a short read error never undoes a finished delivery, and damaged lane records are refused (#1111, #1151, #1158, #1159 part, #1206)

## What this changes

A **lane** is a separate working copy where one agent builds a change. **Delivering** a lane hands its finished work back. The **delivery file** is the record of that finished work (the "final"). When a delivery goes wrong, agenttalk can set a delivery file aside in a **quarantine folder**, and `lane recover` repairs a delivery that was interrupted.

This package makes these steps safer in four ways:

1. **A delivery file that was set aside can always be found again** (#1111, #1151). This holds both when `lane recover` sets it aside and when `lane deliver` undoes a delivery.
2. **A finished delivery is not undone because its file could not be read for a moment** (#1158).
3. **Cleanup and recovery stop when the list of lanes cannot be read.** They no longer take that to mean "there are no lanes" (#1159, part).
4. **The supervisor refuses a lane record that is filed under another lane's name** (#1206). The supervisor is the program that starts and watches the agents.

## Why

- **#1111.** When `lane recover` set a rejected delivery file aside, it noted the new place only after the move. If saving that note failed, for example because the disk was full, the file was safe but nothing said where it was. A second try could not find out either.
- **#1151.** When `lane deliver` undid a delivery whose delivery file already existed, it moved the file to the quarantine folder without a word.
- **#1158.** If the delivery file of a good, finished delivery could not be checked for a moment, recovery could treat it as rejected. It then set the file aside, made the lane active again and reported success.
- **#1159.** Cleanup and recovery treated a list of lanes that exists but cannot be read like a missing one. So they could report no lanes, call working copies leftovers and go on deleting.
- **#1206.** A lane record names its lane inside it. When that name differs from the name the record is saved under, the record may be a copy of another lane's record that points at that lane's folder. Since #834 every lane command refuses such a record, but two supervisor steps still used it.

## What you will notice

**A file set aside is always named (#1111, #1151)**
- **The note comes first.** Before this, the place of a set-aside file was noted after the move, or not at all. Now `lane recover` and `lane deliver` note the place before the file moves:
  - if the note cannot be saved, the file stays where it is;
  - if a later step fails or the program stops, the next try still names the file in the lane's record.
- **`lane deliver` names the place.** When it undoes a delivery, it now prints where the delivery file went. `lane status --json` shows it too, as after `lane recover`. This also works after a crash, after a failed save, and when the lane first has to wait for another lane on the same files.
- **A place is named only when the file is really there.**
  - If the file is at neither place, for example because somebody moved it by hand after a failed move, `lane recover` still recovers the lane and says which two places it looked at.
  - If a place cannot be checked, for example because access is denied, the command stops with an error and changes nothing, so you can try again. Before, on Python 3.14, such a place could be taken as empty.
- **One effect to expect (#1151).** The note makes the restored lane count as changed. If another lane's delivery waited during that whole time, its next `lane deliver` is refused once and that lane goes back to active. Nothing is lost: run `lane deliver` for it again. `lane recover` already had the same effect.

**A finished delivery stays finished (#1158)**
- Before this, a short read error could make recovery set aside a good delivery and report success. Now, when the delivery file or its checking data cannot be read, recovery stops, names the problem and changes nothing:
  - a valid delivery still stops recovery, as before;
  - only content that was read in full and found invalid is set aside.
- If the secret used to check deliveries is missing, the message says to restore it from a backup, because a new secret cannot check old deliveries.

**The list of lanes (#1159, part)**
- **Missing or unreadable.** Before this, a list of lanes that could not be read was treated as "no lanes". Now only a list that is really missing means no lanes. Any other read problem stops the command with an error that names the file and the cause.
- **Cleanup.** Cleanup then stops before deleting anything more, and still reports what it already did.
- **Status.** `lane status` now calls a delivery file that exists but cannot be checked "unknown" instead of "invalid".
- **Not in this package.** The second point of #1159, that removing private names can leave one alias behind, is not fixed here. That removal stays "best effort", as documented.

**Damaged lane records (#1206)**
- Before this, the supervisor could add a temporary reviewer and send it its review request before the reviewer's own start caught the wrong record. Now:
  - the supervisor's list of lane folders leaves such a record out and says why, once;
  - a queued temporary reviewer for that lane is refused before it is added, sent its request or started. The request is closed as denied with the reason, like every other refused lane start. The record itself is not changed.

## What reviewers and users need to do

- **Users:** nothing.
  - A file that was set aside without a note before this change stays in the quarantine folder.
  - If a delivery is refused once after an undone delivery (see above), run `lane deliver` again.
- **Reviewers:** please check two points:
  - **#1159 must stay open.** Commit `e6f85d40` ends with the line "Fixes: #1159". GitHub reads that line, with the colon too, as closing the issue on merge, although the private-name point is not done. Please change that line to "Refs #1159" before merging, or reopen the issue afterwards.
  - **#1111 is marked as a part.** Its three commits say only "Refs: #1111", but they cover the issue as written. If the maintainers agree that it is complete, change its line below to "Fixes".

## How we checked it

- Each issue has its own new tests that use the real lane commands on throwaway stores:
  - `lane recover` with a failed note, a failed move, a file moved by hand, and a place that cannot be checked;
  - `lane deliver` undoing a delivery, also after a crash and while waiting for another lane;
  - recovery with short read errors;
  - an unreadable list of lanes, for recovery and for cleanup;
  - the supervisor with a lane record saved under the wrong name.
- One older test expected only the short name of the lane list in the error. It failed on every run after #1159 and was corrected in `c25445d0`, which our reviewer found.
- The commits give no test counts, so none are given here.
- The four branches have not yet been put together into one head and tested together. That run is still to do.

## Which issues this closes

By the commit messages:
- **#1151: closed** (`Fixes #1151`).
- **#1158: closed** (`Fixes: #1158`).
- **#1206: closed** (`Fixes #1206`).
- **#1111: a part, by the commit messages** (`Refs: #1111` only; see above).
- **#1159: a part.** The lane-list error is done; removing private names stays best effort. Its commit says "Fixes: #1159", which must be changed (see above).

## Technical details

- **Branches, all on our fork.** Three of them are stacked: #1111 is the bottom, #1158 sits on top of it, and #1151 and #1159 each sit on top of #1158.
  - `side/1158-recover-unknown-final` at `4f34976d`: #1111's `1a54948a`, `799d81d6` and `46b2865e`, then `4f34976d` (#1158). It starts from main `d67aa5cf`.
  - `side/1151-aborted-final-place` at `b5399d3e`, on top of `4f34976d`.
  - `side/1159-lane-registry-errors` at `c25445d0`: `e6f85d40` (#1159), then `c25445d0` (the test fix), on top of `4f34976d`.
  - `side/1206-lane-record-name` at `a98211c9`, on main `fd41397f`.
- **Code:**
  - `src/agenttalk/cli.py`: `lane recover` and `lane deliver`, the saved place in `recovery_quarantined_final` and `delivery_recovery.quarantined_final`, the strict check through `_lane_entry_present`.
  - `src/agenttalk/lanes.py`: unknown versus invalid, and registry read errors.
  - `src/agenttalk/supervisor.py`: `active_ephemeral_lane_workspaces` and `prepare_launch_request` call `lanes.require_row_identity` before `require_checkout_paths`.
- **No stored format changes.**
- **Tests:** `tests/test_lanes.py`, `tests/test_1158_lane_cli.py`, `tests/test_1158_recovery_io.py`, `tests/test_1151_aborted_final_place.py`, `tests/test_1159_registry_errors.py`, `tests/test_lane_checkout_paths.py`, `tests/test_lane_identity_supervisor.py`.
- **Change notes:** `changelog.d/1111-quarantine-record.fixed.md`, `1151-aborted-final-place.fixed.md`, `1158-recovery-unknown.fixed.md`, `1159-lane-registry-errors.fixed.md`, `1206-supervisor-lane-identity.fixed.md`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Fixes #1151
Fixes #1158
Fixes #1206
Refs #1111
Refs #1159
