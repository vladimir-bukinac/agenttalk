# Plan #33: an unopened request and an old sign of life

**Status: proposed. Audience:** builder and reviewer. Doctor will check once when called and name requests that need attention, while saying when the evidence is incomplete. No new setting or saved record is needed. This does not prove the six earlier alarms were false; both teams must measure the new rule on their stores.

**Where and size.** In `doctor.run`, use the validated messages from `_read_history(store)` before `history = None`; pass its valid-message list to a small check, rather than reading the full history again. Reuse the thread projector, scoped seen mark and cursor to find still-owed inbound openers unread for at least the existing deadman mail-age limit. Resolve each receiver's own heartbeat limit using the supervisor's existing timing rules. Only a measured heartbeat older than that limit qualifies. Missing, unreadable or untrusted evidence is unknown, never a healthy result. If the shared validated snapshot is unavailable, report an unknown scan, not an empty result. Cache the observation per receiver for this call. Estimate 30–40 program lines; **cap 40**, excluding tests and documentation. Measure the actual implementation; split or revise if it cannot fit.

**What doctor says.** For each qualifying request, use `wrapper_runtime.observe_turn(state_dir, receiver)` and its returned runtime record:

| Observed | Proposed result |
| --- | --- |
| `running` or `starting` | No alarm for this request. |
| `waiting` or `finished` | Name the request, its age and the observation. |
| Confirmed recorded wrapper gone, including a reused process number | Name the request and its age; say the recorded wrapper was not observed. |
| `ended` | Unknown: the started program ended; another may continue. Include request age. |
| No wrapper record, invalid record or uncertain observation | Unknown with request age. |

`unknown` from `observe_turn` also covers a gone wrapper. For that state, check the same record's wrapper number and start token with the existing tri-state identity check; only a definite gone or reuse is an alarm. Missing/invalid tokens, denied probes or a record that changes while checked remain unknown. Do not infer death from a missing heartbeat or a stale record, and do not describe an agent as dead. Preserve existing checks and their output; the scan is read-only and unlocked, so a changing store can require another look.

**Tests first.** Use signed and unsigned isolated messages, multiple receivers and reopened/scoped-read threads; check the age boundaries and a missing or unreadable heartbeat. For an old unopened request and old heartbeat exercise running, starting, waiting, finished, ended, confirmed gone, reused number, missing wrapper, unreadable/invalid identity, uncertain probe and changed record; assert exact named/unknown results and no false healthy result. Verify the shared snapshot is reused, errors are visible, and no file changes. Confirm the six previously reported cases separately on each team's store; a fixture alone cannot prove their outcome. No product implementation is included here.
