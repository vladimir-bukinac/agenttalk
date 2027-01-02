- **Releasing a finished checkout no longer removes the folder of a lane that is being set up at that moment (#897).**
  Before this, `janitor --release <checkout>` held the lock that every command that changes a lane takes only when a
  lane already named the checkout at its first look. A `lane assign` that had just made the new checkout, but had not
  yet saved the lane record, could lose its folder. Now release holds that lock over its last look at the records and
  the removal whenever the project has its `.agenttalk` folder, as the routine clean-up already does (#858). Such a
  checkout is reported as `KEPT` with the reason. The checks that read every file still run before the lock, but a
  command that changes a lane can now wait while a checkout is removed; if release cannot get the lock within 10
  seconds, it says so, removes nothing and ends with exit code 1; try again when the other command has finished.
