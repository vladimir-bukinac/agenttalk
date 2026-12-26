# Change notes of the first package (refs/review/first-0110-r3 = 052c772b): our Codex architect's read

Verdict: FIX. 23 of 23 notes read; 6 need words changed (P2), 4 more could be split or combined; the rest are consistent with the code and tests in that commit. "Consistent" means the traced claims match the code and tests; not every scenario was executed.

| File in changelog.d | True and clear? | What to change |
|---|---|---|
| 1165-answer-by-number-after-asking-back.fixed.md | P2: inconsistent with the other #1165 note on failed turns; the first bullet also makes a package regression sound like 0.109.0 behavior. | Say “An interim version linked the answer to the first question; this package restores the 0.109.0 behavior.” Qualify the second bullet: “In the two-agent case, a wrapped turn that stored the question back is not run a second time, even if the turn then fails.” See test_1165_asked_back_waits.py. |
| 1165-answer-kinds.fixed.md | P2: its technical bullet says every turn that fails after asking back is tried again; the two-agent test above explicitly shows the opposite. The long technical section also makes the main change hard to scan. | Replace that bullet with “A wrapped turn that asks back and ends normally is finished. If it fails after a question back was stored, the two-agent case can be finished without another turn; group questions follow their own checks.” Move the lengthy implementation details out of the release note or condense them. |
| 1166-compaction-failures-wait.fixed.md | Consistent with test_1166_compaction_failures. | No change found. |
| 1182-reset-archive-guidance.fixed.md | Consistent with test_1182_held_reset. | No change found; this is specifically about counting and naming requests that could not be moved. |
| 1187-half-reset-hints.fixed.md | Consistent with test_1187_half_reset_hints. | It overlaps #1343; combine the shared background if notes are assembled together, retaining that unreadable requests remain queued. |
| 1215-doctor-reads.fixed.md | Consistent with the read-count and fallback tests; timing is a reported measurement. | No change found; keep the timing explicitly as one measured example. |
| 1231-withdrawn-proposal.fixed.md | Consistent with test_1231_withdrawn_proposal. | No change found. |
| 1289-question-back-after-restart.fixed.md | Consistent with test_1289_question_back_after_restart. | No change found. |
| 1324-to-given-twice.fixed.md | Consistent with test_1324_to_twice. | No change found. |
| 1341-find-later-work.changed.md | Consistent with the restore guide. | No change found; distinct from the moving-computers guide. |
| 1341-move-guide.added.md | Consistent with the new move guide’s stated same-path signing procedure. | No change found. |
| 1342-cards-notices.fixed.md | P2: overlaps the “repeatedly FAILING” entry in 1342-first-three, which makes a stronger promise than this one; the restart paragraph is difficult to scan. | Retain this note’s qualification that the command may show another message and the named file identifies the right one; merge that entry with the other fragment. Split the restart paragraph into shorter points for protected agents and older notices. |
| 1342-first-three.fixed.md | P2: “a command that shows the waiting message” is unqualified, but the later #1342 fix says it can show another message. The hard-link advice is conditional on a recognized leftover, not every second name. | Say “It gives a command to inspect unread messages and names the waiting message’s file, which shows that exact message without moving the reading position.” Say “When the second name is a recognized leftover helper copy, the error names it and says it may be deleted after all project programs stop.” See test_1342_cards_notices and test_1342_first_three. |
| 1343-held-intent.fixed.md | Consistent with tests for held and unreadable work orders. | Overlaps #1187; combine the setup while retaining the distinct retry and claim behavior. |
| 1345-stopped-agent-new-question.fixed.md | Consistent with test_1345_stopped_new_question. | No change found. |
| 1346-no-hard-links.fixed.md | Consistent with test_1346_no_hard_links. | No change found. |
| 1347-backup-sign-in.fixed.md | Consistent with backup exclusion and identity tests and the supplied backup guide. | No change found. |
| 1348-leak-report.fixed.md | Consistent with the scanner-output and unreadable-report tests inspected. | The paragraph is dense: split the earlier-scan warning and accepted-finding changes into separate bullets, without changing their meaning. |
| 1352-extra-page-wait.fixed.md | Consistent with the browser helper and its test. | No change found. |
| 1354-requeue-withdrawn.fixed.md | Consistent with test_1354_requeue_withdrawn. | Split into shorter points for refusal, unreadable history and notice advice. |
| 1358-upgrade-small.fixed.md | P2: not every printed follow-up carries the actual root. For roots that cannot be safely quoted, _cmd_here uses a placeholder, as test_1358_printed_followups demonstrates for the operator line. | Say “Printed follow-ups include your root when it can be safely shown; otherwise they use a root placeholder and tell you it is not ready to copy. For a partial release, they include the reason when it can be safely shown, or ask you to type it again.” |
| 351-park-retry.fixed.md | Consistent with test_351_park_retry. | No change found. |
| 370-refresh-click.fixed.md | Consistent with the classic dashboard change as described in the supplied diff. | No change found. |

Limits: the two changelog folders were compared by name and hash (23 changed, exactly the 23 listed). The notes were read and traced to code, guides and test names; the behaviour suite and the examples were not run. No git, network or live store.
