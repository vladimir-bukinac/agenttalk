# #1071: the 42 rows, landed / wanted / drop

**Counts:** 2 landed, 34 still wanted, 6 drop.

**In short:**
- Only #1004 and #996 have landed, both on main `68add482` (in 0.108.0).
- None of the 42 builds is in any package that is in line. That covers #1145, batch 2+4 (`3727d3f3`), the next package (`ced2e3b8`), the three side parts, the branches for #1241, #1234 and #1260, and the maintainers' second package `90a2841f`. Their own commits name no row issue, and they add no change note for one.
- Four drops are the ones the maintainers already agreed to: #968, #721, #838 and #994, all closed on GitHub.
- The other two drops are #370 and #816 as pull requests of their own. Their reviewed heads are inside #750's head, and the maintainers said such separate builds close once that is checked. The fixes still ship, inside #750.

"Place" is the maintainers' order in #1071: 1 is #779, #959 with #969, #408 and #352; 2 is #732 with #748; 3 is #252; 5 is #841, #848, #894 and #849; 6 is the lane build; 7 is the tests-only builds. "Not on main or a package" means its head is not in any of them and there is no change note for it.

| # | Row | Call | One reason |
|---|---|---|---|
| 1 | #732 backup: mismatched copy / takeover race | wanted | Main has only the first part (332be080, in 0.105.0); the second round 9cf00026 is not on main or a package. Place 2. |
| 2 | #750 console: page exception during the first draw | wanted | Not on main or a package; tests only; carries #370 and #816. |
| 3 | #370 'Refresh live data' during a request | drop (as its own PR) | Its head 0fc416e6 is inside #750's head c13dca69; ships with #750. |
| 4 | #816 follow-ups from the #813 read | drop (as its own PR) | Its head e1fad257 is inside c13dca69; ships with #750. |
| 5 | #987 browser check leaves processes | wanted | Built on #750 (fc6c2fbe contains c13dca69); not on main. |
| 6 | #779 piped --file body loses non-ASCII | wanted | Main's CHANGELOG.md:1238 still says "The piped form itself is a separate fix in the code (#779)". Place 1. |
| 7 | #695 lead routine after a restart | wanted | Issue open; not on main or a package. |
| 8 | #781 release-profile scan can use the network | wanted | Issue open; not on main or a package. |
| 9 | #959 three state readers crash on deep nesting | wanted | On main, store.py:7496, 8398 and 8731 (`_read_usage_limit_park`, `read_compact_stamp`, `read_launch_request`) still do not catch RecursionError. Place 1. |
| 10 | #969 four more store loaders | wanted | Stacked on #959 (b55d7d8d contains e3f6939d); not on main. Place 1. |
| 11 | #877 per-seat file guard spellings | wanted | Tests only; issue open; not on main or a package. |
| 12 | #790 + #893 lane junction races | wanted | Head 045a6cc4 is inside the newer lane build c0d9e516, which needs a rebuild after #841. Place 6. |
| 13 | #849 + #850 junction leftover; store at a drive root | wanted | Newer heads: #850 in c0d9e516 (51ef35c5), #849 rebuilt on #841 (bf475149). Places 5 and 6. |
| 14 | #842 + #856 lane removal of git-ignored files | wanted | Main's CHANGELOG.md:727 still says "lane removal does not have that protection yet, see #842"; newer round 4101dfab is in c0d9e516. Place 6. |
| 15 | #841 lane: prove a detached checkout belongs | wanted | Base of #848 and #894; not on main. Place 5. |
| 16 | #848 failed assign can delete a same-name branch | wanted | Built on #841 (4cdd9603 contains 5fc14b80); not on main. Place 5. |
| 17 | #894 gc removes a checkout with pending delivery | wanted | Built on #841 (0d0b6984 contains 5fc14b80); not on main. Place 5. |
| 18 | #458 turn-events start-deadline flake | wanted | Tests only; newer head 4185f9f6, not on main. Place 7. |
| 19 | #713 + #821 spawn-seam flake; exit-grace test | wanted | #821 is in place 7; #713 comes later (conflicts with the #749 build in test_supervisor_spawn_seam.py). |
| 20 | #749 + #789 + #859 leftover processes; port test | wanted | Tests only; not on main. Place 7. |
| 21 | #638 experiment recorder journal | wanted | Tests only; issue open; not on main or a package. |
| 22 | #888 acceptance --successor reads entries unchecked | wanted | Issue open; not on main or a package. |
| 23 | #898 acceptance refused freeze | wanted | Issue open; not on main or a package. |
| 24 | #1005 doctor warnings in a new team | wanted | Main still says "no Claude activity heartbeat hook is installed" (doctor.py:2025) and "has never listened" (doctor.py:2097). Own PR, last. |
| 25 | #968 capacity warning blames the content | drop | On the drop list the maintainers accepted; issue closed. |
| 26 | #1004 .out.log stays empty | **landed: main** | 15602baf and the fix round 388d0f3c are on main 68add482; 0.108.0 entry at CHANGELOG.md:86; issue closed. |
| 27 | #252 rescinded queued task still runs | wanted | Newer head 1c95471a is not on main or a package. Place 3. |
| 28 | #352 relative AGENTTALK_TURN_EVENTS_DIR ignored | wanted | Main's turn_events.py:347 (`if candidate.is_absolute():`) still drops a relative value without a word. Place 1. |
| 29 | #408 checkpoint for another agent uses caller's fill | wanted | Main's CHANGELOG.md:3286 only records the problem, "whose fix remains separate". Place 1. |
| 30 | #496 comprehension: Python repo reported complete | wanted | Issue open; not on main or a package. |
| 31 | #721 normalize_prefixes ignores casefold | drop | On the accepted drop list; issue closed. |
| 32 | #739 reset barrier: two test gaps | wanted | Tests only; not on main. Place 7. |
| 33 | #748 backup refuses when the session changes | wanted | Not on main or a package. Place 2. |
| 34 | #833 supervisor PowerShell message cuts the path | wanted | The maintainers said "#833 stays"; not on main. |
| 35 | #838 fence check and doctor share one routine | drop | On the accepted drop list; issue closed. |
| 36 | #885 skills check wordings | wanted | Issue open; not on main or a package (conflicts in test_skill_pinned_runtime.py). |
| 37 | #982 long store path blames Git | wanted | Main's lanes.py:833 still says "could not compute the diff (git unavailable)". |
| 38 | #985 gitdir include turns ignoreStat on | wanted | Main's cli.py:6401 checks only `includeif.onbranch:`; there is no gitdir check in cli.py. |
| 39 | #986 lifecycle lock 'held without valid owner' | wanted | Main's lifecycle_lock.py:674 still raises "the OS lock is held without valid held-owner metadata". |
| 40 | #994 console-launcher warning names the profile | drop | On the accepted drop list; issue closed. |
| 41 | #996 lane delivery re-reads change a damaged record | **landed: main** | PR #1100 (merge 07937e37) brought 1bad981a onto main; 0.108.0 entry at CHANGELOG.md:65; issue closed. |
| 42 | #1006 unfinished delivery counts as verified | wanted | Issue open; not on main or a package. Own PR, last. |

## How it was checked
- **The 42 rows** are the builds in the table of the first #1071 comment, from #732 to #1006. The hold stack (#857, #873, #879 and the #879 drop) and the three earlier drops (#770, #795, #801 and others) are left out.
- **Containment:** for each candidate, `git merge-base --is-ancestor` of the row's head, plus the newer heads the thread names: #252 1c95471a, #352 d0a40bf0, #968 16791053, #994 2bc21c0a, #985 486b085a, group E c0d9e516, #458 4185f9f6 and #713 64cd7a3d.
- **Change notes:** `changelog.d/<issue>-*` and "(#N)" in CHANGELOG.md, on each candidate. Main's commit messages were searched for each issue number, and each package's commits beyond main too.
- **Issue state:** read from GitHub today.
- **Code lines:** read on main 68add48210c67a2e6cf3fd0a505f495d41d35d0b. No tests were run.
- **Limit:** "wanted" means not landed and not dropped. It is not a new red-test run. The earlier wave 0 run (on 86fc1463) found every rebuild row still failing, and nothing since then puts a row on main except #1004 and #996.
