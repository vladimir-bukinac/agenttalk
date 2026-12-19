- **Lane cleanup and checkout-folder creation check for links put in their way (#790, #893).** Cleanup refuses a
  checkout folder that is itself a symbolic link or junction, and checks its identity again before asking Git to
  remove it. Creating the worktrees root checks missing folders during preparation and retries once if a real folder
  appears. These two checks treat cloud-storage placeholders as ordinary folders; a short window remains between the
  final check and use.
