- **An empty or relative `AGENTTALK_STORE_FENCE`, an empty `AGENTTALK_ROOT` and a relative `AGENTTALK_RECOVERY_DIR` are now refused, instead of sending agenttalk to the wrong folder (#1432).** A relative `AGENTTALK_ROOT` still works as before, and an empty `AGENTTALK_RECOVERY_DIR` still means the default backup folder.
  Before this, an empty `AGENTTALK_STORE_FENCE` meant no fence at all, and a relative one such as `.` moved with
  the folder each command started in. A relative `AGENTTALK_RECOVERY_DIR` put a full copy of all messages in the
  folder where `agenttalk backup` started, which can be the project, where `git add -A` picks it up. An empty
  `AGENTTALK_ROOT` quietly used the project of the current folder. Now every command refuses an empty or relative
  fence; a command that would use an empty `AGENTTALK_ROOT` refuses it; and `agenttalk backup` refuses a relative
  backup folder. Each ends with exit code 2, changes nothing, and names the setting. On Windows, a path such as
  `C:foo` (no backslash after the drive) or `\foo` (no drive) is not a full path either. What to write instead: the
  full path of the folder, for example `C:\work\project` or `/home/me/project`, or remove the setting
  (PowerShell: `Remove-Item Env:AGENTTALK_ROOT`; Bash: `unset AGENTTALK_ROOT`); a backup folder may also start
  with `~`. A command that names its folder itself still works when the inherited `AGENTTALK_ROOT` is empty:
  `--root`, `init --path`, `init --here`, `start --path`, `start --here` and `dashboard --store`.
  Two places end differently. The Claude Code hooks `checkpoint save --hook` and `heartbeat --hook` end with exit
  code 0, as before, and say why in one line, because exit code 2 there can stop Claude Code from shortening a
  conversation. A hook writes nothing into a message store or a checkpoint. If you set up a report for refused
  folders, that report is still written. `checkpoint resume --hook`, which runs when a session starts, refuses an
  empty or relative fence like any other command, so you see that the setting is wrong. The gateway's start
  without a window writes the refusal of an empty `AGENTTALK_ROOT` into its log, the only place a person can
  read it; a wrong fence stops that start before the log is made.
  `agenttalk doctor` now shows the fence in force, and `roster add` says which store it changes when that store
  came only from the inherited `AGENTTALK_ROOT`, as `roster set-role` already did (a seat adding its own name stays
  quiet).
