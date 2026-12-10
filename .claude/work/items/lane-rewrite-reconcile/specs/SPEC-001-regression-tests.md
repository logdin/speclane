---
id: SPEC-001
title: Regression tests for rewritten spec SHAs and main commits during a wave
priority: P0
lane: A
depends_on: []
status: done
commits: [9be3f57bacc4f9ab15f2c765cb49fc9b304e23da]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Bug item, ADR-0004 shape: this spec commits only the failing regression tests; SPEC-002 makes them pass. Diagnose (`phases/diagnose.md`) recorded two root causes in `skills/execute/SKILL.md`. (1) The state script's §2 backward move clears a recorded sha that is on no ref and sets the spec back to `approved`, without looking for the same work under a rewritten sha. (2) The §9 lane helper's `baseline` records only dirty paths and no HEAD, so a commit on the target branch during a wave is invisible to `compare` and `merge`. The tests are already written and checked against f359159: copy `context/repro_test_lane_rewrites.py` (in this item) to `tests/scripts/test_lane_rewrites.py` **byte for byte**. Do not change any other file, and do not try to make the tests pass: they must fail now.

**Related**: `tests/scripts/test_lanes.py`, `tests/scripts/test_scripts.py` (the `Repo` scratch-repo harness the tests import)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| CREATE | `tests/scripts/test_lane_rewrites.py` | New: 18 tests, a copy of `context/repro_test_lane_rewrites.py` |

## Acceptance

### Functional
- [ ] **Given** this spec's commit, **When** `cmp tests/scripts/test_lane_rewrites.py .claude/work/items/lane-rewrite-reconcile/context/repro_test_lane_rewrites.py` runs, **Then** it exits 0.
- [ ] **Given** HEAD without SPEC-002's fix, **When** `python3 -m unittest discover -s tests/scripts -p test_lane_rewrites.py` runs, **Then** it exits non-zero after running 18 tests, and exactly these 11 fail or error, each with the assertion shown (this is the bug): `test_rebased_lane_keeps_done_spec_done` (`'SPEC-001' unexpectedly found in` the `unreachable` dict); `test_reworded_commit_matches_by_patch_id`, `test_changed_patch_matches_by_subject`, `test_several_commits_with_one_subject_pair_one_to_one` (`KeyError: 'rewritten'`); `test_rebased_item_branch_keeps_done_spec_done` (`('approved', …) != ('done', …)`); `test_rewritten_copy_recorded_earlier_still_matches` (one recorded sha where two are expected); `test_compare_reports_a_main_commit_to_a_lane_path`, `test_compare_sees_a_rewound_branch` (`KeyError: 'moved'`); `test_compare_sees_a_change_made_by_a_merge_on_main` (`'src/b.txt' not found`); `test_merge_refuses_after_a_main_commit_to_the_lane_path`, `test_merge_sees_a_commit_that_lands_between_two_merges` (`'conflict' != 'main-moved'`). The other 7 pass.
- [ ] **Given** the failing tests, **Then** each exercises a root cause in `phases/diagnose.md`: the `RewrittenShas` tests run the state script (`STATE`) on a repo whose recorded sha was rewritten; the `MainMovesDuringWave` tests run the lane helper (`LANEEOF` heredoc) after a commit on the main tree's branch.

### Scope
- [ ] `git log --format= --name-only --grep='^Spec: lane-rewrite-reconcile/SPEC-001$' HEAD | sort -u | grep -v '^$'` prints exactly `tests/scripts/test_lane_rewrites.py`.

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: cmp of test file and context source exits 0 (byte-for-byte copy) (cmp tests/scripts/test_lane_rewrites.py .claude/work/items/lane-rewrite-reconcile/context/repro_test_lane_rewrites.py exits 0)
- [x] PASS: unittest discover runs 18 tests, exits non-zero, exactly 11 fail/error with the specified assertions, other 7 pass (Ran 18 tests: 6 failures + 5 errors = 11 failing. All 11 names and assertions match the spec exactly (test_rebased_lane_keeps_done_spec_done: 'SPEC-001' unexpectedly found in unreachable; test_reworded_commit_matches_by_patch_id, test_changed_patch_matches_by_subject, test_several_commits_with_one_subject_pair_one_to_one: KeyError 'rewritten'; test_rebased_item_branch_keeps_done_spec_done: ('approved',...) != ('done',...); test_rewritten_copy_recorded_earlier_still_matches: one sha vs two; test_compare_reports_a_main_commit_to_a_lane_path, test_compare_sees_a_rewound_branch: KeyError 'moved'; test_compare_sees_a_change_made_by_a_merge_on_main: 'src/b.txt' not found; test_merge_refuses_after_a_main_commit_to_the_lane_path, test_merge_sees_a_commit_that_lands_between_two_merges: 'conflict' != 'main-moved').)
- [x] PASS: Each failing test exercises a root cause from phases/diagnose.md: RewrittenShas tests run STATE script on rewritten shas; MainMovesDuringWave tests run LANEEOF heredoc after main commits (RewrittenShas class (lines 55-163) calls r.run(STATE,...) exercising root cause 1 (§2 backward move). MainMovesDuringWave class (lines 183-268) calls r.run(LANE,...) exercising root cause 2 (§9 baseline records no HEAD). Both match diagnose.md root_cause field.)
- [x] PASS: git log --format= --name-only --grep prints exactly tests/scripts/test_lane_rewrites.py (Command output: tests/scripts/test_lane_rewrites.py (single line, no other files))
