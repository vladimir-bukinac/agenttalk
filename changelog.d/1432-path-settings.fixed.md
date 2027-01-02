- **Three settings that say where agenttalk may work are now refused when they are empty or not a full path, instead of sending agenttalk to the wrong folder (#1432).**
  Before this, an empty `AGENTTALK_STORE_FENCE` meant no fence at all, and a relative one such as `.` moved with
  the folder each command started in. A relative `AGENTTALK_RECOVERY_DIR` put a full copy of all messages in the
  folder where `agenttalk backup` started, which can be the project, where `git add -A` picks it up. An empty
  `AGENTTALK_ROOT` quietly used the project of the current folder. Now every command refuses an empty or relative
  fence and an empty `AGENTTALK_ROOT`, and `agenttalk backup` refuses a relative backup folder; each ends with exit
  code 2, changes nothing, and names the setting. On Windows, a path such as `C:foo` (no backslash after the drive)
  or `\foo` (no drive) is not a full path either. What to write instead: the full path of the folder, for example
  `C:\work\project` or `/home/me/project`, or remove the setting; a backup folder may also start with `~`. An
  explicit `--root` still works when the inherited `AGENTTALK_ROOT` is empty, because it names the project itself;
  an empty `--root` value is refused the same way. As everywhere in agenttalk, when `--root` is given more than
  once the last one counts, and a shortened form such as `--ro` means `--root`.
  `agenttalk doctor` now shows the fence in force, and `roster add` says which store it changes when that store
  came only from the inherited `AGENTTALK_ROOT`, as `roster set-role` already did (a seat adding its own name stays
  quiet).
