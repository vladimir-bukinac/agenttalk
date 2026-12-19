- **Lane cleanup keeps branches (#841).** `lane gc --delete` and
  `lane abandon --delete-branch` no longer delete lane branches. Where the
  previous checks pass, they suggest a manual `git branch -d` command. Check
  who uses the name before running it. Git checks the upstream if set, or the
  current checkout otherwise, not `--target`, and may refuse. Success proves
  neither a merge into the target nor that nobody else uses the name. Older
  clients still delete branches; stop them before upgrading. A checkout without
  a lane record is now always kept.
