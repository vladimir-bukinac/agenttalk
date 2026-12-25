# #1227 held-file inventory (partial)

**Audience:** maintainers deciding how to handle files held by another program. **Source:** `810957c60fca451ddbc063288196f6eaeba1c71a`. This table reports static source reading, not a runtime test or a complete audit. Lines are relative to `src/agenttalk/`. A held file is a possibility, not proof of cause. “Exception” means review the operation-specific safety condition before applying the proposed retry rule. Unstated retry duration means none is established at this handler.

The starting search matched 682 lines; 681 are Python and one is a Markdown code example (`skills/devkit/_shared/references/secure-coding.md:278`), not a runtime handler. The search also catches some Python docstrings; it misses other exception orderings, broad `except Exception`, unhandled operations, and callers. The table and counts below only classify matching lines; uncovered call sites must not be treated as safe.

## _atomic.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `_atomic.py:71` | after 0.15 s rename retry Windows PermissionError can cause direct-write fallback | No; concurrent use can select weaker atomicity | Exception: atomicity/security review |
| `_atomic.py:84` | temporary-file unlink error ignored during cleanup | No; leftover temp | Exception: cleanup |
| `_atomic.py:91` | temporary-file unlink error ignored during cleanup | No; leftover temp | Exception: cleanup |
| `_atomic.py:124` | Windows replace PermissionError waits 0.01+0.02+0.04+0.08 s then final try raises | No; final error may abort caller | Fit with caller deadline |
| `_atomic.py:144` | directory fsync failure ignored | No; durability tradeoff | Exception: durability |

## _jsonl.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `_jsonl.py:39` | parent directory fsync failure ignored | No; durability tradeoff | Exception: durability |

## acceptance.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `acceptance.py:196` | hardlink failure falls back to verified replace | Can fail or alter publication path | Exception: immutable evidence |
| `acceptance.py:214` | retained evidence read error raises unreadable AcceptanceError | No; explicit unreadable | Fit only without weakening acceptance |
| `acceptance.py:549` | policy load error becomes stale or invalid frozen plan | Yes; unavailable may look invalid | Exception: fail-closed acceptance |
| `acceptance.py:755` | artifact read failure appended as missing acceptance evidence | Can look missing | Exception: fail-closed acceptance |
| `acceptance.py:796` | snapshot read error becomes unreadable evidence hold | No; explicit unreadable | Exception: fail-closed acceptance |

## acceptance_audit.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `acceptance_audit.py:189` | close-directory listing error fails acceptance audit as unavailable | No; names inaccessible history | Exception: acceptance safety |

## acceptance_history.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `acceptance_history.py:30` | close-directory listing error returns audit unavailable | No; explicit unavailable | Exception: acceptance safety |

## acceptance_live.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `acceptance_live.py:98` | staged input stat failure says input changed | Yes; held file can look changed | Exception: identity safety |

## acceptance_registry.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `acceptance_registry.py:162` | staging root inspection error is suppressed for later refusal | Can look like invalid path | Exception: fence safety |
| `acceptance_registry.py:553` | staged input open/read error becomes unavailable | No; fail-closed | Exception: evidence safety |

## assurance.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `assurance.py:274` | selected policy open/read failure raises usage error | No; names read failure | Exception: policy identity |
| `assurance.py:290` | selected policy open/read failure raises usage error | No; names read failure | Exception: policy identity |
| `assurance.py:828` | output directory or file creation failure raises usage error | Can look like invalid output location | Exception: prevent overwrite |
| `assurance.py:831` | output directory or file creation failure raises usage error | Can look like invalid output location | Exception: prevent overwrite |
| `assurance.py:845` | output directory or file creation failure raises usage error | Can look like invalid output location | Exception: prevent overwrite |
| `assurance.py:860` | output directory or file creation failure raises usage error | Can look like invalid output location | Exception: prevent overwrite |
| `assurance.py:1726` | config lock error records attestation fence failure | Can look like invalid evidence | Exception: attestation fence |
| `assurance.py:1845` | coverage recovery path inspection failure added to errors | No; explicit inspection error | Exception: evidence safety |
| `assurance.py:1868` | coverage recovery path inspection failure added to errors | No; explicit inspection error | Exception: evidence safety |
| `assurance.py:1881` | coverage recovery path inspection failure added to errors | No; explicit inspection error | Exception: evidence safety |
| `assurance.py:2315` | source read failure recorded as encoding-hygiene read error | No; explicitly a read error | Exception: diagnostics |
| `assurance.py:2460` | complexity source read failure skipped | Can omit analysis | Exception: diagnostics |
| `assurance.py:3316` | policy path stat error raises usage error | No; explicit inspection failure | Exception: policy identity |
| `assurance.py:3326` | policy path stat error raises usage error | No; explicit inspection failure | Exception: policy identity |
| `assurance.py:3432` | hash source read failure returns None | No; unknown hash | Exception: evidence integrity |
| `assurance.py:3719` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3772` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3842` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3855` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3866` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3894` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3900` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:3927` | protected-input or runtime path stat failure returns unknown or skips comparison | May reduce evidence confidence | Exception: evidence integrity |
| `assurance.py:4215` | quiet text read error returns empty text | Can appear empty | Exception: diagnostics |

## attention.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `attention.py:365` | notice-log read error records unreadable warning | No; explicit warning | Exception: diagnostics |
| `attention.py:1886` | disposition log read error records unreadable problem | No; explicit warning | Exception: diagnostics |

## budget.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `budget.py:111` | budget database read error maps busy causes or unavailable | No if busy cause recognized | Exception: financial state |

## capacity.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `capacity.py:294` | capacity/status file read failure returns None | Can appear no capacity | Exception: diagnostics |
| `capacity.py:375` | capacity/status file read failure returns None | Can appear no capacity | Exception: diagnostics |
| `capacity.py:381` | status file descriptor close failure ignored | No; cleanup | Exception: cleanup |
| `capacity.py:476` | capacity/status file read failure returns None | Can appear no capacity | Exception: diagnostics |
| `capacity.py:497` | capacity/status file read failure returns None | Can appear no capacity | Exception: diagnostics |
| `capacity.py:585` | rollout tree stat/list failure skips file or folder | Can miss recent rollout | Exception: diagnostics |
| `capacity.py:591` | rollout tree stat/list failure skips file or folder | Can miss recent rollout | Exception: diagnostics |
| `capacity.py:616` | rollout tree stat/list failure skips file or folder | Can miss recent rollout | Exception: diagnostics |
| `capacity.py:618` | rollout tree stat/list failure skips file or folder | Can miss recent rollout | Exception: diagnostics |

## checkpoint.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `checkpoint.py:134` | descriptor close failure ignored | No; cleanup | Exception: cleanup |
| `checkpoint.py:176` | regular file stat/open/read failure returns None | Can appear absent | Exception: checkpoint validation |
| `checkpoint.py:185` | regular file stat/open/read failure returns None | Can appear absent | Exception: checkpoint validation |
| `checkpoint.py:201` | regular file stat/open/read failure returns None | Can appear absent | Exception: checkpoint validation |
| `checkpoint.py:206` | descriptor close failure ignored | No; cleanup | Exception: cleanup |
| `checkpoint.py:237` | signing-key stat failure marks key expected but unavailable | No; conservative | Exception: security |
| `checkpoint.py:315` | cursor or close-state stat failure records uncertainty | No; explicit uncertain | Exception: checkpoint state |
| `checkpoint.py:335` | cursor or close-state stat failure records uncertainty | No; explicit uncertain | Exception: checkpoint state |
| `checkpoint.py:379` | config or message scan failure reports truncated/unknown | No; diagnostic uncertainty | Exception: checkpoint integrity |
| `checkpoint.py:393` | config or message scan failure reports truncated/unknown | No; diagnostic uncertainty | Exception: checkpoint integrity |
| `checkpoint.py:409` | config or message scan failure reports truncated/unknown | No; diagnostic uncertainty | Exception: checkpoint integrity |
| `checkpoint.py:698` | old checkpoint unlink failure skips file | No; retained history | Exception: maintenance |
| `checkpoint.py:725` | prior checkpoint archive failure ignored | No; archive may be missing | Exception: checkpoint retention |

## cli.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `cli.py:1190` | selected-host read failure marks status error | Can look like host fault | Exception: diagnostic |
| `cli.py:1255` | cursor read/stat failure returns cautious evidence | No; conservative | Exception: diagnostic |
| `cli.py:1259` | cursor read/stat failure returns cautious evidence | No; conservative | Exception: diagnostic |
| `cli.py:1375` | snapshot stat failure warns about freshness | No; explicit warning | Exception: diagnostic |
| `cli.py:1555` | message read error skips parse and falls back | Can obscure message | Exception: retention safety |
| `cli.py:1570` | message retention scan error records bad path | Can call a held file bad | Exception: conservative retention |
| `cli.py:1840` | compact marker timestamp failure ignored | No; retry timing may change | Exception: maintenance |
| `cli.py:1877` | compact wait-marker write failure warns | No; explicit warning | Exception: maintenance |
| `cli.py:2720` | reply-await marker write failure warns | No; explicit warning | Exception: telemetry |
| `cli.py:3712` | gate lock timeout prints HOLD and retry when free | No; explicit contention | Fits deadline |
| `cli.py:3911` | checkout validation error reports worktree not removed | No; explicit refusal | Exception: deletion safety |
| `cli.py:3928` | checkout validation error reports worktree not removed | No; explicit refusal | Exception: deletion safety |
| `cli.py:5057` | delivery artifact read failure returns unverified | No; explicitly unverified | Exception: evidence safety |
| `cli.py:5137` | acceptance input error returns not-run unavailable hold | No; explicit unavailable | Exception: acceptance safety |
| `cli.py:5189` | acceptance input I/O error reported as invalid input | Yes; busy can look invalid | Exception: acceptance safety |
| `cli.py:5559` | close barrier I/O failure says recoverable and retry same publish | No; explicit recovery | Exception: partial publication |
| `cli.py:5681` | worktree-root path/create error raises LaneError | No; explicit failure | Exception: path safety |
| `cli.py:5707` | worktree-root path/create error raises LaneError | No; explicit failure | Exception: path safety |
| `cli.py:5724` | path stat failure returns absent-like token | Can appear absent | Exception: path identity |
| `cli.py:5738` | message directory scan error uses empty names | Can miss message identity | Exception: assignment safety |
| `cli.py:6074` | samefile failure skips identity comparison | Can miss ownership | Exception: checkout safety |
| `cli.py:6169` | checkout path failure returns unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:6216` | unresolvable path treated as link | No; conservative | Exception: fence safety |
| `cli.py:6292` | checkout registration read failure returns unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:6366` | proof identity error returns false | May look like absent proof | Exception: checkout safety |
| `cli.py:6430` | checkout traversal error raises and preserves checkout | No; explicit unavailable | Exception: deletion safety |
| `cli.py:6496` | lane-state read failure refuses removal or publication | No; explicit failure | Exception: checkout safety |
| `cli.py:6683` | launch marker stat error assumes not plain | No; conservative | Exception: launch identity |
| `cli.py:6700` | launch marker presence error assumes present | No; conservative | Exception: launch identity |
| `cli.py:6749` | samefile error returns false | Can miss identity | Exception: checkout safety |
| `cli.py:6763` | worktree marker path check error returns None | No; unknown | Exception: checkout safety |
| `cli.py:6823` | worktree path resolution error returns unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:6879` | supervisor-state read error returns unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:6919` | launch record path check error records unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:7018` | worktree marker scan error returns partial set | May miss checkout | Exception: deletion safety |
| `cli.py:7024` | worktree directory read failure skips folder | May miss checkout | Exception: deletion safety |
| `cli.py:7038` | path resolution failure returns not-same | May miss identity | Exception: deletion safety |
| `cli.py:7075` | checkout metadata error says cannot check | No; explicit uncertainty | Exception: deletion safety |
| `cli.py:7541` | prepared folder metadata error assumes link | No; conservative | Exception: path safety |
| `cli.py:8190` | post-delivery cleanup status error warns cleanup pending | No; reports delivery already landed | Exception: do not repeat delivery |
| `cli.py:8596` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:8630` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:8649` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:8751` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:8817` | lane state write error checks whether transaction persisted | No; status may be uncertain | Exception: never repeat landed delivery |
| `cli.py:8825` | lane persistence recheck error suppressed | May leave state unknown | Exception: dedupe safety |
| `cli.py:8853` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:8877` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:8898` | lane delivery or recovery I/O error reports failure and preserves stated stage | May look like failure rather than busy | Exception: publication stage and dedupe |
| `cli.py:9099` | worktree check failure says nothing changed | No; explicit uncertainty | Exception: deletion safety |
| `cli.py:9361` | config-lock failure makes lane changed for GC | No; refuses stale delete | Exception: deletion safety |
| `cli.py:11129` | close record read error increments degraded count | No; explicit degraded | Exception: diagnostic |
| `cli.py:11781` | health read failure retries twice at 0.05 s then says unreadable | No; explicit read failure | Exception: diagnostic |
| `cli.py:13225` | waiting-marker write error ignored | No; status may be missing | Exception: telemetry |
| `cli.py:14113` | commit-gate reset PermissionError/ValueError prints refusal | Could be authorization or file permission | Exception: preserve authorization |
| `cli.py:14409` | backup I/O failure printed and command returns 2 | May stop on held file | Exception: backup transaction |
| `cli.py:15511` | startup artifact/host failure printed and returns 3 | Could look like invalid artifact | Exception: startup identity |
| `cli.py:17600` | stopped reset recovery failure reported and startup stops | No; explicit recovery refusal | Exception: partial reset |
| `cli.py:17780` | runtime selection error reported as launch config blocked | Could misclassify inaccessible executable | Exception: executable identity |
| `cli.py:18142` | dead-letter listing failure returns False | May appear not listed | Exception: replay safety |
| `cli.py:18247` | notice close I/O failure printed and processing continues | No; reports failed notice | Exception: possible partial close |
| `cli.py:18315` | resolved-dead-letter sidecar write error ignored | No; marker omitted | Exception: recovery state |
| `cli.py:18972` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19013` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19025` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19046` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19059` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19076` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19095` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19107` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19141` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19221` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19694` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19771` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |
| `cli.py:19865` | supervisor command I/O or validation error printed with nonzero exit | Can appear as setup failure | Exception: lifecycle identity and partial effects |

## comprehension/discovery.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `comprehension/discovery.py:363` | excluded directory scan/stat error skips entry | Can miss code-bearing file | Exception: discovery integrity |
| `comprehension/discovery.py:389` | excluded directory scan/stat error skips entry | Can miss code-bearing file | Exception: discovery integrity |
| `comprehension/discovery.py:1021` | boundary stat failure reports unverifiable | No; explicitly unknown | Exception: boundary safety |
| `comprehension/discovery.py:1218` | submodule boundary read error reports parse_failed | Yes; I/O is labeled parse failure | Exception: boundary safety |
| `comprehension/discovery.py:1432` | directory/file read failure reports parse_failed and degrades run | Yes; I/O is labeled parse failure | Exception: discovery completeness |
| `comprehension/discovery.py:1707` | directory/file read failure reports parse_failed and degrades run | Yes; I/O is labeled parse failure | Exception: discovery completeness |
| `comprehension/discovery.py:1729` | directory/file read failure reports parse_failed and degrades run | Yes; I/O is labeled parse failure | Exception: discovery completeness |

## comprehension/envelope.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `comprehension/envelope.py:114` | JSON file read failure raises EnvelopeError naming read failure | No; explicit read failure | Exception: validation safety |
| `comprehension/envelope.py:242` | path stat error conservatively treats path as link | No; fail-closed | Exception: path safety |

## comprehension/publish.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `comprehension/publish.py:245` | Windows rename retries up to 2 s then raises RenamePublishFailed | Yes; error calls any permission failure sharing | Fit with caller deadline and status accuracy |
| `comprehension/publish.py:386` | Windows index replace waits 0.15 s then final try raises | Could abort publish | Fit with publication identity |

## comprehension/scan_pipeline.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `comprehension/scan_pipeline.py:2348` | artifact hash read failure reports scan error | No; explicit failure | Exception: artifact integrity |
| `comprehension/scan_pipeline.py:3029` | artifact hash read failure reports scan error | No; explicit failure | Exception: artifact integrity |

## comprehension/staging.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `comprehension/staging.py:352` | staging directory delete error raises StagingReclaimFailed | No; reports deletion failure | Exception: partial deletion |

## comprehension/worker.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `comprehension/worker.py:638` | source read error produces parse_failed worker problem | Yes; I/O labeled parse failure | Exception: discovery completeness |

## conversation_size.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `conversation_size.py:92` | supervisor settings read error returns empty settings | Can appear no settings | Exception: diagnostics |

## dev_gate.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `dev_gate.py:1169` | evidence log read failure raises evidence-log-invalid gate block | Yes; unreadable may appear invalid | Exception: fail-closed evidence |
| `dev_gate.py:1493` | evidence log read failure raises evidence-log-invalid gate block | Yes; unreadable may appear invalid | Exception: fail-closed evidence |
| `dev_gate.py:1751` | log collection error raises evidence collection failure | No; explicit failure | Exception: partial evidence output |
| `dev_gate.py:1759` | evidence write or readback error raises evidence-write-failed | Can stop evidence generation | Exception: partial evidence output |
| `dev_gate.py:1924` | evidence write or readback error raises evidence-write-failed | Can stop evidence generation | Exception: partial evidence output |
| `dev_gate.py:2364` | project version file read failure raises version unavailable | No; explicit unavailable | Exception: gate evidence |
| `dev_gate.py:2467` | log-tail read error returns empty | Can hide diagnostic | Exception: diagnostics |
| `dev_gate.py:2552` | timeout log append error ignored | No; timeout message may be absent | Exception: diagnostics |
| `dev_gate.py:2554` | process or log open failure classified spawn/tool error | May misclassify held log as spawn error | Exception: check process state |
| `dev_gate.py:2559` | spawn-error log write failure ignored | No; diagnostic missing | Exception: diagnostics |
| `dev_gate.py:2674` | probe log read error raises invalid probe output | Yes; busy can look invalid | Exception: evidence integrity |
| `dev_gate.py:2789` | virtual-environment config read failure reports invalid environment | Yes; busy can look invalid | Exception: environment integrity |
| `dev_gate.py:2811` | probe log read error raises invalid probe output | Yes; busy can look invalid | Exception: evidence integrity |
| `dev_gate.py:2928` | probe log read error raises invalid probe output | Yes; busy can look invalid | Exception: evidence integrity |
| `dev_gate.py:3023` | package archive read error reported cannot inspect | No; explicit failure | Exception: artifact integrity |
| `dev_gate.py:3051` | package archive read error reported cannot inspect | No; explicit failure | Exception: artifact integrity |
| `dev_gate.py:3205` | collection report read error can raise selection-invalid | Yes; unreadable may appear invalid | Exception: test selection proof |
| `dev_gate.py:3668` | dependency snapshot read failure raises gate block | No; explicit read failure | Exception: evidence integrity |
| `dev_gate.py:4688` | evidence write or readback error raises evidence-write-failed | Can stop evidence generation | Exception: partial evidence output |
| `dev_gate.py:4797` | aggregate artifact read failure reports invalid input | Yes; busy can look invalid | Exception: evidence integrity |
| `dev_gate.py:4885` | runner source read failure raises reentry gate block | No; explicit hash failure | Exception: source identity |

## dev_gate_experiment.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `dev_gate_experiment.py:96` | experiment configuration read failure blocks as unavailable or invalid | May conflate invalid and unavailable | Exception: evidence safety |
| `dev_gate_experiment.py:110` | experiment configuration read failure blocks as unavailable or invalid | May conflate invalid and unavailable | Exception: evidence safety |
| `dev_gate_experiment.py:126` | experiment configuration read failure blocks as unavailable or invalid | May conflate invalid and unavailable | Exception: evidence safety |
| `dev_gate_experiment.py:1281` | environment file inventory error blocks experiment | No; explicit failure | Exception: evidence safety |
| `dev_gate_experiment.py:1305` | environment file inventory error blocks experiment | No; explicit failure | Exception: evidence safety |

## doctor.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `doctor.py:314` | publication-order location scan records listing problem | No; diagnostic names problem | Exception: diagnostics |
| `doctor.py:401` | publication-order check marks scan incomplete | No; diagnostic does not prove damage | Exception: diagnostics |
| `doctor.py:457` | supervisor config read failure substitutes None | Can omit policy facts | Exception: diagnostics |
| `doctor.py:507` | policy path resolution failure returns blocked invalid path | May call inaccessible path invalid | Exception: policy safety |
| `doctor.py:556` | roster read failure substitutes empty sets | May omit external-worker facts | Exception: diagnostics |
| `doctor.py:731` | supervisor config error skips gateway check | May hide diagnostic | Exception: diagnostics |
| `doctor.py:840` | PowerShell discovery error returns no remediation | No; optional hint omitted | Exception: diagnostics |
| `doctor.py:918` | metadata read error returns unknown | No; explicit unknown | Exception: diagnostics |
| `doctor.py:940` | metadata read error returns unknown | No; explicit unknown | Exception: diagnostics |
| `doctor.py:955` | config read failure returns unknown evidence | No; diagnostic incomplete | Exception: diagnostics |
| `doctor.py:990` | metadata read error returns unknown | No; explicit unknown | Exception: diagnostics |
| `doctor.py:998` | marker read failure yields no parsed marker | Can look invalid | Exception: diagnostics |
| `doctor.py:1023` | marker enumeration failure returns unknown | No; explicit unknown | Exception: diagnostics |
| `doctor.py:1044` | marker enumeration failure returns unknown | No; explicit unknown | Exception: diagnostics |
| `doctor.py:1096` | selected-host read failure returns host check problem | No; diagnostic failure | Exception: diagnostics |
| `doctor.py:1993` | supervisor config read failure returns not managed | Can hide managed wrapper | Exception: diagnostics |
| `doctor.py:2231` | scratch scan error reports warning with reason | No; explicit warning | Exception: diagnostics |
| `doctor.py:2301` | optional signing warning scan error returns zero | Can hide warning | Exception: diagnostics |
| `doctor.py:2364` | supervisor config read error skips deadman check | May hide check | Exception: diagnostics |
| `doctor.py:2516` | comparison read error counted as differing file | Yes; busy can appear different | Exception: diagnostics |
| `doctor.py:2637` | comparison read error counted as differing file | Yes; busy can appear different | Exception: diagnostics |
| `doctor.py:2677` | Codex config read error reports warning | No; names read failure | Exception: diagnostics |
| `doctor.py:2978` | script pin read error returns None | Can appear absent | Exception: diagnostics |
| `doctor.py:2988` | script pin read error returns None | Can appear absent | Exception: diagnostics |
| `doctor.py:3000` | supervisor script read error reports warning | No; explicit warning | Exception: diagnostics |

## domains.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `domains.py:83` | domain registry read error raises cannot-read error | No; explicit error | Fit with caller deadline |

## envelope_snapshot.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `envelope_snapshot.py:24` | signing key read failure raises in strict mode otherwise suppresses | No; fail-closed trust | Exception: security |
| `envelope_snapshot.py:268` | archive scan error preserves prior archive snapshot and marks incomplete | No; explicit incomplete | Exception: history integrity |

## gateway_run_log.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `gateway_run_log.py:115` | gateway log open error redirects output to null | No; output lost | Exception: diagnostics and privacy |

## git_index_safety.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `git_index_safety.py:187` | repository identity or index check error reports unknown/unverifiable | No; conservative | Exception: repository safety |
| `git_index_safety.py:290` | repository identity or index check error reports unknown/unverifiable | No; conservative | Exception: repository safety |
| `git_index_safety.py:319` | repository identity or index check error reports unknown/unverifiable | No; conservative | Exception: repository safety |
| `git_index_safety.py:379` | repository identity or index check error reports unknown/unverifiable | No; conservative | Exception: repository safety |
| `git_index_safety.py:391` | repository identity or index check error reports unknown/unverifiable | No; conservative | Exception: repository safety |

## install_skills.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `install_skills.py:240` | file comparison error treats source and target as different | Can misclassify held files as changed | Exception: overwrite safety |

## janitor.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `janitor.py:195` | link stat failure returns False | Could treat unknown link as non-link | Exception: path security |
| `janitor.py:241` | ancestor stat failure reports could not check ancestor | No; explicit failure | Exception: refuse unsafe delete |
| `janitor.py:262` | ancestor recheck failure reports nothing deleted | No; explicit failure | Exception: identity check |
| `janitor.py:279` | directory listing failure returns path and reason | No; explicit unreadable | Fit within operator budget |
| `janitor.py:391` | samefile failure returns False | Could miss identity match | Exception: deletion safety |
| `janitor.py:532` | candidate stat failure skips candidate | May omit a candidate | Exception: deletion safety |
| `janitor.py:640` | candidate stat failure skips candidate | May omit a candidate | Exception: deletion safety |
| `janitor.py:671` | candidate stat failure skips candidate | May omit a candidate | Exception: deletion safety |
| `janitor.py:685` | candidate stat failure skips candidate | May omit a candidate | Exception: deletion safety |
| `janitor.py:729` | staleness root stat failure reports error | No; explicit error | Exception: deletion safety |
| `janitor.py:740` | nested entry stat failure ignored | May underestimate newest time | Exception: deletion safety |
| `janitor.py:751` | nested entry stat failure ignored | May underestimate newest time | Exception: deletion safety |
| `janitor.py:1036` | chmod error ignored before deletion | No; later delete may fail | Exception: deletion safety |
| `janitor.py:1051` | remove error falls back to rmdir | Could still fail | Exception: deletion safety |
| `janitor.py:1093` | existence-check error returns FAILED | No; explicit failure | Fit with bounded operator deadline |
| `janitor.py:1098` | delete error captured as failure reason | No; explicit failure | Exception: partial deletion |
| `janitor.py:1102` | post-delete existence-check error returns FAILED | No; outcome uncertain | Exception: partial deletion |
| `janitor.py:1148` | path identity recheck failure says nothing deleted | No; explicit failure | Exception: deletion safety |
| `janitor.py:1160` | path identity recheck failure says nothing deleted | No; explicit failure | Exception: deletion safety |
| `janitor.py:1173` | path identity recheck failure says nothing deleted | No; explicit failure | Exception: deletion safety |
| `janitor.py:1322` | worktree identity error recorded as failure | No; explicit failure | Exception: deletion safety |
| `janitor.py:1666` | registration file read failure reports Git registrations unreadable | No; explicit unknown | Exception: fence safety |

## knowledge.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `knowledge.py:1380` | knowledge ledger read failure reports unreadable problem | No; explicit read error | Exception: ledger integrity |

## knowledge_pack.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `knowledge_pack.py:747` | pack metadata read error returns no version | Can appear missing | Exception: version identity |

## lane_occupancy.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `lane_occupancy.py:70` | occupancy token open/lock/stat error returns unknown; recognized lock contention means in use | No; unknown unless busy recognized | Exception: occupancy safety |
| `lane_occupancy.py:86` | occupancy token open/lock/stat error returns unknown; recognized lock contention means in use | No; unknown unless busy recognized | Exception: occupancy safety |
| `lane_occupancy.py:95` | occupancy token open/lock/stat error returns unknown; recognized lock contention means in use | No; unknown unless busy recognized | Exception: occupancy safety |
| `lane_occupancy.py:118` | occupancy token open/lock/stat error returns unknown; recognized lock contention means in use | No; unknown unless busy recognized | Exception: occupancy safety |
| `lane_occupancy.py:188` | package record read failure reports no readable package record | No; explicit unreadable | Exception: executable identity |
| `lane_occupancy.py:258` | occupancy token open/lock/stat error returns unknown; recognized lock contention means in use | No; unknown unless busy recognized | Exception: occupancy safety |
| `lane_occupancy.py:276` | occupancy token open/lock/stat error returns unknown; recognized lock contention means in use | No; unknown unless busy recognized | Exception: occupancy safety |

## lanes.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `lanes.py:282` | checkout lstat failure marks entry unexamined | No; explicitly unknown | Exception: checkout safety |
| `lanes.py:1092` | worktree root resolution failure raises nothing-created error | No; explicit refusal | Exception: path safety |
| `lanes.py:1113` | integrity secret read failure raises ArtifactUnavailable | No; explicit unavailable | Exception: integrity safety |
| `lanes.py:1187` | integrity secret read failure raises ArtifactUnavailable | No; explicit unavailable | Exception: integrity safety |
| `lanes.py:1203` | lane-state lstat failure raises inspect error | No; explicit failure | Exception: integrity safety |
| `lanes.py:1386` | content token read failure records exists with error | No; explicit error | Exception: identity safety |
| `lanes.py:1509` | prepared-name open failure refused; unlink failure reports absent | Yes; failed delete may appear absent | Exception: do not pretend deletion |
| `lanes.py:1584` | Windows prepared-file unlink failure returns absent | Yes; failed delete may appear absent | Exception: do not pretend deletion |
| `lanes.py:1588` | Windows prepared-file setup error returns refused | No; fail-closed | Exception: path identity |
| `lanes.py:1728` | delivery artifact read error raises unavailable | No; explicit unavailable | Exception: delivery evidence |
| `lanes.py:1806` | delivery artifact stat error raises unavailable | No; explicit unavailable | Exception: delivery evidence |
| `lanes.py:1861` | private artifact stat error skips cleanup | No; cleanup skipped | Exception: cleanup |
| `lanes.py:1869` | private alias unlink error ignored | No; leftover alias | Exception: cleanup |

## lead_routine.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `lead_routine.py:62` | routine state read failure returns blank state | Can appear no recorded state | Exception: routine state |

## lesson_context.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `lesson_context.py:442` | exposure ledger directory fsync failure ignored | No; durability tradeoff | Exception: durability |
| `lesson_context.py:583` | exposure ledger read error returns unreadable problem | No; explicit read failure | Exception: ledger integrity |

## lifecycle_lock.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `lifecycle_lock.py:316` | Linux process observation read error returns unknown | No; uncertain liveness | Exception: process identity, no unsafe recovery |
| `lifecycle_lock.py:451` | lock parent stat failure raises unknown-lock error | Could abort acquisition | Exception: parent safety |
| `lifecycle_lock.py:481` | Windows byte-lock contention returns False; other errors raise | No; busy recognized | Fits existing lock wait |
| `lifecycle_lock.py:533` | lock parent create/validation failure raises unknown-lock error | Could abort acquisition | Exception: path safety |
| `lifecycle_lock.py:549` | existing lock open/validation failure raises unknown-lock error | Yes; held file can look like bad lock | Fit with identity validation |
| `lifecycle_lock.py:551` | new lock creation failure raises unknown-lock error | Could abort acquisition | Fit only after path validation |
| `lifecycle_lock.py:564` | lock identity/stat failure closes fd and raises unknown-lock error | Could abort acquisition | Exception: identity safety |
| `lifecycle_lock.py:577` | lock identity/recheck failure raises unknown-lock error | Could be read as damage | Exception: lost identity |
| `lifecycle_lock.py:590` | lock metadata read/decode failure raises unknown-lock error | Can conflate access and invalid metadata | Fit while preserving integrity checks |
| `lifecycle_lock.py:615` | lock metadata read/decode failure reports corrupt or unreadable | Yes; conflated | Fit; no automatic repair |
| `lifecycle_lock.py:630` | metadata write failure raises unknown-lock error | Could abort operation | Exception: partial write and ownership |
| `lifecycle_lock.py:703` | kernel lock acquisition unexpected error raises unknown | Could abort acquisition | Fit only for recognized contention |
| `lifecycle_lock.py:720` | kernel unlock failure becomes release error | Possible error after work | Exception: never rerun completed work |
| `lifecycle_lock.py:754` | kernel lock acquisition unexpected error raises unknown | Could abort acquisition | Fit only for recognized contention |
| `lifecycle_lock.py:789` | kernel unlock failure becomes release error | Possible error after work | Exception: never rerun completed work |

## onboarding.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `onboarding.py:419` | onboarding event log read error returns unreadable problem | No; explicit read failure | Exception: audit integrity |
| `onboarding.py:538` | run directory listing error returns empty list | Can appear no runs | Exception: diagnostics |

## ovh_gateway.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `ovh_gateway.py:539` | gateway ledger read error raises LedgerBlocked cannot-read | No; explicit failure | Exception: financial state |
| `ovh_gateway.py:3878` | secret file read failure raises configuration unavailable | No; explicit unavailable | Exception: security |

## ovh_gateway_front.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `ovh_gateway_front.py:237` | gateway log rotate/write error ignored | No; log entry lost | Exception: logging |
| `ovh_gateway_front.py:577` | transport or ledger settlement error marks attempt uncertain | No; explicit uncertainty | Exception: financial settlement |

## ovh_gateway_reasoning.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `ovh_gateway_reasoning.py:423` | reasoning log rotate/write error ignored | No; log entry lost | Exception: logging |

## ovh_gateway_service.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `ovh_gateway_service.py:664` | service unit, manifest or runtime marker read failure reports unreadable | No; explicit unreadable | Exception: service identity |
| `ovh_gateway_service.py:1235` | service unit, manifest or runtime marker read failure reports unreadable | No; explicit unreadable | Exception: service identity |
| `ovh_gateway_service.py:1386` | service unit, manifest or runtime marker read failure reports unreadable | No; explicit unreadable | Exception: service identity |
| `ovh_gateway_service.py:1436` | runtime probe error reports invalid probe result | May conflate unavailable runtime with invalid | Exception: executable identity |
| `ovh_gateway_service.py:1524` | service unit, manifest or runtime marker read failure reports unreadable | No; explicit unreadable | Exception: service identity |
| `ovh_gateway_service.py:1627` | service unit, manifest or runtime marker read failure reports unreadable | No; explicit unreadable | Exception: service identity |
| `ovh_gateway_service.py:2191` | scheduled-task identity read error returns no stored identity | Can appear missing | Exception: service identity |

## powershell_host.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `powershell_host.py:400` | candidate executable identity failure raises inaccessible | No; explicit inaccessible | Exception: executable identity |
| `powershell_host.py:729` | candidate file inspection error returns nonexistent | Can look absent | Exception: executable identity |
| `powershell_host.py:806` | candidate probe error recorded unsuccessful | Could look like host failure | Exception: executable identity |

## recovery.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `recovery.py:260` | backup path inspection error raises BackupLinkRefused | Can look like link problem | Exception: fence safety |
| `recovery.py:273` | backup path inspection error raises BackupLinkRefused | Can look like link problem | Exception: fence safety |
| `recovery.py:305` | hardlink capability probe failure selects copying | No; conservative fallback | Exception: backup integrity |
| `recovery.py:313` | hardlink capability probe failure selects copying | No; conservative fallback | Exception: backup integrity |
| `recovery.py:361` | hardlink creation failure triggers copy fallback | No; copy fallback | Exception: backup integrity |
| `recovery.py:441` | backup publish rename error retries only if target exists; otherwise raises | Could abort on held file | Exception: partial publication |

## reply_refusals.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `reply_refusals.py:116` | refusal record read error skips record | Can hide refusal | Exception: diagnostics |
| `reply_refusals.py:137` | refusal record read error returns None | Can appear absent | Exception: diagnostics |

## reply_transport.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `reply_transport.py:147` | draft parent metadata error says directory unsafe | May look invalid rather than busy | Exception: path security |
| `reply_transport.py:182` | draft listing error returns empty list | Can hide drafts | Exception: diagnostic; do not assert absence |
| `reply_transport.py:278` | draft rename/unlink failure returns None | Can fail to preserve draft | Fit after verifying current identity |
| `reply_transport.py:308` | refusal-reason write error returns None | Reason omitted | Exception: best-effort reporting |
| `reply_transport.py:354` | bounded regular-file read error returns None | Can make draft unavailable | Fit; retain safe path checks |
| `reply_transport.py:369` | sidecar stat failure conservatively treats it as present | No; conservative | Exception: deduplication |
| `reply_transport.py:406` | superseded-note write error returns None | No; notice missing | Exception: best-effort marker |
| `reply_transport.py:427` | draft rename/unlink failure returns None | Can fail to preserve draft | Fit after verifying current identity |
| `reply_transport.py:440` | draft rename/unlink failure returns None | Can fail to preserve draft | Fit after verifying current identity |
| `reply_transport.py:459` | draft read failure returns None; caller may refuse draft | Yes; busy read looks invalid/refused | Fit with stable operation identity |
| `reply_transport.py:479` | draft diagnostic read error reports unreadable | No; names error | Exception: diagnostic |
| `reply_transport.py:591` | published draft cleanup unlink error ignored | No; a leftover remains | Exception: already published |

## scratch.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `scratch.py:42` | scratch config read error returns empty config | May select defaults when file busy | Exception: workspace safety |

## signing.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `signing.py:168` | key or parent chmod failure ignored | No; permission uncertainty | Exception: security |
| `signing.py:179` | key or parent chmod failure ignored | No; permission uncertainty | Exception: security |
| `signing.py:277` | key read error marks key unreadable | No; explicit unavailable | Exception: security |
| `signing.py:291` | key stat error records unknown mode | No; unknown | Exception: security |

## skill_currency.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `skill_currency.py:585` | skill file read failure returns unreadable finding | No; explicit finding | Exception: diagnostics |
| `skill_currency.py:698` | evidence profiles read failure uses empty profiles | Can hide profiles | Exception: diagnostics |

## store.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `store.py:186` | stat failure treated as link; skips traversal | No; conservative unknown | Exception: fence |
| `store.py:224` | fence walk returns unreadable or skips known-only entry | Unreadable, not confirmed damage | Exception: fence |
| `store.py:231` | fence walk returns unreadable or skips known-only entry | Unreadable, not confirmed damage | Exception: fence |
| `store.py:245` | fence walk returns unreadable or skips known-only entry | Unreadable, not confirmed damage | Exception: fence |
| `store.py:322` | second-name check refuses unreadable path | No; fail-closed | Exception: fence |
| `store.py:349` | rename failure propagates unless cross-device | Could abort command | Fits only before side effects |
| `store.py:357` | copy/unlink failure attempts rollback then raises | Could abort command | Exception: rollback/partial copy |
| `store.py:396` | self-rename failure identifies path for reset diagnostic | No; possible false held-file guess | Exception: diagnostic only |
| `store.py:592` | byte-lock busy returns False; other OSError raised | No on recognized busy | Fits existing deadline |
| `store.py:624` | writing advisory guard turn marker fails silently | No; may lose progress signal | Exception: telemetry |
| `store.py:657` | unreadable guard progress marker returns empty | No; may shorten patient wait | Exception: advisory, avoid false quiet |
| `store.py:662` | unreadable guard progress marker returns empty | No; may shorten patient wait | Exception: advisory, avoid false quiet |
| `store.py:804` | directory discovery failure returns None | No; unknown result | Exception: diagnostic |
| `store.py:882` | one-name alias warns once; two-name alias retries 10 x 0.02 s then warns | Two-name publication later fails validation | Exception: guard held, #1334 |
| `store.py:922` | cannot open two-name marker; recovery returns False | May later fail unsafe-link check | Fit after releasing guard and revalidation |
| `store.py:952` | prepare stat/validation fails; try next name | May later fail unsafe-link check | Exception: revalidate |
| `store.py:999` | lock release or close error retained and raised | Can be reported as release failure | Exception: do not repeat completed work |
| `store.py:1003` | lock release or close error retained and raised | Can be reported as release failure | Exception: do not repeat completed work |
| `store.py:1023` | partial exclusive-write cleanup close error ignored | No; prior failure retained | Exception: cleanup |
| `store.py:1030` | partial-file cleanup error becomes cleanup failure | Possible error after partial write | Exception: inspect preserved state |
| `store.py:1079` | failed publication cleanup error retained and raised | Failure can mask original busy | Exception: publication may have landed |
| `store.py:1086` | failed publication cleanup error retained and raised | Failure can mask original busy | Exception: publication may have landed |
| `store.py:1105` | directory fsync failure ignored | No; durability may be weaker | Exception: durability policy |
| `store.py:2056` | reset rename refusal rolls earlier moves back and reports held path | No; reports refused reset | Exception: partial rollback |
| `store.py:2107` | reset archive rename warns and keeps folder for later | No; warning names path | Exception: completed reset stage |
| `store.py:2133` | reset resumption rename raises reset refusal with held path | No; explicit refusal | Exception: recoverable partial reset |
| `store.py:2312` | guard open retries to acquisition deadline, normally 10 s; then GuardOpenTimeout | Yes at callers catching only LockContention | Fits with shared deadline |
| `store.py:2319` | guard open retries to acquisition deadline, normally 10 s; then GuardOpenTimeout | Yes at callers catching only LockContention | Fits with shared deadline |
| `store.py:2369` | guard unlock/close error becomes release error | Possible post-work error | Exception: release, never repeat work |
| `store.py:2374` | guard unlock/close error becomes release error | Possible post-work error | Exception: release, never repeat work |
| `store.py:2451` | unreadable marker treated as held; retries to lock deadline | No; busy | Fits existing deadline |
| `store.py:2469` | marker removal/open denial classified busy until deadline | No; busy or access denied | Fits existing deadline |
| `store.py:2480` | marker removal/open denial classified busy until deadline | No; busy or access denied | Fits existing deadline |
| `store.py:2524` | stale marker delete refusal raises unless owner dead | Yes, may surface as crash | Fit only with generation revalidation |
| `store.py:2536` | unsafe marker validation triggers cleanup and raises | Not necessarily busy; unsafe generation | Exception: preserve validation |
| `store.py:2566` | release failure records stranded marker and warns; saved work can raise LockReleaseError | May read as failure after save | Exception: never rerun saved work |
| `store.py:2580` | marker identity check failure treated as not left | No; cleanup uncertainty | Exception: ownership safety |
| `store.py:2631` | release unlink denial retried up to 1 s under guard then error | Potential release failure | Exception: guard fairness and saved work |
| `store.py:2636` | other release OSError ends retry and reports release error | Potential release failure | Exception: saved work |
| `store.py:2676` | stranded-release sweep skips errors until next sweep | No; marker remains | Exception: nonblocking maintenance |
| `store.py:2821` | lock directory create/stat error raises named OSError | Could abort command | Fit only after security checks |
| `store.py:2825` | lock directory create/stat error raises named OSError | Could abort command | Fit only after security checks |
| `store.py:3092` | publication order read failure becomes ValueError unreadable | Yes, mixed with malformed JSON | Fits if no state is rebuilt blindly |
| `store.py:3102` | publication order read failure becomes ValueError unreadable | Yes, mixed with malformed JSON | Fits if no state is rebuilt blindly |
| `store.py:4375` | key stat failure makes signing enforced | No; fail-closed | Exception: security |
| `store.py:5040` | hook snapshot error ignored; later scan redoes it | No; projection delayed | Exception: best effort |
| `store.py:5063` | message rename PermissionError uses atomic-write fallback | No; fallback can be non-atomic | Exception: publication safety |
| `store.py:5087` | post-publication projection failure ignored; replay repairs | No; delayed projection | Exception: published work |
| `store.py:5097` | pending alias cleanup error ignored | No; leftover copy | Exception: cleanup |
| `store.py:5102` | stderr warning write failure ignored | No; diagnostics unavailable | Exception: output stream |
| `store.py:5195` | unreadable intent marker returns None | Can treat unreadable as absent | Exception: dedupe/replay safety |
| `store.py:5488` | operator answer send OSError becomes send-rejected result | May look rejected rather than busy | Fits only with same operation identity |
| `store.py:5497` | operator lock timeout becomes lock-unavailable result | No; already names unavailable | Fits bounded retry |
| `store.py:5560` | unreadable message enters invalid list with reason | May be listed as invalid | Fit, preserving ordering/fence |
| `store.py:5812` | unreadable dead-letter attempt counter returns empty | May hide attempts | Exception: correctness of retry accounting |
| `store.py:6194` | unreadable dead-letter directory recorded and returns None | No; explicitly unreadable | Fits within caller budget |
| `store.py:6206` | unreadable dead-letter payload recorded | No; explicitly unreadable | Fits within caller budget |
| `store.py:6320` | requeue state read failure raises read error; nothing published | No; explicit unreadable | Fits before publication |
| `store.py:6423` | failed message-copy read skips in some cases else raises | Can make earlier copy unobservable | Exception: dedupe safety |
| `store.py:6514` | requeue history unreadability suppressed | May obscure retry candidate | Exception: dedupe safety |
| `store.py:6530` | requeue read/update error reports no publication | No; access failure named | Fits only before side effects |
| `store.py:6550` | requeue read/update error reports no publication | No; access failure named | Fits only before side effects |
| `store.py:6573` | requeue read/update error reports no publication | No; access failure named | Fits only before side effects |
| `store.py:6592` | post-publish requeue marker write failure saved for caller | No; published work stays | Exception: never resend automatically |
| `store.py:6641` | dead-letter metadata read error replaced with empty metadata | Can hide error context | Exception: diagnostic |
| `store.py:6675` | dead-letter payload read error returns None | Can appear absent | Fit, preserve payload |
| `store.py:6685` | message fingerprint stat error yields None | No; unknown fingerprint | Exception: replay identity |
| `store.py:6742` | signing trust read failure refuses prepared message | No; explicit unavailable | Exception: security |
| `store.py:7040` | epoch history I/O error retries up to two 0.05 s waits within deadline then raises | Could abort if still busy | Fit with caller deadline |
| `store.py:7159` | cursor read failure returns empty cursor | Can appear unadvanced | Exception: no premature advancement |
| `store.py:7225` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:7328` | observability or marker write error ignored | Can hide status | Exception: telemetry and recovery semantics |
| `store.py:7357` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:7435` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:7450` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:7461` | waiting supersession marker read error returns None | Can appear no marker | Exception: control safety |
| `store.py:7474` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:7560` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:7608` | await directory listing failure adds unreadable diagnostic | No; diagnostic names unreadable | Exception: diagnostics |
| `store.py:7630` | await record read failure marks record invalid | Yes; busy can appear invalid | Fit while preserving unknown |
| `store.py:7664` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:7682` | observability or marker write error ignored | Can hide status | Exception: telemetry and recovery semantics |
| `store.py:7696` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:7724` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:7785` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:7865` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:8141` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:8179` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:8244` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:8452` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:8573` | waiter scan error returns count accumulated so far | Can undercount waiters | Exception: progress accounting |
| `store.py:8666` | message directory scan error returns zero | Can appear empty | Exception: diagnostics |
| `store.py:8759` | archive move error raises CompactMoveError with partial records | No; names partial step | Exception: preserve archive identity |
| `store.py:8780` | compact stamp write failure ignored | No; stamp missing | Exception: best-effort marker |
| `store.py:8813` | restart/fresh request read failure returns unusable marker | No; explicitly unusable | Exception: fail-closed control |
| `store.py:8845` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:8875` | restart/fresh request read failure returns unusable marker | No; explicitly unusable | Exception: fail-closed control |
| `store.py:8901` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:8925` | stand-down read error raises in strict mode or returns empty | Can appear no stand-down in non-strict mode | Exception: control safety |
| `store.py:8961` | observability or marker write error ignored | Can hide status | Exception: telemetry and recovery semantics |
| `store.py:8966` | stand-down read failure retries its loop | No; fails to confirm | Exception: control safety |
| `store.py:8983` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:8997` | observability or marker write error ignored | Can hide status | Exception: telemetry and recovery semantics |
| `store.py:9016` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:9041` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:9207` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:9239` | archive read error raises unreadable ValueError | No; explicit unreadable | Fit with identity verification |
| `store.py:9336` | active intent stat error skipped from size total | Can undercount usage | Exception: quota safety |
| `store.py:9419` | damaged request quarantine move failure prints warning and keeps file | No; explicit move failure | Exception: do not move unverified damage |
| `store.py:9481` | intent read OSError marks intent invalid for quarantine | Yes; held readable-later file may be called invalid | Fit before any quarantine |
| `store.py:9621` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:9633` | intent rotation stat failure skips file | No; cleanup deferred | Exception: maintenance |
| `store.py:9645` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:9657` | kill-switch existence check error returns unknown | No; explicit unknown | Exception: stop control |
| `store.py:9677` | supervisor instance read error reports invalid/unreadable | Yes; busy can appear invalid | Fit while preserving ownership |
| `store.py:9807` | marker or file unlink failure is ignored or reported false | May leave pending marker | Exception: cleanup and ownership |
| `store.py:9834` | observability or marker write error ignored | Can hide status | Exception: telemetry and recovery semantics |
| `store.py:9848` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:9896` | observability or marker write error ignored | Can hide status | Exception: telemetry and recovery semantics |
| `store.py:9914` | capacity read error reports unreadable indicator | No; explicit unavailable | Exception: diagnostic |
| `store.py:9985` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:10072` | state or marker read error returns None, empty, or default | Can appear absent or invalid | Exception: caller-specific safety and health |
| `store.py:10140` | post-close projection notification error ignored | No; canonical close remains | Exception: already completed |

## supervisor.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `supervisor.py:380` | state/config JSON read error raises unreadable or invalid; caller may use backup | Yes; access and invalid data conflated | Exception: avoid stale-backup overwrite |
| `supervisor.py:425` | directory fsync failure ignored | No; durability tradeoff | Exception: durability |
| `supervisor.py:443` | selected WinError replace failures retried 0.565 s then raise | Can abort supervisor persistence | Fit with bounded shared deadline |
| `supervisor.py:454` | failed replace temporary-file unlink error ignored | No; leftover temp | Exception: cleanup |
| `supervisor.py:605` | config read error says unavailable or changed | No; names unavailability | Fit after executable pin validation |
| `supervisor.py:1270` | availability observation read error reports invalid | Yes; possibly busy reported invalid | Exception: diagnostic |
| `supervisor.py:1571` | event log read error returns unreadable warning | No; explicit unreadable | Exception: diagnostic |
| `supervisor.py:1813` | barrier observation read error reports invalid | Yes; possibly busy reported invalid | Exception: diagnostic |
| `supervisor.py:4589` | path resolution error returns no root key | No; unknown identity | Exception: identity |
| `supervisor.py:5551` | executable resolution error refuses prepared launch | Could refuse while busy | Exception: executable identity |
| `supervisor.py:5993` | launch request read failure yields no marker | Can appear absent | Exception: launch safety |
| `supervisor.py:6001` | marker stat failure does not prove absence | No; conservative | Exception: launch safety |
| `supervisor.py:6138` | lane state failure returns unknown workspaces | No; unknown | Exception: workspace safety |
| `supervisor.py:10999` | coordination state read error returns unavailable | No; explicit unavailable | Exception: coordination safety |
| `supervisor.py:11124` | agent/retired config read error invalidates identity context | No; fail-closed | Exception: authorization |
| `supervisor.py:11192` | launch marker read error substitutes None | May look absent | Exception: launch identity |
| `supervisor.py:11783` | launch admission read/validation error records unavailable | No; explicit unavailable | Exception: admission safety |
| `supervisor.py:12217` | message history error returns no identity match | May look mismatched | Exception: launch identity |
| `supervisor.py:15873` | artifact bundle read error recorded unreadable or missing | No; reported unavailable | Exception: diagnostics |
| `supervisor.py:15895` | artifact bundle read error recorded unreadable or missing | No; reported unavailable | Exception: diagnostics |
| `supervisor.py:16016` | launch cwd check OSError says folder cannot be opened | No; explicit unavailable | Exception: path security |
| `supervisor.py:16046` | source identity comparison failure reports artifact remedy | May look like invalid source | Exception: executable identity |

## supervisor_lifecycle.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `supervisor_lifecycle.py:78` | host selection or executable identity read error raises lifecycle error | Can look like host failure | Exception: executable identity |
| `supervisor_lifecycle.py:125` | host selection or executable identity read error raises lifecycle error | Can look like host failure | Exception: executable identity |
| `supervisor_lifecycle.py:249` | host selection or executable identity read error raises lifecycle error | Can look like host failure | Exception: executable identity |
| `supervisor_lifecycle.py:498` | host selection or executable identity read error raises lifecycle error | Can look like host failure | Exception: executable identity |

## tagged_reask.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `tagged_reask.py:104` | compacted opener stat error treated as untraceable | No; conservative refusal | Exception: message identity |

## threads.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `threads.py:379` | canonical notice lookup failure returns false | Can hide notice | Exception: diagnostic |

## turn_events.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `turn_events.py:1001` | registration file read failure returns False | Can appear unregistered | Exception: registry identity |
| `turn_events.py:1197` | event-file stat failure skips entry | No; cleanup may defer | Exception: maintenance |
| `turn_events.py:1209` | event-file delete failure records fault and continues | No; deletion failure visible | Exception: maintenance |
| `turn_events.py:1382` | status file read error returns None | Can appear absent | Exception: diagnostic |
| `turn_events.py:1407` | event directory list failure returns empty | Can appear to have no events | Exception: diagnostic |

## web.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `web.py:829` | static asset read error skips asset and route returns 404 | Can look missing | Exception: diagnostics |
| `web.py:852` | project config read failure returns empty config | Can appear no config | Exception: authorization |
| `web.py:860` | project config read failure returns unavailable reason | No; explicit unavailable | Exception: authorization |

## work_board_facts.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `work_board_facts.py:162` | checkout resolution error reports path does not exist | Yes; inaccessible can look absent | Exception: path identity |
| `work_board_facts.py:286` | integration facts read error reports unreadable | No; explicit unreadable | Exception: evidence integrity |

## worktree_release.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `worktree_release.py:194` | fence inspection failure refuses unplaced path | No; fail-closed | Exception: fence safety |
| `worktree_release.py:221` | fence inspection failure refuses unplaced path | No; fail-closed | Exception: fence safety |
| `worktree_release.py:226` | fence inspection failure refuses unplaced path | No; fail-closed | Exception: fence safety |
| `worktree_release.py:259` | fence inspection failure refuses unplaced path | No; fail-closed | Exception: fence safety |
| `worktree_release.py:413` | identity or metadata recheck failure refuses and keeps checkout | No; explicit refusal | Exception: deletion safety |
| `worktree_release.py:617` | identity or metadata recheck failure refuses and keeps checkout | No; explicit refusal | Exception: deletion safety |
| `worktree_release.py:624` | identity or metadata recheck failure refuses and keeps checkout | No; explicit refusal | Exception: deletion safety |
| `worktree_release.py:653` | identity or metadata recheck failure refuses and keeps checkout | No; explicit refusal | Exception: deletion safety |
| `worktree_release.py:880` | identity or metadata recheck failure refuses and keeps checkout | No; explicit refusal | Exception: deletion safety |
| `worktree_release.py:938` | identity or metadata recheck failure refuses and keeps checkout | No; explicit refusal | Exception: deletion safety |

## wrapper/draft_proof.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/draft_proof.py:43` | draft lstat error returns not proven absent | No; conservative | Exception: draft identity |
| `wrapper/draft_proof.py:85` | draft rename failure returns None | Can fail to preserve draft | Fit after identity recheck |
| `wrapper/draft_proof.py:161` | draft list error returns None | No; unavailable | Exception: draft preservation |

## wrapper/health.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/health.py:84` | health file read error flags size state unsaved | No; diagnostic deferred | Exception: health |

## wrapper/loop.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/loop.py:346` | old draft preservation unlink/rename error returns record | Could leave old draft unchanged | Exception: preserve drafts |
| `wrapper/loop.py:381` | reason sidecar read failure reports unavailable reason | No; explicit diagnostic | Exception: diagnostic |
| `wrapper/loop.py:489` | stray-notice marker write failure ignored | No; may notify again | Exception: dedupe telemetry |
| `wrapper/loop.py:542` | draft cleanup unlink failure ignored | No; leftover draft | Exception: cleanup |
| `wrapper/loop.py:557` | draft cleanup unlink failure ignored | No; leftover draft | Exception: cleanup |
| `wrapper/loop.py:566` | draft cleanup unlink failure ignored | No; leftover draft | Exception: cleanup |
| `wrapper/loop.py:619` | draft cleanup unlink failure ignored | No; leftover draft | Exception: cleanup |
| `wrapper/loop.py:1390` | dead-letter move OSError: warn and retry later; if moved, re-raise | Can end current run after a partial move | Exception: preserve partially moved state |
| `wrapper/loop.py:1397` | dead-letter lookup error uses unfinished marker path | No; cautious fallback | Exception: recovery |
| `wrapper/loop.py:1423` | heartbeat write failure ignored in dead-letter wait | No; heartbeat may age | Exception: health |
| `wrapper/loop.py:1453` | draft cleanup unlink failure ignored | No; leftover draft | Exception: cleanup |
| `wrapper/loop.py:1495` | attempt escalation marker write error ignored | No; set-aside later handles persistence | Exception: recovery bookkeeping |
| `wrapper/loop.py:1528` | outage marker write error ignored; in-memory wait continues | No; restart may lose bookkeeping | Exception: durable retry accounting |
| `wrapper/loop.py:1664` | usage-limit record write error substitutes None | May lose persisted limit state | Exception: health/retry state |
| `wrapper/loop.py:1884` | attempt garbage-collection failure ignored | No; old records remain | Exception: maintenance |
| `wrapper/loop.py:2206` | attempt-start persistence error ignored; turn starts | May lose attempt state | Exception: avoid repeat paid work |
| `wrapper/loop.py:2863` | draft cleanup unlink failure ignored | No; leftover draft | Exception: cleanup |

## wrapper/obligations.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/obligations.py:276` | policy read failure produces blocked/unreadable result | Yes; blocked despite possibly busy | Fit; keep policy fail-closed |
| `wrapper/obligations.py:1748` | ledger or epoch-anchor read error raises LedgerUnreadable | Yes; can look like ledger damage | Fit; keep fail-closed until readable |
| `wrapper/obligations.py:1754` | ledger or epoch-anchor read error raises LedgerUnreadable | Yes; can look like ledger damage | Fit; keep fail-closed until readable |
| `wrapper/obligations.py:1781` | checkpoint write failure ignored after primary commit | No; checkpoint remains stale | Exception: already committed |
| `wrapper/obligations.py:1799` | projection-health read error replaced by empty dict | Can discard previous diagnostic state | Exception: diagnostic and recovery state |
| `wrapper/obligations.py:1836` | projection rebuild read/write error records failure | Can look like failed repair | Exception: no rebuild without verified damage |
| `wrapper/obligations.py:2175` | pre-read/refresh error falls back to normal replay | No immediate error | Exception: optimization fallback |
| `wrapper/obligations.py:2189` | pre-read/refresh error falls back to normal replay | No immediate error | Exception: optimization fallback |
| `wrapper/obligations.py:2200` | validated history read error, including timeout, becomes LedgerUnreadable and proof failure | Yes; contention treated as unavailable | Fits; preserve original typed cause |
| `wrapper/obligations.py:2211` | index failure maps LockContention to LedgerContended; others to unreadable | GuardOpenTimeout can look like damage | Fits; typed classification |
| `wrapper/obligations.py:2249` | proof-health file read failure substitutes empty or None | Can lose or obscure health record | Exception: safety/health state |
| `wrapper/obligations.py:2294` | proof-health file read failure substitutes empty or None | Can lose or obscure health record | Exception: safety/health state |
| `wrapper/obligations.py:2312` | proof-health file read failure substitutes empty or None | Can lose or obscure health record | Exception: safety/health state |
| `wrapper/obligations.py:2388` | landed-response replay error returns unavailable | No corruption claim; outcome unknown | Exception: never repeat uncertain send |
| `wrapper/obligations.py:2575` | landed replay error returns unavailable; LockContention separately contended | GuardOpenTimeout becomes generic unavailable | Fits with identical replay identity |
| `wrapper/obligations.py:3280` | captured draft read failure returns None | Can look like missing capture | Fit; keep original draft |
| `wrapper/obligations.py:4742` | executable resolution failure raises dispatch refused | Can look like invalid executable | Exception: executable identity |
| `wrapper/obligations.py:4879` | breaker alert send failure returns False | No; alert delayed | Exception: best-effort notice |
| `wrapper/obligations.py:5079` | intent stat failure means not proven absent | No; conservative refusal | Exception: deduplication |
| `wrapper/obligations.py:5190` | record-copy read OSError ignored after contention branch | May treat unreadability differently from busy | Exception: dedupe safety |
| `wrapper/obligations.py:5209` | position-block recovery read or write error is ignored | No; block remains | Exception: never clear hold without proof |
| `wrapper/obligations.py:5228` | position-block recovery read or write error is ignored | No; block remains | Exception: never clear hold without proof |
| `wrapper/obligations.py:5273` | captured draft cannot be read; retry returns False | Could look like unavailable captured work | Fits with retained identity |
| `wrapper/obligations.py:5281` | copy check error warns answer not sent again | No; explicit uncertainty | Exception: avoid duplicate delivery |
| `wrapper/obligations.py:5523` | proof-health read failure sets health unknown | No; conservative unknown | Exception: health state |
| `wrapper/obligations.py:5739` | draft read error blocks with corruption unproven | No; explicitly does not assert corruption | Fit while preserving blocked state |
| `wrapper/obligations.py:5783` | copy read error assumes copy may exist | No; conservative | Exception: prevent duplicate delivery |
| `wrapper/obligations.py:6461` | landed retention returns indeterminate unavailable after error | GuardOpenTimeout not called contention | Fit with fixed operation identity |
| `wrapper/obligations.py:6509` | landed retention returns indeterminate unavailable after error | GuardOpenTimeout not called contention | Fit with fixed operation identity |
| `wrapper/obligations.py:7124` | cursor advance failure records projection failure | Can count busy as failed projection | Fit; never advance prematurely |
| `wrapper/obligations.py:7155` | finalization treats known contention specially, otherwise blocks projection | GuardOpenTimeout can be treated as damage | Fit; preserve error cause |
| `wrapper/obligations.py:7189` | completion telemetry write error ignored after durable completion | No; work already finished | Exception: telemetry |
| `wrapper/obligations.py:7815` | config lock error produces unknown operator snapshot | No; unavailable | Exception: operator authorization |
| `wrapper/obligations.py:8034` | operator-wait snapshot error returns None | May hide wait status | Exception: diagnostic |
| `wrapper/obligations.py:8056` | question lookup error returns False | Could misread question as not pending | Exception: authorization correctness |
| `wrapper/obligations.py:8203` | delivery status read error returns None | No; unavailable | Exception: diagnostic |
| `wrapper/obligations.py:8953` | proof-health read error reported blocked and unreadable | No proven corruption; blocks | Fit while retaining fail-closed state |

## wrapper/run.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/run.py:490` | runtime path samefile error skips source candidate | Can appear not source | Exception: executable identity |
| `wrapper/run.py:847` | runtime executable path resolution error falls back or skips candidate | Can appear unavailable | Exception: executable identity |
| `wrapper/run.py:868` | runtime executable path resolution error falls back or skips candidate | Can appear unavailable | Exception: executable identity |
| `wrapper/run.py:929` | startup temporary-file creation failure falls back to captured subprocess output | No; alternate capture | Exception: log privacy |
| `wrapper/run.py:3013` | wrapper owner marker read failure returns false | Can appear inactive | Exception: ownership safety |
| `wrapper/run.py:3446` | OSError anywhere in turn event processing is reported as spawn or transport failure | Yes; a state-write failure can look like spawn failure | Exception: completed work and runtime state |
| `wrapper/run.py:4058` | OSError anywhere in turn event processing is reported as spawn or transport failure | Yes; a state-write failure can look like spawn failure | Exception: completed work and runtime state |

## wrapper/session.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/session.py:309` | saved session read error returns None | Can appear no session | Exception: preserve session identity |
| `wrapper/session.py:342` | session backup hardlink error raises publish failure | Could abort session backup | Exception: no overwrite |
| `wrapper/session.py:347` | backup temp unlink failure may try to clear bytes | No; cleanup | Exception: sensitive data cleanup |
| `wrapper/session.py:351` | backup temp clearing error ignored | No; leftover private file | Exception: privacy cleanup |

## wrapper/turn_watchdog.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/turn_watchdog.py:269` | selected host read or process probe error disables watchdog until next check | Can silently disable watchdog | Exception: host identity and diagnostics |

## wrapper/unsent_drafts.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper/unsent_drafts.py:135` | draft discovery state failure returns None | Can hide candidate | Exception: draft preservation |
| `wrapper/unsent_drafts.py:156` | fallback-notice state read failure becomes None | No; fallback continues cautiously | Exception: duplicate notices |
| `wrapper/unsent_drafts.py:162` | notice marker write failure returns False and retries later | No; pending marker | Exception: already-sent notice |
| `wrapper/unsent_drafts.py:240` | draft notice state error returns False | Can obscure delivery state | Exception: preserve stable notice identity |
| `wrapper/unsent_drafts.py:284` | unknown draft notice error returns False | No; pending notice | Exception: notice identity |
| `wrapper/unsent_drafts.py:306` | offer state write/read failure returns False | Can prevent offering saved draft | Fit while retaining draft |
| `wrapper/unsent_drafts.py:401` | finish state error returns None | Can hide disposition | Exception: delivery identity |
| `wrapper/unsent_drafts.py:420` | reconcile state error returns None | No; unknown state | Exception: recovery identity |
| `wrapper/unsent_drafts.py:569` | task eligibility read error returns None | Can look ineligible | Exception: authorization |

## wrapper_logs.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper_logs.py:274` | log stat failure initializes size to zero | Can mismeasure log size | Exception: logging |
| `wrapper_logs.py:334` | tail cursor write error ignored | No; log cursor lost | Exception: logging |
| `wrapper_logs.py:385` | tail cursor read error uses default | Can reread log | Exception: logging |
| `wrapper_logs.py:448` | log stat failure initializes size to zero | Can mismeasure log size | Exception: logging |
| `wrapper_logs.py:588` | log-tail write error disables tail | No; log lost | Exception: diagnostics |
| `wrapper_logs.py:710` | log-generation marker write error ignored | No; marker may stay pending | Exception: logging |

## wrapper_runtime.py

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `wrapper_runtime.py:366` | runtime record stat failure reports invalid/unreadable | Yes; invalid conflates with access | Fit with identity validation |
| `wrapper_runtime.py:394` | runtime record read error reports invalid/malformed | Yes; busy misread as malformed | Fit with identity validation |
| `wrapper_runtime.py:428` | directory fsync error ignored only for unsupported codes, else raises | No; explicit failure | Exception: durability |
| `wrapper_runtime.py:434` | directory fsync error ignored only for unsupported codes, else raises | No; explicit failure | Exception: durability |
| `wrapper_runtime.py:451` | runtime directory create failure raises RuntimeWriteError | Could abort runtime update | Fit after path validation |
| `wrapper_runtime.py:466` | runtime replace/fsync error raises RuntimeWriteError | Could report crash after work | Exception: durable state and identity |
| `wrapper_runtime.py:475` | temporary record cleanup failure ignored | No; leftover temp | Exception: cleanup |

## Clearly outside the file-handler count

| Family | Count | Reason | Locations |
|---|---:|---|---|
| `acceptance.py` | 1 | Git subprocess execution failure | 310 |
| `acceptance_audit.py` | 1 | Git subprocess execution or timeout | 126 |
| `assurance.py` | 1 | external tool subprocess execution | 1479 |
| `assurance.py` | 14 | subprocess execution or timeout | 2222, 2382, 2754, 3356, 3387, 3457, 3476, 3535, 3640, 3749, 3817, 4066, 4088, 4153 |
| `budget.py` | 1 | subprocess stdout pipe | 172 |
| `budget.py` | 1 | subprocess output and status parsing | 191 |
| `checkpoint.py` | 1 | Git subprocess execution or timeout | 542 |
| `cli.py` | 4 | standard output or stderr write/flush | 14292, 14319, 16923, 23208 |
| `cli.py` | 2 | network socket bind failure | 15433, 15525 |
| `cli.py` | 1 | supervisor subprocess start | 15542 |
| `cli.py` | 2 | Git subprocess execution or startup | 3837, 3953 |
| `comprehension/privacy.py` | 2 | Git subprocess execution or timeout | 211, 240 |
| `comprehension/worker.py` | 1 | worker subprocess execution or timeout | 1460 |
| `coordination_stall.py` | 1 | datetime arithmetic | 67 |
| `dev_gate.py` | 4 | subprocess execution or timeout | 2226, 2248, 2917, 4932 |
| `dev_gate_experiment.py` | 1 | recorder subprocess execution or timeout | 279 |
| `doctor.py` | 1 | scheduled-task subprocess query and parsing | 1274 |
| `doctor.py` | 1 | Codex subprocess execution or timeout | 3184 |
| `ephemeral.py` | 1 | path string shape validation, no file read | 641 |
| `git_index_safety.py` | 1 | Git subprocess execution | 79 |
| `janitor.py` | 1 | Git subprocess execution failure | 1559 |
| `knowledge_pack.py` | 1 | Git subprocess execution or timeout | 309 |
| `lanes.py` | 1 | Windows API loading or binding, not file operation | 1552 |
| `lifecycle_lock.py` | 6 | process liveness via os.kill, not a held file | 286, 288, 313, 325, 327, 380 |
| `ovh_gateway_front.py` | 3 | network socket or HTTP stream | 354, 632, 692 |
| `ovh_gateway_service.py` | 6 | library loading, socket, process or network probe | 501, 554, 572, 656, 1562, 1765 |
| `powershell_host.py` | 4 | process/job or Windows registry operation | 490, 606, 648, 658 |
| `store.py` | 1 | docstring example, not a handler | 520 |
| `store.py` | 4 | process liveness via os.kill, no file access | 10274, 10276, 10363, 10365 |
| `store.py` | 1 | datetime arithmetic, not file access | 7257 |
| `supervisor.py` | 1 | PowerShell subprocess startup or timeout | 574 |
| `supervisor.py` | 1 | datetime conversion, not file I/O | 2934 |
| `supervisor.py` | 1 | subprocess execution or timeout | 16038 |
| `work_board_facts.py` | 1 | Git subprocess execution or timeout | 150 |
| `worktree_release.py` | 1 | Git subprocess execution or timeout | 59 |
| `wrapper/loop.py` | 2 | stderr write, not a held store file | 1416, 1439 |
| `wrapper/run.py` | 1 | runtime identity subprocess execution | 509 |
| `wrapper/run.py` | 4 | child process pipe teardown/read | 714, 726, 765, 2429 |
| `wrapper/run.py` | 3 | child process start or stream transport | 1028, 1091, 1103 |
| `wrapper/run.py` | 1 | standard error diagnostic | 3476 |
| `wrapper/turn_watchdog.py` | 4 | process snapshot, subprocess, or signal | 212, 221, 343, 356 |
| `wrapper/usage_park.py` | 1 | datetime timestamp conversion | 437 |
| `wrapper_logs.py` | 3 | console or stream output | 563, 573, 823 |
| `wrapper_logs.py` | 1 | signal handler registration | 947 |
| `skills/devkit/_shared/references/secure-coding.md` | 1 | Markdown example, not runtime code | 278 |

## Remaining matching Python lines

These are unclassified, not ruled out. The lists preserve the exact file and line numbers for continuation.


**Count:** 682 starting matches; 682 classified = 586 file-relevant rows + 96 not runtime file handlers; 0 matching Python lines remain unclassified. Classified and unclassified add to 682. This count does not measure coverage of handlers and operations absent from the original search.

**Next check:** classify every remaining matching line, then independently search reordered exception tuples, broad handlers, context-manager cleanup and unhandled opens/renames/unlinks. Trace callers, no-replace publication and post-paid-work recovery; use real held handles and real permission denials in isolated stores before adopting the proposal.

## Additional handlers missed by the original search

A syntax-aware search found 104 more Python `except` handlers whose exception names occur later in a tuple or on a later line. 104 are classified below; the other 0 have not been reviewed. These are outside the 682-match accounting above.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `acceptance.py:772` | artifact comparison error recorded as missing evidence | Can look missing | Exception: acceptance safety |
| `acceptance_audit.py:208` | unreadable close history fails audit with recovery advice | Can advise repair of a held file | Exception: audit integrity |
| `acceptance_history.py:43` | close or retained evidence failure recorded in errors | No; records error | Exception: audit integrity |
| `acceptance_live.py:70` | staged evidence read error returns unavailable hold or scan failure | No; unavailable | Exception: acceptance safety |
| `acceptance_live.py:84` | staged evidence read error returns unavailable hold or scan failure | No; unavailable | Exception: acceptance safety |
| `acceptance_preflight.py:94` | staged evidence read failure returns unavailable or integrity hold | Can conflate read failure with invalid evidence | Exception: acceptance safety |
| `assurance.py:2442` | source read error recorded as syntax finding | Yes; busy read looks like syntax error | Exception: diagnostics |
| `checkpoint.py:145` | stdin descriptor failure falls back to direct read | No; fallback | Not applicable: stdin |
| `cli.py:507` | stderr/stdout error is ignored or uses conservative stream fallback | No; diagnostic output | Not applicable: console |
| `cli.py:732` | knowledge pack load error printed and pack skipped | No; explicit load failure | Exception: diagnostics |
| `cli.py:1329` | JSON file read error returns None or skips file | Can appear absent | Exception: state identity |
| `cli.py:1575` | message scan failure returns fail-safe or empty results | Can hide messages | Exception: history safety |
| `cli.py:1896` | configuration read failure prints error and exits | Could stop command | Fit with caller deadline |
| `cli.py:1973` | message scan failure returns fail-safe or empty results | Can hide messages | Exception: history safety |
| `cli.py:4963` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5001` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5246` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5286` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5288` | acceptance I/O error reported as invalid input | Yes; busy can look invalid | Exception: acceptance safety |
| `cli.py:5375` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5393` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5430` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5445` | close file read error substitutes malformed close stub | Yes; held close can appear malformed | Exception: fail-closed close |
| `cli.py:5554` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:5595` | close transaction timeout reported as close conflict | Busy can be called conflict | Exception: transaction and saved work |
| `cli.py:7520` | delivery path resolution failure treats path as not belonging | No; conservative | Exception: path identity |
| `cli.py:10082` | knowledge pack import/export I/O error prints error and exits | Could stop command | Exception: partial export |
| `cli.py:12501` | JSON file read error returns None or skips file | Can appear absent | Exception: state identity |
| `cli.py:12946` | stderr/stdout error is ignored or uses conservative stream fallback | No; diagnostic output | Not applicable: console |
| `cli.py:12992` | stderr/stdout error is ignored or uses conservative stream fallback | No; diagnostic output | Not applicable: console |
| `cli.py:13012` | stderr/stdout error is ignored or uses conservative stream fallback | No; diagnostic output | Not applicable: console |
| `cli.py:13080` | stderr/stdout error is ignored or uses conservative stream fallback | No; diagnostic output | Not applicable: console |
| `cli.py:14240` | gateway command I/O error prints failure | Could stop command | Exception: partial lifecycle operation |
| `cli.py:14784` | release inventory error triggers fence refusal | No; conservative | Exception: fence safety |
| `cli.py:15282` | signing key read error substitutes no key | Can appear missing | Exception: signing safety |
| `cli.py:17710` | gateway status read error substitutes not ready | No; unavailable | Exception: gateway state |
| `cli.py:18715` | signing key read error reports signature check failure | Yes; access can look signature-related | Exception: signing safety |
| `cli.py:19288` | JSON file read error returns None or skips file | Can appear absent | Exception: state identity |
| `cli.py:19662` | launch archive/state update failure reported to caller | Could stop after partial state | Exception: durable lifecycle state |
| `cli.py:20214` | preflight evidence write error appends unavailable detail | No; explicit unavailable | Exception: evidence integrity |
| `cli.py:23135` | stderr/stdout error is ignored or uses conservative stream fallback | No; diagnostic output | Not applicable: console |
| `cli.py:23154` | top-level command I/O error prints error and exits 2 | Could stop command | Exception: operation-specific effects |
| `close.py:1022` | signoff policy read error becomes unreadable/corrupt | Yes; held file can look corrupt | Exception: policy must stay fail-closed |
| `close.py:1077` | definition-of-done policy read error becomes unreadable/corrupt | Yes; held file can look corrupt | Exception: policy must stay fail-closed |
| `close.py:1706` | close record read error raises unreadable/corrupt | Yes; held file can look corrupt | Exception: retain close record |
| `comprehension/worker.py:620` | input path/read failure skips item | Can hide input | Exception: discovery completeness |
| `dev_gate.py:4391` | gate artifact I/O error stops execution safely | No; explicit stop | Exception: gate evidence |
| `dev_gate_experiment.py:243` | installed candidate metadata read error blocks identity | No; unavailable | Exception: source identity |
| `dev_gate_trial.py:224` | trial output or execution error reports BLOCK | Could be file access or process failure | Exception: trial evidence |
| `doctor.py:169` | store or supervisor mode read error reports diagnostic error | No; explicit error | Exception: diagnostics |
| `doctor.py:1451` | supervisor config read error substitutes empty config or skips check | Can hide config | Exception: diagnostics |
| `doctor.py:2418` | parent store config read error marks unreadable | No; explicit unreadable | Exception: diagnostics |
| `doctor.py:2466` | store or supervisor mode read error reports diagnostic error | No; explicit error | Exception: diagnostics |
| `doctor.py:3238` | supervisor config read error substitutes empty config or skips check | Can hide config | Exception: diagnostics |
| `doctor.py:3256` | store or supervisor mode read error reports diagnostic error | No; explicit error | Exception: diagnostics |
| `gates.py:79` | gate state read error reports could not read | No; explicit error | Exception: gate safety |
| `intents.py:227` | config read error substitutes empty config | Can appear no config | Exception: authorization |
| `lanes.py:1207` | lanes state read error raises unreadable/corrupt | Yes; held file can look corrupt | Exception: lane ownership |
| `ovh_gateway_front.py:569` | HTTP stream failure marks uncertain or suppresses response error | No; transport | Not applicable: network |
| `ovh_gateway_front.py:575` | HTTP stream failure marks uncertain or suppresses response error | No; transport | Not applicable: network |
| `ovh_gateway_front.py:583` | HTTP stream failure marks uncertain or suppresses response error | No; transport | Not applicable: network |
| `ovh_gateway_front.py:591` | HTTP stream failure marks uncertain or suppresses response error | No; transport | Not applicable: network |
| `ovh_gateway_service.py:2212` | scheduled-task query failure reports task_query_failed | No; diagnostic | Not applicable: process |
| `signing.py:307` | path resolution failure returns false | No; conservative boundary | Exception: security |
| `store.py:1887` | config read failure substitutes None | Can appear no config | Exception: config safety |
| `store.py:4387` | config read failure substitutes None | Can appear no config | Exception: config safety |
| `store.py:4400` | config read failure substitutes None | Can appear no config | Exception: config safety |
| `store.py:5661` | config read failure raises or uses empty roster depending on strict mode | Can appear missing configuration | Exception: message validation |
| `store.py:5677` | signing key read error raises or substitutes no key | Can appear missing key | Exception: signature safety |
| `store.py:6731` | config read failure raises or uses empty roster depending on strict mode | Can appear missing configuration | Exception: message validation |
| `store.py:6887` | config read failure raises or uses empty roster depending on strict mode | Can appear missing configuration | Exception: message validation |
| `store.py:6901` | signing key read error raises or substitutes no key | Can appear missing key | Exception: signature safety |
| `store.py:7584` | await directory read error returns partial records/problems | Can hide waits | Exception: observability |
| `store.py:7649` | marker delete or update error returns false or is ignored | May leave marker | Exception: ownership and cleanup |
| `store.py:7805` | marker delete or update error returns false or is ignored | May leave marker | Exception: ownership and cleanup |
| `store.py:8149` | marker delete or update error returns false or is ignored | May leave marker | Exception: ownership and cleanup |
| `store.py:8771` | state JSON read error returns None | Can appear absent | Exception: state identity |
| `store.py:9107` | state JSON read error returns None | Can appear absent | Exception: state identity |
| `store.py:9391` | state JSON read error returns None | Can appear absent | Exception: state identity |
| `store.py:9864` | marker delete or update error returns false or is ignored | May leave marker | Exception: ownership and cleanup |
| `store.py:9879` | marker delete or update error returns false or is ignored | May leave marker | Exception: ownership and cleanup |
| `supervisor.py:5351` | script pin/source read error records or reports unavailable | Can appear invalid or missing | Exception: executable identity |
| `supervisor.py:5927` | script pin/source read error records or reports unavailable | Can appear invalid or missing | Exception: executable identity |
| `supervisor.py:8738` | evidence scan error marks completion malformed and holds | Yes; read failure looks malformed | Exception: completion safety |
| `supervisor.py:11053` | pending launch/archive read error returns false | Can appear mismatch | Exception: launch identity |
| `supervisor.py:11101` | process evidence validation error skips candidate | Can appear no process evidence | Exception: lifecycle safety |
| `supervisor.py:15881` | script pin/source read error records or reports unavailable | Can appear invalid or missing | Exception: executable identity |
| `supervisor.py:16244` | config or hook settings read error marks unreadable | No; explicit unavailable | Exception: diagnostic |
| `supervisor.py:16517` | config or hook settings read error marks unreadable | No; explicit unavailable | Exception: diagnostic |
| `supervisor.py:16567` | config or hook settings read error marks unreadable | No; explicit unavailable | Exception: diagnostic |
| `turn_events.py:337` | event path string validation error returns false | No; validation | Not applicable: string validation |
| `worktree_release.py:383` | activity record read failure refuses release | No; explicit unreadable | Exception: release safety |
| `worktree_release.py:1043` | release operation error prints FAILED | Could stop release | Exception: partial release state |
| `wrapper/obligations.py:5559` | blocked-write failure records disposition block; LockContention caught separately | GuardOpenTimeout can look like a persistent block | Fit after preserving typed busy cause |
| `wrapper/obligations.py:5586` | failed-delivery exception saved and replayed once | Busy can enter general failure path | Exception: exact-head and dedupe |
| `wrapper/obligations.py:5590` | replay error checks known contention else records blocked disposition | GuardOpenTimeout can look like disposition failure | Fit after preserving typed busy cause |
| `wrapper/obligations.py:5606` | terminal replay finalization error returns replayed resolution | Can hide unfinished finalization | Exception: no premature cursor advance |
| `wrapper/obligations.py:5621` | second failed-delivery attempt captures exception and tests contention | GuardOpenTimeout can become blocked failure | Fit after preserving typed busy cause |
| `wrapper/obligations.py:8173` | delivery-status ledger read failure returns None | Can appear no delivery status | Exception: diagnostics |
| `wrapper/obligations.py:8327` | broadcast-status ledger read failure returns None | Can appear no broadcast status | Exception: diagnostics |
| `wrapper/run.py:3222` | gateway capability error becomes child capability unavailable | Can look like configuration failure | Exception: financial and launch safety |
| `wrapper/session.py:548` | session read failure ignored and new state created | Yes; held session can appear corrupt or absent | Exception: session continuity |
| `wrapper/usage_park.py:752` | timestamp conversion failure returns None | No; conversion | Not applicable: datetime |
| `wrapper_logs.py:261` | stream descriptor inspection failure falls back to non-OS stream | No; stream handling | Not applicable: console |

**Additional handlers still unclassified (0):**


The 682-match zero remaining is limited to that original search. The 0 additional unclassified handlers, broad exception handlers, `LockContention` catches, and unhandled file operations still require review; this document is not a complete source-wide call-site inventory.

## Explicit `LockContention` catch sites outside the original search

These 28 text-matched catch sites are in addition to both prior handler counts. A different timeout type is not automatically contention.

| Location | Behavior now | Held guard outcome | Proposed rule |
|---|---|---|---|
| `cli.py:3107` | rescind catches contention and reports already-delivered and missed recipients; first failure raises | GuardOpenTimeout skips partial-send wording | Exception: partial publication |
| `cli.py:16410` | config-blocked hold catches contention, exits startup busy | GuardOpenTimeout escapes this handler | Fit before work |
| `cli.py:16799` | lead startup catches both contention and guard-open timeout; attempts cleanup and exits startup busy | No; both named busy | Exception: possible saved lease |
| `cli.py:16852` | heartbeat lease renewal contention is deferred | GuardOpenTimeout escapes renewal handler | Exception: lease expiry |
| `cli.py:16862` | pre-commit renewal contention gets one more try after 0.05 s | GuardOpenTimeout escapes handler | Exception: no cursor advance without lease |
| `cli.py:17000` | lead turn renewal retries contention with 0.05 s delay, health and heartbeat | GuardOpenTimeout escapes handler | Exception: run/lease deadline |
| `cli.py:17081` | cadence skips run on contention | GuardOpenTimeout escapes handler | Exception: cadence lease |
| `cli.py:17327` | stand-down release contention reported contended | GuardOpenTimeout reaches release-failed branch | Exception: handover already saved |
| `cli.py:17803` | config-hold clearing contention exits startup busy | GuardOpenTimeout escapes handler | Fit before work |
| `cli.py:20120` | end catches contention and reports delivered/missed recipients after partial send | GuardOpenTimeout skips partial-send wording | Exception: partial publication |
| `intents.py:1137` | bus intent send propagates contention, preserving partial-publication detail | GuardOpenTimeout misses this branch | Exception: partial publication |
| `store.py:633` | completed-turn marker is not written on LockContention; other exceptions trigger mark | GuardOpenTimeout follows other-exception path | Exception: progress accounting |
| `store.py:2923` | patient send retries LockContention up to six windows; two quiet, normally 20 s | GuardOpenTimeout bypasses retry | Fit with caller deadline |
| `store.py:2952` | heartbeat callback LockContention ignored and wait continues | Other callback errors stop the wait | Exception: lease ownership |
| `store.py:4813` | message publication contention adds nothing-sent notice and rethrows | GuardOpenTimeout bypasses notice | Exception: check whether publication landed |
| `work_board_facts.py:229` | zero-wait verification lock contention reports another verification in progress | GuardOpenTimeout bypasses wording | Exception: intentionally nonblocking |
| `wrapper/loop.py:582` | draft send rethrows LockContention for same-nonce retry | Other exceptions map to publication failure | Exception: stable operation identity |
| `wrapper/loop.py:1133` | long-running wrapper retries same step with heartbeat and 0.5 s backoff | GuardOpenTimeout escapes | Fit only on retry-safe step |
| `wrapper/loop.py:1153` | heartbeat LockContention while waiting ignored until next beat | GuardOpenTimeout escapes | Exception: lease ownership |
| `wrapper/loop.py:3215` | one-shot admission catches LockContention and waits within run bounds | GuardOpenTimeout escapes | Fit with shared run deadline |
| `wrapper/loop.py:3504` | one-shot no-admission authorization catches LockContention and waits | GuardOpenTimeout escapes | Fit with shared run deadline |
| `wrapper/obligations.py:2573` | landed-response replay returns contended result | GuardOpenTimeout becomes replay unavailable | Exception: never duplicate landed work |
| `wrapper/obligations.py:5188` | busy ledger propagates for later retry | GuardOpenTimeout caught as ordinary OSError later | Exception: preserve proof |
| `wrapper/obligations.py:5207` | busy cursor/health lock propagates | GuardOpenTimeout follows OSError path | Exception: preserve cursor hold |
| `wrapper/obligations.py:5226` | busy cursor-block update propagates | GuardOpenTimeout follows OSError path | Exception: preserve cursor hold |
| `wrapper/obligations.py:5555` | busy block write returns unpersisted contended state | GuardOpenTimeout follows generic blocked branch | Exception: disposition safety |
| `wrapper/obligations.py:6459` | landed retention contention returns indeterminate contended | GuardOpenTimeout becomes generic unavailable | Exception: preserve landed work |
| `wrapper/obligations.py:6507` | no-admission retention contention returns indeterminate contended | GuardOpenTimeout becomes generic unavailable | Exception: preserve landed work |

These 28 sites do not exhaust broad catches or unhandled operations. Other lock-related type checks and differently spelled catches still need a separate audit.

## #1332 one-shot call sites outside the handler search

These are call locations, not more classified handlers. Callees can translate some failures into blocked or indeterminate results. Unless named below, the call has no local `LockContention` catch; the actual outcome depends on that callee and the caller. The regular acquisition attempt defaults to 10 s, capped by an explicit caller deadline. No runtime failure injection was performed.

| Location | Call and present behavior | Rule and caution |
|---|---|---|
| `wrapper/loop.py:3120` | `settle_retry_exhaustion`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3135` | `retain_landed_response`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3142` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3214` | `admit_or_finalize`: known LockContention is caught and waited for within one-shot run bounds; GuardOpenTimeout is not caught there | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3224` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3231` | `mark_satisfied`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3266` | `record_retry_barrier`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3272` | `resolve`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3300` | `retry_captured_operation`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3301` | `mark_captured_operation_succeeded`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3303` | `complete_retry_barrier`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3305` | `resolve`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3307` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3310` | `mark_satisfied`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3326` | `next_dispatch_purpose`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3329` | `fail_delivery_or_block`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3348` | `reserve_dispatch`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3354` | `dispatch_record`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit only after checking exact side effects and identity |
| `wrapper/loop.py:3366` | `resolve`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3373` | `mark_dispatch_result`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3381` | `resolve`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3388` | `mark_unsatisfied_attempt`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3393` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3396` | `mark_satisfied`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3418` | `fail_delivery_or_block`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3445` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3500` | `authorize_no_admission_drive`: known LockContention is caught and waited for within one-shot run bounds; GuardOpenTimeout is not caught there | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3510` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3603` | `record_no_admission_success`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |
| `wrapper/loop.py:3612` | `finalize`: callee may return a blocked/indeterminate result or propagate an I/O/timeout error; no local LockContention catch established | Fit with shared deadline; do not repeat model work or advance cursor before durable outcome |

## Selected broad exception handlers

A search found 384 Python lines containing `except Exception`. These entries cover the store, wrapper loop and reply transport families; the remainder have not been reviewed. Their enclosing blocks can include file access, so retry requires checking the actual failing operation.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `store.py:2954` | wait callback exception rethrows original contention | Can hide a distinct guard or lease failure | Exception: preserve lease safety |
| `store.py:4719` | history callback exception rethrows when no callback; otherwise caller handles callback failure | May obscure file failure | Exception: source/history identity |
| `store.py:5113` | terminal-await cleanup after publication ignores errors | No; cleanup deferred | Exception: publication already landed |
| `store.py:5130` | post-publication waiting-on check error warns | No; explicit warning | Exception: publication already landed |
| `store.py:5452` | operator answer validation error returns send failure | Can look like rejection | Exception: answer identity |
| `store.py:5502` | operator answer failure handles saved release specially, otherwise returns error | Could misclassify busy | Exception: publication already landed |
| `store.py:7427` | waiting-owner lookup error returns None | Can hide owner | Exception: diagnostics |
| `store.py:7855` | usage-limit park view error returns None | Can hide park | Exception: diagnostics |
| `store.py:8030` | park view error returns None | Can hide park | Exception: diagnostics |
| `store.py:8536` | waiting cleanup error returns False | No; cleanup remains | Exception: token identity |
| `store.py:9029` | fresh-request read error substitutes None | Can hide request | Exception: control state |
| `wrapper/loop.py:418` | reply-refusal notice send failure suppressed | No; notice may be lost | Exception: notification |
| `wrapper/loop.py:457` | stray-draft notice send failure returns False | No; notice can retry | Exception: notification identity |
| `wrapper/loop.py:477` | stray-draft listing error returns empty | Can hide draft | Exception: diagnostics |
| `wrapper/loop.py:584` | draft publish non-contention exception becomes publish-failed | GuardOpenTimeout can skip retry | Exception: publication nonce |
| `wrapper/loop.py:589` | retry abort is rethrown | No; caller sees error | Exception: publication nonce |
| `wrapper/loop.py:621` | draft-delivery error normally suppressed except retry abort | Can hide file failure | Exception: preserve draft |
| `wrapper/loop.py:1086` | disposition observer error ignored | No; telemetry lost | Exception: observer |
| `wrapper/loop.py:1138` | busy health callback error ignored | No; health may be stale | Exception: telemetry |
| `wrapper/loop.py:1149` | busy diagnostic callback error ignored | No; diagnostic may be lost | Exception: telemetry |
| `wrapper/loop.py:1164` | idle health callback error ignored | No; health may be stale | Exception: telemetry |
| `wrapper/loop.py:1195` | stranded-lock cleanup error ignored | No; cleanup deferred | Exception: ownership safety |
| `wrapper/loop.py:1280` | landed-work telemetry error ignored after durable progress | No; saved work stays | Exception: no repeat |
| `wrapper/loop.py:1302` | capacity refresh error ignored | No; optional view missing | Exception: diagnostics |
| `wrapper/loop.py:1408` | dead-letter health callback error ignored | No; health may be stale | Exception: telemetry |
| `wrapper/loop.py:1472` | escalation notice failure suppressed | No; notice may not be sent | Exception: notification |
| `wrapper/loop.py:1491` | escalation callback failure marks unrouted | No; retries later | Exception: notification |
| `wrapper/loop.py:1540` | usage-limit park cleanup error ignored | Can leave old park | Exception: control state |
| `wrapper/loop.py:1566` | usage marker write error ignored | Can hide park | Exception: control state |
| `wrapper/loop.py:1604` | usage escalation callback error marks unrouted | No; may retry notice | Exception: notification |
| `wrapper/loop.py:1633` | provider-wait health callback error ignored | No; health may be stale | Exception: telemetry |
| `wrapper/loop.py:1733` | config-blocked health callback error ignored | No; health may be stale | Exception: telemetry |
| `wrapper/loop.py:1781` | gateway-held escalation error ignored | No; notice may be lost | Exception: notification |
| `wrapper/loop.py:1822` | stand-down classification error returns false | Can postpone stand-down | Exception: control state |
| `wrapper/loop.py:1832` | stand-down acknowledgement error returns false | Can postpone stand-down | Exception: control state |
| `wrapper/loop.py:3161` | one-shot landed-work telemetry error ignored after durable progress | No; saved work stays | Exception: no repeat |
| `reply_transport.py:224` | message history read error cannot prove reply already landed | Can allow duplicate rather than lose reply | Exception: operation identity |
| `reply_transport.py:261` | canonical-reply lookup error returns None | Can appear no reply | Exception: operation identity |
| `reply_transport.py:577` | draft publish catches all errors except nonce-backed LockContention and records refused reason | GuardOpenTimeout may produce refused draft | Exception: same nonce and durable draft |

Other matched lines in these files include diagnostic stderr, process liveness or a docstring; they are not claimed as file handlers here. The broad-search count is a text count and includes non-code matches.

## Additional broad catches in selected families

These are further `except Exception` sites in CLI, supervisor, turn events and wrapper execution. Their enclosing blocks may include file operations; actual failure causes were not injected. The 384-line broad text search also contains non-file and documentation matches and is not fully classified.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `cli.py:493` | lead-owner lookup failure returns no guard | Can let a busy lease read look unowned | Exception: ownership safety |
| `cli.py:918` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:1146` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:1402` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:1780` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:1831` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:2483` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:2653` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:3048` | status or advisory read/write error is suppressed, warned or returned unavailable | Can omit status or warning | Exception: diagnostics |
| `cli.py:1654` | compaction floor derivation failure makes floor fail-safe | No; conservative retention | Exception: retention safety |
| `cli.py:1661` | compaction floor derivation failure makes floor fail-safe | No; conservative retention | Exception: retention safety |
| `cli.py:1885` | automatic compaction error warns and wait continues | No; warns failed cleanup | Exception: maintenance |
| `cli.py:3190` | epoch or history read failure becomes unreadable/unknown for epoch checks | No; fail-closed | Exception: epoch safety |
| `cli.py:3204` | epoch or history read failure becomes unreadable/unknown for epoch checks | No; fail-closed | Exception: epoch safety |
| `cli.py:3393` | escalation failure prints original and escalation error | No; explicit failure | Exception: partial send |
| `cli.py:4632` | knowledge log read failure substitutes empty events/views | Can hide evidence | Exception: close policy |
| `cli.py:6692` | launch marker read failure substitutes None | Can appear absent | Exception: launch identity |
| `cli.py:6862` | launch/workspace scan failure returns unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:6924` | launch/workspace scan failure returns unknown | No; explicit unknown | Exception: checkout safety |
| `cli.py:7229` | revision resolution failure raises LaneError | Could look like invalid revision | Exception: identity |
| `cli.py:9676` | message scan failure marks target unresolvable | No; conservative | Exception: message identity |
| `cli.py:10964` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:10970` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:10977` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:10982` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11032` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11041` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11048` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11058` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11066` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11071` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:11081` | attention source read failure emits source error item | No; explicit source error | Exception: diagnostics |
| `cli.py:10990` | config or restart-marker read failure uses None | Can hide detail | Exception: hold safety |
| `cli.py:10994` | config or restart-marker read failure uses None | Can hide detail | Exception: hold safety |
| `cli.py:11000` | config or restart-marker read failure uses None | Can hide detail | Exception: hold safety |
| `cli.py:11930` | drift history scan failure prints advisory unavailable | No; explicit advisory | Exception: diagnostics |
| `cli.py:12155` | broadcast or release send failure records partial batch failure | No; partial send reported | Exception: no duplicate publication |
| `cli.py:12362` | broadcast or release send failure records partial batch failure | No; partial send reported | Exception: no duplicate publication |
| `cli.py:15647` | broadcast or release send failure records partial batch failure | No; partial send reported | Exception: no duplicate publication |
| `cli.py:13232` | waiting marker read failure returns false | Can hide supersession | Exception: wait state |
| `cli.py:14288` | gateway receipt/report read failure returns unavailable | No; explicit unavailable | Exception: financial state |
| `cli.py:14315` | gateway receipt/report read failure returns unavailable | No; explicit unavailable | Exception: financial state |
| `cli.py:14491` | supervisor config read failure returns unknown | No; explicit unknown | Exception: executable identity |
| `cli.py:15721` | heartbeat hook failure suppressed | No; heartbeat may be absent | Exception: telemetry |
| `cli.py:16044` | supervisor state read failure assumes not blocked | Can hide blocked state | Exception: process safety |
| `supervisor.py:451` | atomic write failure cleans temporary file and rethrows | Could abort state update | Exception: transaction |
| `supervisor.py:1397` | availability/event/barrier write error ignored | Can hide diagnostics | Exception: telemetry |
| `supervisor.py:1627` | availability/event/barrier write error ignored | Can hide diagnostics | Exception: telemetry |
| `supervisor.py:1710` | availability/event/barrier write error ignored | Can hide diagnostics | Exception: telemetry |
| `supervisor.py:1740` | availability/event/barrier write error ignored | Can hide diagnostics | Exception: telemetry |
| `supervisor.py:1901` | availability/event/barrier write error ignored | Can hide diagnostics | Exception: telemetry |
| `supervisor.py:2409` | status config/state read error uses empty or unavailable result | Can hide status | Exception: diagnostics |
| `supervisor.py:2413` | status config/state read error uses empty or unavailable result | Can hide status | Exception: diagnostics |
| `supervisor.py:2420` | status config/state read error uses empty or unavailable result | Can hide status | Exception: diagnostics |
| `supervisor.py:6082` | review request read error supplies no record | Can appear absent | Exception: launch safety |
| `supervisor.py:11509` | session factory failure records launch refusal | Could be file error | Exception: launch identity |
| `supervisor.py:11724` | launch send failure enters retirement cleanup | Can misread busy as failed launch | Exception: partial publication |
| `supervisor.py:15968` | temporary artifact write error deletes temp and raises | Could abort artifact update | Exception: partial write |
| `turn_events.py:926` | journal thread error latches writer error | No; journal disabled | Exception: telemetry |
| `turn_events.py:971` | journal registration error records fault and start-failed | Can look like start failure | Exception: telemetry |
| `turn_events.py:1059` | journal write/sync/open/close failure records fault and may abandon segment | No; journal failure reported | Exception: telemetry |
| `turn_events.py:1098` | journal write/sync/open/close failure records fault and may abandon segment | No; journal failure reported | Exception: telemetry |
| `turn_events.py:1128` | journal write/sync/open/close failure records fault and may abandon segment | No; journal failure reported | Exception: telemetry |
| `turn_events.py:1174` | journal write/sync/open/close failure records fault and may abandon segment | No; journal failure reported | Exception: telemetry |
| `turn_events.py:1250` | journal write/sync/open/close failure records fault and may abandon segment | No; journal failure reported | Exception: telemetry |
| `turn_events.py:1216` | journal segment cleanup error records fault or is ignored | No; old segment remains | Exception: cleanup |
| `turn_events.py:1339` | journal segment cleanup error records fault or is ignored | No; old segment remains | Exception: cleanup |
| `turn_events.py:1321` | journal status file write failure records status fault | No; status may be unavailable | Exception: telemetry |
| `turn_events.py:1427` | journal path check/resolution error returns false or unavailable | Can appear journal absent | Exception: diagnostics |
| `turn_events.py:1539` | journal path check/resolution error returns false or unavailable | Can appear journal absent | Exception: diagnostics |
| `wrapper/run.py:2067` | process identity proof recording failure ignored | No; proof remains absent | Exception: process identity |
| `wrapper/run.py:2301` | process exit callback failure ignored | No; state callback may be lost | Exception: process state |
| `wrapper/run.py:2456` | process exit callback failure ignored | No; state callback may be lost | Exception: process state |
| `wrapper/run.py:2722` | session persistence error returns false | Can hide unsaved session | Exception: session continuity |
| `wrapper/run.py:2975` | fresh-session request failure records pending and retries later | No; pending explicitly retained | Exception: session continuity |
| `wrapper/run.py:3131` | continuity-loss notice send failure suppressed | No; notice may be lost | Exception: notification |
| `wrapper/run.py:3330` | post-spawn lesson telemetry error recorded | No; telemetry failure | Exception: telemetry |
| `wrapper/run.py:3501` | journal emission error ignored | No; journal entry missing | Exception: telemetry |
| `wrapper/run.py:3542` | journal emission error ignored | No; journal entry missing | Exception: telemetry |
| `wrapper/run.py:3626` | advisory rejoin/lead/relay read failure returns None | Can hide advisory | Exception: diagnostics |
| `wrapper/run.py:3639` | advisory rejoin/lead/relay read failure returns None | Can hide advisory | Exception: diagnostics |
| `wrapper/run.py:3647` | advisory rejoin/lead/relay read failure returns None | Can hide advisory | Exception: diagnostics |


## Further broad catches in dashboard, diagnostics and gateway

The dashboard and diagnostic readers often intentionally degrade; transaction handlers roll back and propagate. These are source-level classifications and do not establish a specific held-handle outcome.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `web.py:510` | status actor, verdict or lead-loop read failure returns empty or None | Can hide status | Exception: diagnostics |
| `web.py:1649` | status actor, verdict or lead-loop read failure returns empty or None | Can hide status | Exception: diagnostics |
| `web.py:1891` | status actor, verdict or lead-loop read failure returns empty or None | Can hide status | Exception: diagnostics |
| `web.py:1962` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:2050` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:2428` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:2589` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:3300` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:3622` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:3899` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:4002` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:4281` | route source read failure returns degraded/unavailable response; scan-bound busy may rethrow | Can look unavailable rather than busy | Exception: read-only API semantics |
| `web.py:2855` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2865` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2871` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2886` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2944` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2951` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2959` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2968` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2985` | attention source read failure records source error, with scan-bound busy rethrown where specified | No; explicit source error | Exception: diagnostics |
| `web.py:2898` | supervisor/config/restart-marker read failure substitutes None | Can hide status detail | Exception: hold safety |
| `web.py:2902` | supervisor/config/restart-marker read failure substitutes None | Can hide status detail | Exception: hold safety |
| `web.py:2908` | supervisor/config/restart-marker read failure substitutes None | Can hide status detail | Exception: hold safety |
| `web.py:3115` | liaison lookup failure returns no liaison, sometimes with degraded detail | Can appear no liaison | Exception: diagnostics |
| `web.py:3709` | liaison lookup failure returns no liaison, sometimes with degraded detail | Can appear no liaison | Exception: diagnostics |
| `web.py:3266` | agent-state scan failure returns empty/degraded list unless scan-bound busy | Can hide agent state | Exception: diagnostics |
| `web.py:3784` | agent-state scan failure returns empty/degraded list unless scan-bound busy | Can hide agent state | Exception: diagnostics |
| `web.py:3879` | onboarding read failure adds degraded detail | No; explicit degraded | Exception: diagnostics |
| `web.py:4491` | HTTP handler failure becomes sanitized response unless client disconnected | Could look like server failure | Exception: network response and possible prior writes |
| `doctor.py:745` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1372` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1620` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1670` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1695` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1723` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1803` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1915` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:2574` | source read failure returns diagnostic warning or unavailable | No; explicit diagnostic | Exception: diagnostics |
| `doctor.py:1435` | config or history read failure skips check | Can hide check | Exception: diagnostics |
| `doctor.py:1512` | config or history read failure skips check | Can hide check | Exception: diagnostics |
| `doctor.py:1562` | config or history read failure skips check | Can hide check | Exception: diagnostics |
| `doctor.py:3420` | config or history read failure skips check | Can hide check | Exception: diagnostics |
| `doctor.py:3482` | config or history read failure skips check | Can hide check | Exception: diagnostics |
| `doctor.py:1465` | thread count derivation failure returns zero | Can appear no threads | Exception: diagnostics |
| `doctor.py:1583` | per-agent state read failure skips agent | Can hide agent status | Exception: diagnostics |
| `doctor.py:2872` | per-agent state read failure skips agent | Can hide agent status | Exception: diagnostics |
| `doctor.py:3450` | per-agent state read failure skips agent | Can hide agent status | Exception: diagnostics |
| `doctor.py:1778` | resolved-awareness failure returns existing items | Can include already resolved item | Exception: diagnostics |
| `doctor.py:1812` | dead-letter or usage-notice read failure uses empty items | Can hide items | Exception: diagnostics |
| `doctor.py:3454` | dead-letter or usage-notice read failure uses empty items | Can hide items | Exception: diagnostics |
| `doctor.py:2850` | supervisor config read failure uses empty config | Can hide check context | Exception: diagnostics |
| `doctor.py:3488` | config-block hold read failure uses None | Can hide hold | Exception: diagnostics |
| `ovh_gateway.py:1687` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:1805` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:2496` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:2596` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:2829` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:2955` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:2994` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3077` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3166` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3185` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3212` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3299` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3368` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |
| `ovh_gateway.py:3447` | database transaction exception rolls back and reraises | Could surface file or database failure | Exception: financial transaction and SQLite busy policy |


## Further broad catches in cleanup, lead state, drafts and settlement

These handlers may receive file-related errors through their called operations.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `janitor.py:844` | worktree use check error returns failed or refuses removal | No; fail-closed | Exception: deletion and fence safety |
| `janitor.py:1290` | worktree use check error returns failed or refuses removal | No; fail-closed | Exception: deletion and fence safety |
| `janitor.py:1386` | worktree use check error returns failed or refuses removal | No; fail-closed | Exception: deletion and fence safety |
| `lead_loop_cadence.py:71` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:113` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:120` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:138` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:180` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:190` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:199` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:212` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:218` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `lead_loop_cadence.py:233` | lead cadence state read error records failed source and uses empty or default view | Can hide state detail | Exception: diagnostics |
| `wrapper/draft_proof.py:136` | draft-proof notice send failure keeps draft for later | No; preserved for retry | Exception: notice identity |
| `wrapper/draft_proof.py:192` | overlap marker or draft snapshot failure returns unknown proof | No; no proof claimed | Exception: draft identity |
| `wrapper/draft_proof.py:248` | overlap marker or draft snapshot failure returns unknown proof | No; no proof claimed | Exception: draft identity |
| `wrapper/draft_proof.py:236` | overlap marker write failure marks turns unsafe | No; conservative | Exception: draft identity |
| `wrapper/draft_proof.py:264` | draft-proof record failure produces no proof | No; draft goes to lead | Exception: draft identity |
| `wrapper/health.py:155` | health state write failure ignored | No; health may be stale | Exception: telemetry |
| `wrapper/health.py:166` | runtime reading failure omits warning reference | No; warning remains | Exception: telemetry |
| `wrapper/health.py:224` | reply-refusal scan failure returns false | Can hide refusal | Exception: diagnostics |
| `ovh_gateway_front.py:398` | uncertain-settlement update failure ignored | No; original reservation remains unresolved | Exception: financial settlement |
| `ovh_gateway_front.py:585` | unexpected response-path error marks settlement uncertain | No; explicit uncertainty | Exception: financial settlement |


## Additional broad file-related catches

These source-level classifications cover further optional, diagnostic and recovery paths.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `_atomic.py:88` | write failure attempts temporary-file cleanup and reraises | Could abort write | Exception: partial write |
| `assurance.py:623` | coverage gate finalization failure preserves original scan exception | Can hide finalization failure | Exception: evidence safety |
| `assurance.py:991` | artifact/gate finalization failure prints error and exits | No; explicit failure | Exception: evidence safety |
| `assurance.py:1007` | artifact/gate finalization failure prints error and exits | No; explicit failure | Exception: evidence safety |
| `assurance.py:1436` | check/build failure recorded as finding and check failure | Could call inaccessible file a check failure | Exception: evidence safety |
| `assurance.py:2506` | check/build failure recorded as finding and check failure | Could call inaccessible file a check failure | Exception: evidence safety |
| `assurance.py:2602` | check/build failure recorded as finding and check failure | Could call inaccessible file a check failure | Exception: evidence safety |
| `assurance.py:2697` | check/build failure recorded as finding and check failure | Could call inaccessible file a check failure | Exception: evidence safety |
| `attention.py:431` | unreadable disposition proof returns false | No; avoids hiding message | Exception: history safety |
| `attention.py:1024` | supervisor marker read failure returns unknown | No; unknown | Exception: diagnostics |
| `checkpoint.py:282` | capacity/runtime reading failure omits optional snapshot | No; snapshot unavailable | Exception: diagnostics |
| `checkpoint.py:626` | capacity/runtime reading failure omits optional snapshot | No; snapshot unavailable | Exception: diagnostics |
| `checkpoint.py:610` | Git or bus snapshot failure produces partial checkpoint | No; partial state | Exception: checkpoint integrity |
| `checkpoint.py:614` | Git or bus snapshot failure produces partial checkpoint | No; partial state | Exception: checkpoint integrity |
| `cli.py:16305` | notice send failure returns false for later attention | No; notice not delivered | Exception: stable notice identity |
| `cli.py:16333` | notice send failure returns false for later attention | No; notice not delivered | Exception: stable notice identity |
| `cli.py:16388` | notice send failure returns false for later attention | No; notice not delivered | Exception: stable notice identity |
| `cli.py:16419` | heartbeat or startup health failure ignored | No; health may be stale | Exception: telemetry |
| `cli.py:16809` | heartbeat or startup health failure ignored | No; health may be stale | Exception: telemetry |
| `cli.py:16814` | startup lease cleanup failure ignored | No; lease may need later recovery | Exception: lease ownership |
| `cli.py:17108` | lead cadence snapshot or drive failure returns cadence failure | Could look like cadence failure | Exception: lease and paid work |
| `cli.py:17136` | lead cadence snapshot or drive failure returns cadence failure | Could look like cadence failure | Exception: lease and paid work |
| `cli.py:17122` | lead routine status write failure ignored | No; status may be stale | Exception: telemetry |
| `cli.py:17332` | stand-down lease release error records release-failed and raises | GuardOpenTimeout looks like failed release | Exception: handover already saved |
| `cli.py:17370` | journal setup failure disables optional journal | No; journal unavailable | Exception: diagnostics |
| `cli.py:18073` | dead-letter/refusal diagnostic scan failure uses fallback or zero | Can hide status detail | Exception: diagnostics |
| `cli.py:18103` | dead-letter/refusal diagnostic scan failure uses fallback or zero | Can hide status detail | Exception: diagnostics |
| `cli.py:18114` | dead-letter/refusal diagnostic scan failure uses fallback or zero | Can hide status detail | Exception: diagnostics |
| `cli.py:18129` | dead-letter/refusal diagnostic scan failure uses fallback or zero | Can hide status detail | Exception: diagnostics |
| `cli.py:19368` | config/restart marker read failure substitutes None | Can hide detail | Exception: process safety |
| `cli.py:19372` | config/restart marker read failure substitutes None | Can hide detail | Exception: process safety |
| `cli.py:19378` | config/restart marker read failure substitutes None | Can hide detail | Exception: process safety |
| `cli.py:20192` | dev-gate error normalized to gate failure | Can appear gate failure | Exception: evidence safety |
| `close.py:1604` | domain registry failure returns empty close-evaluation fallback | Can hide domain data | Exception: close policy |
| `coordination_stall.py:47` | thread/config/supervisor read failure returns empty state | Can hide state | Exception: diagnostics |
| `coordination_stall.py:84` | thread/config/supervisor read failure returns empty state | Can hide state | Exception: diagnostics |
| `coordination_stall.py:91` | thread/config/supervisor read failure returns empty state | Can hide state | Exception: diagnostics |
| `coordination_stall.py:492` | coordination snapshot failure returns error and empty items | No; explicit error | Exception: diagnostics |
| `coordination_stall.py:521` | await-marker cleanup error ignored | No; marker remains | Exception: cleanup |
| `deadman.py:242` | deadman report error returns fail-safe result | No; conservative | Exception: health safety |
| `envelope_snapshot.py:147` | message snapshot read/scan failure recorded or falls back | Can make snapshot unavailable | Exception: history integrity |
| `envelope_snapshot.py:294` | message snapshot read/scan failure recorded or falls back | Can make snapshot unavailable | Exception: history integrity |
| `envelope_snapshot.py:308` | message snapshot read/scan failure recorded or falls back | Can make snapshot unavailable | Exception: history integrity |
| `lead_relay.py:342` | lead role/history read failure returns false or no notice | Can hide lead notice | Exception: advisory |
| `lead_relay.py:363` | lead role/history read failure returns false or no notice | Can hide lead notice | Exception: advisory |
| `lead_routine.py:170` | relay obligations read failure returns empty obligations | Can hide obligations | Exception: advisory |
| `lesson_context.py:294` | lesson ledger lookup failure adds unavailable warning | No; explicit warning | Exception: telemetry |
| `lesson_context.py:318` | lesson ledger lookup failure adds unavailable warning | No; explicit warning | Exception: telemetry |
| `powershell_host.py:335` | file identity handle failure closes handle and raises | Could abort identity check | Exception: executable identity |
| `store.py:10440` | Linux process-start token file read failure returns None | No; unknown identity | Exception: ownership safety |
| `supervisor_lifecycle.py:397` | process image identity failure closes handles and raises | Could abort lifecycle check | Exception: executable identity |
| `worktree_release.py:1031` | release safety or removal error reported as could-not-check or propagated | Can report failure after partial release | Exception: partial release |
| `work_board_facts.py:335` | integration facts read failure reports unusable warning | No; warning | Exception: diagnostics |
| `work_board_feed.py:74` | integration evidence failure supplies empty data and warning | No; warning | Exception: diagnostics |
| `wrapper/obligations.py:5160` | draft proof or cleanup failure ignored, leaving file | No; preserved | Exception: draft safety |
| `wrapper/prompt.py:321` | message history read failure keeps default advisory instruction | No; fallback | Exception: diagnostics |
| `wrapper/prompt.py:348` | message history read failure keeps default advisory instruction | No; fallback | Exception: diagnostics |
| `wrapper/prompt.py:374` | message history read failure keeps default advisory instruction | No; fallback | Exception: diagnostics |
| `wrapper/work_heartbeat.py:277` | heartbeat stamp error increments error counter and publishes status | No; explicit error count | Exception: lease safety |
| `wrapper_logs.py:750` | redundant exception-log write failure suppressed | No; original crash preserved | Exception: diagnostics |
| `wrapper_runtime.py:585` | post-transition observer failure ignored | No; saved runtime state remains | Exception: already saved |
| `comprehension/escalation.py:72` | operator/lead identity read failure returns no target | Can hide escalation target | Exception: notification |
| `comprehension/escalation.py:80` | operator/lead identity read failure returns no target | Can hide escalation target | Exception: notification |
| `comprehension/escalation.py:86` | operator/lead identity read failure returns no target | Can hide escalation target | Exception: notification |
| `comprehension/scan_pipeline.py:2232` | scan-lock release failure is chained behind original failure | No; original failure remains | Exception: release state |


## Remaining broad file and callback catches

These enclosing operations or callbacks can include file I/O; exact causes require runtime verification.

| Location | Behavior now | Busy mistaken for damage or crash? | Proposed rule |
|---|---|---|---|
| `attention.py:1030` | owner identity probe failure returns unknown | No; conservative unknown | Exception: process ownership |
| `capacity.py:195` | user lookup error substitutes unknown user | No; diagnostic fallback | Exception: diagnostics |
| `cli.py:4002` | arbitrary interruptible cleanup step failure ignored | Can suppress cleanup file failure | Exception: preserve original interruption |
| `cli.py:14264` | gateway module import failure reports receipts unavailable | No; explicit unavailable | Exception: diagnostics |
| `dev_gate_experiment.py:1898` | workload/export failure is stored and rethrown | Could fail gate on I/O | Exception: partial evidence |
| `dev_gate_experiment.py:1916` | cleanup error recorded and raised when no prior failure | Could fail gate after work | Exception: cleanup |
| `dev_gate_experiment.py:1923` | candidate binding error recorded in artifact | Can appear candidate failure | Exception: evidence integrity |
| `dev_gate_experiment.py:1997` | experiment failure printed and command exits | Could fail on file access | Exception: evidence integrity |
| `doctor.py:3201` | probe runner error returns unavailable result | No; explicit unavailable | Exception: diagnostics |
| `intents.py:1209` | intent executor exception marks intent terminal failed | Yes; held file may become executor_error | Exception: preserve partial operation and retry identity |
| `lane_occupancy.py:230` | lane evidence lookup failure returns false | Can hide matching lane | Exception: occupancy safety |
| `lanes.py:1396` | epoch-history failure raises unreadable with diagnostic advice | No; explicit unavailable | Exception: fail-closed epoch |
| `supervisor_lifecycle.py:477` | process/image observation failure closes held handles and reraises | Could abort identity check | Exception: process and executable identity |
| `web.py:4338` | HTTP request handler failure checks disconnect and otherwise propagates | Could surface server error | Exception: response and partial actions |
| `wrapper/turn_watchdog.py:464` | watchdog observer callback failure ignored after kill | No; observer may fail to write status | Exception: already completed action |
| `wrapper/work_heartbeat.py:251` | status callback failure ignored | No; status may be missing | Exception: telemetry |

## Broad-search non-file groups

These text matches concern the listed non-file operations or are documentation; they are not included in the file-handler rows.

| Family | Count | Reason | Lines |
|---|---:|---|---|
| `attention.py` | 1 | in-memory status item construction | 817 |
| `cli.py` | 1 | comment, not an exception handler | 17550 |
| `cli.py` | 1 | in-memory note parsing | 4651 |
| `cli.py` | 3 | process communication and job control | 3961, 4141, 4215 |
| `cli.py` | 2 | stderr reporting | 1888, 10194 |
| `close.py` | 1 | in-memory policy validation after file read | 1084 |
| `comprehension/worker.py` | 3 | in-memory language parsing | 739, 860, 1153 |
| `coverage_parse.py` | 1 | in-memory stdout parsing | 332 |
| `ephemeral.py` | 2 | lane-id string validation | 419, 426 |
| `git_job.py` | 6 | process job control | 167, 180, 218, 252, 273, 280 |
| `lifecycle_lock.py` | 2 | process identity query | 277, 396 |
| `ovh_gateway_front.py` | 3 | in-memory response processing | 530, 541, 551 |
| `ovh_gateway_reasoning.py` | 2 | in-memory response processing | 247, 389 |
| `ovh_gateway_service.py` | 16 | process or pipe probe | 752, 761, 787, 806, 820, 829, 846, 855, 862, 872, 880, 888, 895, 908, 915, 935 |
| `skill_currency.py` | 1 | in-memory string parsing | 301 |
| `store.py` | 6 | process identity query | 10266, 10355, 10422, 10528, 10536, 10618 |
| `store.py` | 1 | stderr reporting | 5135 |
| `supervisor.py` | 1 | in-memory string conversion | 4582 |
| `turn_events.py` | 1 | docstring, not an exception handler | 150 |
| `turn_events.py` | 1 | in-memory line parsing | 403 |
| `turn_events.py` | 11 | time, in-memory parsing, queue, thread or process check | 200, 696, 792, 800, 816, 834, 873, 1088, 1349, 1506, 1519 |
| `web.py` | 1 | HTTP response write | 4442 |
| `web.py` | 3 | docstring, not an exception handler | 941, 951, 954 |
| `web.py` | 2 | in-memory ring buffer | 1607, 1636 |
| `work_board.py` | 5 | in-memory board reduction | 235, 299, 336, 369, 421 |
| `wrapper/health.py` | 1 | earlier OSError branch handles file I/O; this catches other exceptions | 87 |
| `wrapper/loop.py` | 1 | docstring, not an exception handler | 514 |
| `wrapper/run.py` | 3 | in-memory failure classification | 2823, 3711, 3837 |
| `wrapper/run.py` | 8 | process or worker stop/join | 2250, 2270, 2353, 2417, 2424, 2442, 2444, 2461 |
| `wrapper/session.py` | 1 | in-memory capacity reading | 126 |
| `wrapper/turn_watchdog.py` | 1 | process kill callback | 447 |

## Broad-search locations not classified

Of 384 `except Exception` text matches, 292 have file-related rows above and 92 are classified as non-file or non-runtime. The following 0 have not been classified; they may include more of either kind.


**Final accounting:** original search 682 classified = 586 file-related + 96 non-file or non-runtime; 0 original matches left. Additional explicit typed-handler search: 104 classified, including 15 non-file; 0 of those 104 left. Explicit `LockContention` search: 28 rows. One-shot method calls: 30 rows. Broad `except Exception` text search: 384 matches = 292 file-related + 92 non-file/non-runtime + 0 unclassified. Other broad catches, suppression and unhandled file operations were not counted or fully audited. Classifications are from source reading; real held-handle behavior still needs isolated Windows tests.

## Direct `os.rename`, `os.replace` and `os.unlink` calls

These 36 call expressions are a second index, not 36 additional distinct failures: many are already covered by their handlers above. A successful earlier side effect can make repeating an entire sequence unsafe. “No local retry” means this operation has no retry in its immediate function; a caller may do more.

| Call site | Today on a held file; likely presentation | Rule fit |
|---|---|---|
| `acceptance.py:202` | Retained blob fallback replace raises on refusal; final temporary unlink may also raise. No local retry. | Fit for a known sharing failure; protect verified retained bytes and do not replace a different blob. |
| `cli.py:7955` | Quarantine rename raises; private names were removed first. No local retry. | Exception: preserve recovery record and do not repeat the whole sequence blindly. |
| `comprehension/publish.py:235` | Non-Windows staging-directory rename raises immediately. | Fit for a proven transient sharing error, preserving staging identity. |
| `comprehension/publish.py:242` | Windows retries `PermissionError` until a 2 s deadline; then raises. The same try also strips the owner file after rename, so an owner-file failure can enter the rename retry after the source already moved. | Exception: separate completed rename from cleanup before retrying; preserve the existing destination. |
| `comprehension/publish.py:380` | Non-Windows index replace raises immediately. | Fit, without direct overwrite. |
| `comprehension/publish.py:384` | Windows index replace retries four permission failures with 0.01, 0.02, 0.04, 0.08 s sleeps (0.15 s total), then makes a final attempt. | Fit; use remaining operation deadline and preserve atomic publication. |
| `comprehension/publish.py:388` | Final index replacement attempt raises if still held. | Fit: report busy if established, retain staging. |
| `lanes.py:1505` | On deletion `OSError`, returns `absent`, including a denied unlink; it does not report the file still there. | Exception: distinguish confirmed missing from busy or denied, with no unsafe deletion. |
| `lanes.py:1582` | Windows delete catches every `OSError` and returns `absent`, including sharing refusal. | Exception: as above; do not declare successful cleanup. |
| `ovh_gateway.py:501` | Non-Windows durable replace raises immediately; Windows branch instead calls `MoveFileExW` and raises on failure. | Fit only for proven transient contention; preserve durability and identity guarantees. |
| `ovh_gateway_front.py:234` | Log rotation `OSError` is swallowed; current log line is also skipped, no local retry. | Diagnostic exception: bounded best effort, do not hold critical work hostage. |
| `ovh_gateway_reasoning.py:420` | Same swallowed log rotation failure and lost current line; no local retry. | Diagnostic exception, as above. |
| `recovery.py:440` | Rename error is retried with a different name if the candidate exists; otherwise raised. This is a name-collision loop, not a timed busy retry. | Exception: distinguish collision from held file; preserve backup staging. |
| `store.py:348` | Non-cross-device rename refusal raises immediately; cross-device error selects copy path. | Fit for known busy, without mistaking it for cross-device fallback. |
| `store.py:356` | Copy-then-unlink refusal enters rollback and raises; rollback deletion is best effort and a copy may remain. | Exception: track both names and report partial outcome; never blindly repeat the whole move. |
| `store.py:395` | Self-rename failure selects a path as the suspected held file, even though permissions or other errors can also refuse it. | Diagnostic only: say suspected, not proof of a sharing violation. |
| `store.py:860` | Guarded removal first renames to a unique quarantine name; only a truly missing source is specially handled, other rename errors propagate. | Fit within the remaining lock deadline; recheck identity and do not delete a replacement generation. |
| `store.py:878` | For a moved lock with multiple names, unlink retries up to ten sleeps of 0.02 s (~0.2 s); a one-name refusal warns immediately and leaves it. Later validation can refuse the multi-name case. | Exception: hold the generation guard only briefly; preserve the ownership checks and one-name warning. |
| `store.py:901` | Unlink after a generation change can raise; no local retry. | Exception: do not remove a foreign generation or hide ownership loss. |
| `store.py:2055` | Reset rename refusal causes rollback attempts and `ResetRefused` naming the suspected held path. | Fit for a proven temporary refusal, but keep rollback and partial-state reporting. |
| `store.py:2060` | Rollback rename errors are suppressed while remaining rollbacks are attempted; the final refusal describes paths left aside. | Exception: preserve every name and report partial rollback; do not hide the original failure. |
| `store.py:2105` | Reset disposal rename errors print that the path remains and continue. | Cleanup exception: warning and retained path are preferable to blocking the completed reset. |
| `store.py:2132` | Recovery rename failure becomes `ResetRefused` with a suspected held path. | Fit only before an irreversible transition, preserving recovery state. |
| `store.py:5061` | Publication replace `PermissionError` enters a Windows direct-write fallback; no local timed retry here. | Exception: preserve atomicity and already-published state; do not blindly replay a message. |
| `store.py:8755` | After archive copy, inability to unlink original is reported as a compaction move error with partial progress. | Exception: report both names and progress; avoid duplicate or destructive replay. |
| `store.py:9714` | Supervisor-instance quarantine rename raises on refusal before appending the repair audit. | Exception: preserve instance identity and distinguish inaccessible from invalid before quarantine. |
| `supervisor.py:441` | State swap retries selected Windows errors 5, 32, 33 for the configured backoff (0.565 s total), then raises. | Fit under a single remaining deadline; preserve atomic state. |
| `supervisor.py:453` | On a failed write, failure to unlink the temporary file is swallowed; original error is re-raised. | Cleanup exception: retain the original error and make a leftover discoverable. |
| `supervisor_lifecycle.py:63` | Selection replace raises with no local retry; temporary cleanup in `finally` may itself raise and mask it. | Exception: preserve the first failure and clean up best effort. |
| `turn_events.py:537` | Event atomic replace raises with no local retry; enclosing journal machinery determines presentation. | Fit only if event ordering and durable-write semantics remain intact. |
| `wrapper_runtime.py:464` | Replace refusal becomes `RuntimeWriteError` saying the runtime record cannot be durably published. | Fit; preserve durable publication and do not report corrupt data from refusal alone. |
| `_atomic.py:83` | After direct-write fallback, refusal to remove the temp file is silently ignored. | Cleanup exception: retain and account for leftover without claiming atomic publication. |
| `_atomic.py:90` | Temporary unlink failure is swallowed and the original failure is re-raised. | Cleanup exception: do not mask the original. |
| `_atomic.py:118` | Non-Windows replace raises immediately. | Fit for a proven transient refusal. |
| `_atomic.py:122` | Windows replace sleeps 0.01, 0.02, 0.04, 0.08 s after permission failures (~0.15 s total). | Fit under remaining deadline; do not weaken atomicity. |
| `_atomic.py:126` | Final replacement attempt raises `PermissionError`; the caller on Windows can switch to direct writing, weakening atomicity. | Exception: prefer an honest busy result and preserve atomic publication; evaluate compatibility separately. |

## `BaseException` boundaries beyond the original search

These 53 text matches include one comment. Broad callbacks can carry a file error; their behavior depends on the caller and is not proof a held file triggered the path. No timings below are invented when there is no local retry.

| Handler | Today on a held-file error | Rule fit |
|---|---|---|
| `assurance.py:613` | Scan failure, including file I/O, triggers gate invalidation and original error is re-raised; no local retry. | Exception: do not hide original error or leave a stale success gate. |
| `assurance.py:1614` | Coverage lock enter catches OSError/TimeoutError and records coverage transaction failure; other exceptions re-raise. | Fit with transaction deadline; distinguish busy from invalid coverage. |
| `assurance.py:1682` | External runner exception is saved while coverage finalization runs, then handled by surrounding logic; source may include process or file errors. | Exception: preserve original exception and avoid treating all runner failures as file contention. |
| `assurance.py:1750` | Coverage lock release failure records a transaction error and changes tool result. | Exception: release and gate integrity take priority; do not claim lock ownership after loss. |
| `assurance.py:1773` | Coverage finalization failure is recorded or chained while retaining a prior runner exception. | Exception: preserve primary and finalization failures, do not replay scans blindly. |
| `checkpoint.py:102` | Hook callback failure, potentially file I/O, is stored as an error and returned to the timeout owner. | Exception: callback can be arbitrary; respect hook deadline and fail-soft contract. |
| `checkpoint.py:895` | Cannot write hook diagnostic: error, including interrupt, is swallowed. | Diagnostic only; no blocking retry during interrupt. |
| `cli.py:15760` | Path resolution failure in fail-soft hook root lookup returns no root. | Diagnostic only; avoid holding hook work up. |
| `cli.py:15764` | Root discovery failure in fail-soft hook returns no root. | Diagnostic only; no damage conclusion. |
| `cli.py:15843` | Hook callback errors, including I/O, are captured for diagnostic handling. | Exception: preserve fail-soft hook contract and bound any wait. |
| `cli.py:15852` | Failure to log a hook error is swallowed and callback value returned. | Diagnostic only; do not block or mask callback outcome. |
| `cli.py:17287` | Broad lead-loop exception triggers best-effort lease release, no exit marker, then propagates; supervisor treats it as a crash. | Exception: classify genuine file busy before crash boundary without faking a deliberate exit. |
| `cli.py:17317` | Failure writing stand-down marker triggers release and re-raise; supervisor sees crash. | Exception: preserve lack of stand-down marker if it was not durably written. |
| `cli.py:17454` | Wrapper boundary handles uncaught failure from wrapper including file operations; marks/logs a crash except designated exits. | Fit before boundary; do not classify interruption or all I/O as sharing. |
| `cli.py:23189` | Top-level unexpected exception gets bounded uncaught-exception presentation; SystemExit is separately propagated. | Fit below boundary; preserve bounded error reporting and non-file exceptions. |
| `lifecycle_lock.py:783` | Failure validating or writing the released lock record is saved so unlocking still happens; release error is subsequently handled. | Exception: release OS lock even on failure, preserve ownership error and original context. |
| `ovh_gateway_service.py:1924` | Cleanup callback failure is collected and remaining cleanup runs; callback may include file operations. | Exception: finish independent cleanup and retain all failures. |
| `ovh_gateway_service.py:2072` | Failed stop-file restoration becomes explicit GatewayConfigError saying the gateway is not protected. | Exception: never delay or hide the safety-critical restoration failure. |
| `ovh_gateway_service.py:2093` | Stop-file unlink or service-start failure triggers attempt to restore stop file, then re-raises. | Exception: track whether unlink happened; restore protection without blindly replaying start. |
| `ovh_gateway_service.py:2098` | Outer start/lock failure preserves the more important stop-file restoration warning if one occurred. | Exception: preserve protection warning and original context. |
| `recovery.py:534` | Any backup publication failure removes staging best effort with ignore_errors, then re-raises. | Exception: do not erase the only recoverable copy; report retained staging if cleanup fails. |
| `store.py:635` | A body failure other than LockContention still marks a completed turn, then re-raises; callback may be file I/O. | Exception: preserve fairness and distinguish failure before acquiring next lock. |
| `store.py:834` | Lock validation/read failure closes the descriptor and re-raises. | Fit before or within caller deadline; retain file identity validation. |
| `store.py:1018` | Partial marker creation failure enters descriptor and pathname cleanup, then propagates; cleanup itself can fail. | Exception: preserve original and cleanup failure, do not treat partial marker as valid. |
| `store.py:1071` | Marker publication failure attempts cleanup conditioned on publication state and identity, then propagates. | Exception: retain generation checks and report uncertain partial publication. |
| `store.py:6308` | Atomic state replacement failure tries to remove its temp and re-raises; the cleanup unlink can mask the first error. | Exception: preserve first failure and account for temp. |
| `worktree_release.py:787` | Failure while taking removal claims closes accumulated claims and re-raises. | Exception: keep claims cleanup; retry only safely before destructive work. |
| `comprehension/lock.py:221` | Lock file write/fsync failure tries to delete the partial file, suppresses cleanup error, and re-raises. | Exception: preserve partial-file identity and original error; leftover must not be taken as valid. |
| `comprehension/publish.py:367` | Index replacement failure attempts temp deletion under suppressed OSError and re-raises. | Exception: preserve original and prior index; cleanup is best effort. |
| `comprehension/publish.py:417` | Staged write or replacement failure attempts temp deletion under suppressed OSError and re-raises. | Exception: preserve original failure and publication state. |
| `comprehension/scan_pipeline.py:2222` | Scan failure initiates lock release and propagates the original, with special handling if release also fails. | Exception: preserve original and release failures; do not replay scan side effects. |
| `wrapper/run.py:1934` | Any wrapper engine failure, including health-file failures, enters child/pipe cleanup and propagates. | Exception: cleanup still runs; do not replay a child after ambiguous completion. |
| `wrapper/run.py:2196` | Wrapper constructor failure triggers cleanup and re-raises; setup may include persistent state. | Exception: preserve cleanup and partial setup information. |
| `wrapper/session.py:283` | Persist failure reads back saved state; if unavailable keeps uncertainty, otherwise reconciles. | Exception: do not report failure as no write or start fresh without resolving unknown outcome. |

Non-file or non-runtime matches (19): `checkpoint.py:109` thread start/join; `cli.py:3964` subprocess cleanup; `cli.py:3968` subprocess cleanup; `cli.py:3993` subprocess cleanup callback; `cli.py:4022` signal handler install; `cli.py:4058` subprocess cleanup dispatcher; `cli.py:4222` subprocess cleanup; `cli.py:4231` subprocess cleanup; `cli.py:15894` render session output; `cli.py:15899` stdout flush; `cli.py:23118` comment, not a handler; `git_job.py:220` native job handle; `git_job.py:260` subprocess launch; `git_job.py:288` subprocess cleanup; `ovh_gateway_front.py:665` socket server setup; `ovh_gateway_service.py:1933` process status; `ovh_gateway_service.py:1943` process wait; `powershell_host.py:533` subprocess cleanup; `wrapper_logs.py:930` signal handler.

BaseException accounting: 53 classified = 34 potentially file-related rows + 19 non-file/non-runtime; 0 left in this search.

## Selected suppression sites: follow-up needed

The additional `suppress(` search found 99 text matches. These ten sites were read individually; the other 89 have not been classified as a set. This is not a claim that those 89 are file-related. The saved `suppress-context.txt` records their locations and immediate code. The searches also do not enumerate every uncaught `open`, `Path.unlink`, `Path.replace`, or indirect file operation, so this inventory is not an exhaustive proof of all possible call sites.

| Site | Today on held-file error | Rule fit |
|---|---|---|
| `wrapper/obligations.py:715` | Error reading proof health is swallowed and the `held` flag stays false. | Exception: distinguish unknown health from a confirmed clear state. |
| `wrapper/obligations.py:748` | Error finding a first answer is swallowed and `first` remains `None`. | Exception: an unavailable record is not evidence of no prior answer. |
| `wrapper/obligations.py:2291` | OSError while taking the proof-health lock or clearing the marker is suppressed; the lock has a 10 s timeout. | Exception: preserve the marker and ownership checks; do not report cleanup as completed. |
| `wrapper/obligations.py:5648` | OSError during preliminary operation-copy lookup is suppressed; subsequent code must handle the uncertainty. | Exception: preserve later verification and do not infer absence. |
| `wrapper/draft_proof.py:201` | Marker read or deletion errors are swallowed; doubt keeps the marker. | Cleanup exception: retain proof on doubt. |
| `wrapper/draft_proof.py:230` | Marker sweep errors are suppressed during turn setup. | Cleanup exception: report or inspect retained markers without blocking the turn. |
| `wrapper/draft_proof.py:279` | Failure to unlink turn markers is suppressed. | Cleanup exception: preserve evidence and account for leftovers. |
| `store.py:8035` | Failure to unlink the usage-limit park marker is swallowed; the marker may remain. | Exception: do not tell users the marker was cleared without confirming it. |
| `store.py:8969` | OSError during the attempted restoration write is suppressed. | Exception: expose uncertain restoration; do not overwrite newer state. |
| `comprehension/publish.py:264` | Only missing owner file is suppressed; a held owner file raises. This runs after a successful directory rename. | Exception: do not retry the entire rename after publication; treat owner cleanup separately. |

## Final count and limits

Original index: **682 lines classified, 96 non-file or non-runtime, 0 of those 682 left**. The original count includes one Markdown example; another match is a Python docstring. Additional, overlapping searches: 104 reordered or multiline typed handlers classified; 384 broad Exception text matches classified (292 possible file-related, 92 non-file or non-runtime); 53 BaseException text matches classified (34 possible file-related, 19 non-file or non-runtime); 36 direct `os.rename`/`os.replace`/`os.unlink` call expressions examined; 28 LockContention catches and 30 one-shot call sites mapped. Of 99 suppression text matches, 10 individually examined and 89 remain to classify. These overlapping search counts must not be added as unique call sites. The source was read statically; actual Windows sharing behavior, ambiguous permissions, and the complete set of uncaught and indirect file operations still need targeted probes and further inventory.
