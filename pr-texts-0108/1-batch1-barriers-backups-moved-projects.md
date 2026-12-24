# Damaged barriers stop checks and lanes, backups copy everything but messages, and a moved signed project is explained (#1156, #1186, #1243, #1249)

## What this changes

This package brings four repairs.

1. **A damaged barrier now stops the safety checks.** A barrier is a mark the lead sets to say "requests sent before this point must be asked again". Before a step that cannot be undone, an agent runs `agenttalk check --epoch`. That check, and the lane commands that deliver finished work, now stop when they meet a barrier they cannot validate. Before, they ignored it (#1156, #1186).
2. **A backup copies every file except the messages (#1243).** Before, a backup shared most files with the live project. Editing such a file later, by hand or by a tool, then changed the backup too.
3. **agenttalk explains a signed project that seems moved or copied (#1249).** It no longer suggests a step that would have put the whole message history away.
4. The texts in the manuals and in the skills that agents read say the same as the code.

## Why

- **Barriers (#1156, #1186).** A barrier that cannot be validated could be ignored, so a request from before the barrier could still pass the check. A lane could still deliver work from before it. `doctor` and `prune --invalid` already counted such a file as invalid. The check was the only reader that did not stop.
- **Backups (#1243).** A backup is only useful if it stays as it was made. Before, a file shared with the live project could change inside a finished backup, and the backup's own list of check codes then no longer matched.
- **Moved signed projects (#1249).** With signing on, every message carries a signature tied to the project's folder. In another folder the old messages could seem to be gone, without a word about why. The advice shown then (`prune --invalid`) would have set the whole history aside.

## What you will notice

**Barriers**
- Before this, `check --epoch` skipped a barrier that could not be validated. Now it names that barrier and asks you to repair it, or to create a replacement before you remove it.
- If signing is switched on later, an older unsigned barrier stops epoch checks until a new barrier is set and the invalid one is pruned. Requests made before the new barrier must then be asked again.
- A file that is invalid but is not a barrier still does not stop a check, as the 0.108.0 note for #1155 said; `agenttalk doctor` finds it.
- A config file that is not readable text is named in the message.
- Before this, `lane check` and `lane deliver` ignored a barrier file that could not be validated. Now they stop with `epoch_unreadable`, name the file and say what to do, by the same rule as `check --epoch`. A message file that cannot be read at all also stops them, because it may be a barrier.
- `lane status` marks the active lanes; its exit code and JSON output do not change.

**Backups**
- Before this, most files in a backup were shared with the live project (a hard link: one file under two names). A file edited in place later, such as `config.json` or `supervisor.json` edited by hand or by a tool, or a log that agenttalk adds lines to, then changed inside the backup too. Now only the messages are shared, because agenttalk writes each message once and never changes it. Every other file is copied, also a file the backup does not know.
- When the messages folder is itself a link to another place (a symbolic link, or a junction on Windows), nothing is shared: its messages are copied too. A messages folder spelled in another case (for example `MESSAGES`) is shared only when the disk shows it is the real one.
- The `mode:` line counts the files other than messages that are always copied, for example `hardlink (150 files other than messages are always copied)`. In `--json`, `hardlink_used` is now practically always false, because it means every file was linked.
- Copying takes a little longer. On a store with 20,000 messages and 3,000 other files (220 MB), the backup kept new messages waiting about 2 seconds longer: it held the message lock for 29.96 s instead of 27.94 s (median of 5 runs).
- The backup guide now says plainly:
  - Settings, read positions and health files can be copied half-written while other programs write them, and the backup's check codes can still match.
  - Stopping the other writers first, as the upgrade steps do, prevents a new half-written copy, but cannot repair a file that was already damaged.
  - The check codes prove that the backup holds exactly the bytes that were copied, not that those files are healthy.

**Moved signed projects**
- Before this, `doctor` called signing that had gone off "ok". `status` and `doctor` suggested setting the refused messages aside with `prune --invalid`. Now both say that the project was probably moved or copied. You can see the messages again by using the project from its original folder, with its key, for example by restoring its backup there. They no longer suggest setting those messages aside.
- `doctor` also warns when signing is off here but stored messages carry signatures from another folder. `hmac-init` says that turning signing on would hide those earlier messages.
- The only sign of a move is what the message files say about themselves, and anyone who can write them can fake that. So this is a warning and never stops anything.
- `threads`, `sync`, how messages are read and checked, and which key is used stay as they were. A project that was never moved prints exactly what it printed before.

## What reviewers and users need to do

- **Users:** nothing. Until a signed project can be moved safely (#1291), restore a backup into its original folder.
- **Reviewers:** nothing beyond the usual review.

## Which issues this closes

- **#1156: closed by this package.**
- **#1186: closed by this package.**
- **#1243: closed by this package.**
- **#1249: closed by this package.** The warning and the safer advice are in. Moving a signed project safely is a separate issue, #1291.

## How we checked it

- The maintainers ran the seven changed test files on Linux: 313 passed, 3 skipped.
- The backup test file loads on Linux too. Where the disk on the test machine cannot make the needed link, the test uses a stand-in answer that also models where the messages folder leads.
- The backup timing above was measured on a store of the size named there, as the median of 5 runs.

## Technical details

- Head: `98773773`, on main `bcb17a19`.
- Commits:
  - #1156: `573de011` (Fixes #1156), `318457e7`, `69c5f6c4`, `7d11d73f`, `6cf64633`.
  - #1186: `fe53817b`, `f4697fe8`; the scan that `check --epoch` uses moves unchanged into the store.
  - #1243: `6a7f484d`, `17909cad`, `d4b1f835` (each Fixes #1243), `1e1fa2aa`, `678dd8a2`, `2833d6ed`, `dc197026`, `98773773` (Refs #1243).
  - #1249: `9befdfec`, `a74c6477`, `764e4029`, `bfd44ec7` (Refs #1249). `bfd44ec7` says "Fixes-regression-of: 764e4029": a junction for the messages folder is backed up.
- The one rule for what a backup copies: `store.is_copy_only_backup_path`; see `docs/BACKUP.md`.
- Product code: `cli.py`, `doctor.py`, `lanes.py`, `recovery.py`, `signing.py`, `store.py`, `wrapper/prompt.py`. Docs: `docs/BACKUP.md`, `docs/OPERATIONS.md`, `docs/USER-MANUAL.md` and others, plus the shipped Claude and Codex lead, listen and handoff skills.
- New tests: `tests/test_1156_invalid_barrier.py`, `tests/test_1186_lane_invalid_barrier.py`, `tests/test_1243_backup_copies_by_default.py`, `tests/test_1249_moved_project.py`; changes in `tests/test_1155_wording.py`, `tests/test_recovery.py`, `tests/test_recovery_transient.py`.
- Change notes: `changelog.d/1156-invalid-epoch-barrier.fixed.md`, `1186-lane-invalid-barrier.fixed.md`, `1243-backup-copies-by-default.fixed.md`, `1249-moved-signed-project.fixed.md`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

Fixes #1156
Fixes #1243
Fixes #1186
Fixes #1249
