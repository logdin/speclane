---
id: SPEC-012
title: Deferred status in execute's state script
priority: P0
lane: D
depends_on: [SPEC-011]
status: done
commits: [e9e6b93449b2b17a4f851207cdc7e7b9c580a4ff]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

A deliberately parked draft (parallel lanes' SPEC-009) blocks finalize today. Plan Decision 18 adds a `deferred` spec status, set only by you through `item_records.py defer` (SPEC-014). This spec teaches execute's state script (the first `<<'PYEOF'` heredoc in `skills/execute/SKILL.md`, ~`:54-273`) about it: a deferred spec never runs, holds its dependents like a draft, and counts as finished for lane ordering. Pre-flight rejects a hand-written `deferred`. Add no new heredoc: `item_state.py` runs the first `PYEOF` one.

**Related**: `tests/scripts/test_scripts.py` classes `StateScript`, `LaneBranches`, `Waves`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | State script (`STATUSES`, pre-flight, reconcile, unreachable block, `holding`, `held`, both dirty guards, `done_lane`, `heldBy`, `specs` output), States table, §4 print line, §7 summary |
| MODIFY | `tests/scripts/test_scripts.py` | Deferred cases |
| TEST   | `tests/workflow/execute.test.mjs` | Existing — harness unchanged |

## Interfaces

- `deferred` joins `STATUSES`. Pre-flight error unless the spec has a non-empty `deferred_reason`, its file matches HEAD (no uncommitted change), and the last commit changing its `status:` line (`git log -1 -G'^status:' -- <spec>`) has subject `chore(items): <slug> defer SPEC-NNN`.
- Never in the workflow input. Holds its dependents and later lane-mates (as a draft does); `holding` includes `deferred`. Output gains `heldBy: {"SPEC-NNN": ["<held ids>"]}` keyed by the deferred or blocked spec (absent when empty).
- A trailer commit on a deferred spec leaves it `deferred` with a `changes` note; the reconcile branch skips `deferred`, so `--write` never records its commits. The unreachable-commit block doesn't move a deferred spec back to `approved`.
- `done_lane` counts `deferred` as finished. Both dirty-tree guards skip `deferred`.
- `specs` output carries `deferred_reason`. §4 and §7 say "held behind a blocked, draft or deferred spec".

## Acceptance

### Functional
- [ ] **Given** a `deferred` spec with `deferred_reason`, clean, whose last `status:` change is a `chore(items): <slug> defer SPEC-NNN` commit, **Then** pre-flight passes, it is not in the workflow input, its dependents and later lane-mates are in `held`, and `heldBy` names it.
- [ ] Pre-flight exits 1 for a `deferred` spec without `deferred_reason`, with uncommitted changes, or whose `status:` line was last changed by another commit.
- [ ] A trailer commit on a deferred spec leaves it `deferred` with a `changes` note, and `--write` doesn't record the commit.
- [ ] A lane after a lane ending in a deferred spec gets its unheld specs in the input, not in `wouldSkip`.
- [ ] Uncommitted edits in a deferred spec's `## Files` don't trip the dirty-tree guard; the `specs` output carries `deferred_reason`.
- [ ] Existing execute harness and `test_scripts.py` cases pass unchanged.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given a deferred spec with deferred_reason, clean, whose last status: change is a chore(items) defer commit, pre-flight passes, it is not in the workflow input, its dependents and later lane-mates are in held, and heldBy names it. (skills/execute/SKILL.md:99-106 (pre-flight checks pass), :197 (holding includes deferred), :209 (held populated), :218-222 (heldBy keyed by deferred), :251 (input excludes held). Test test_deferred_holds_and_is_not_in_input confirms.)
- [x] PASS: Pre-flight exits 1 for a deferred spec without deferred_reason, with uncommitted changes, or whose status: line was last changed by another commit. (skills/execute/SKILL.md:100-106 (three error checks) and :144-145 (sys.exit(1) on errors). Test test_preflight_rejects_hand_written_deferred covers all three failure cases plus an uncommitted subtest.)
- [x] PASS: A trailer commit on a deferred spec leaves it deferred with a changes note, and --write doesn't record the commit. (skills/execute/SKILL.md:168 (elif add and st == 'deferred': appends changes note but does not add to new[sid], so --write never writes). Test test_trailer_commit_on_deferred_is_not_recorded confirms status stays deferred and commits stays [].)
- [x] PASS: A lane after a lane ending in a deferred spec gets its unheld specs in the input, not in wouldSkip. (skills/execute/SKILL.md:248 (done_lane counts deferred as finished), :253 (dependsOn filters out done lanes). Test test_lane_after_a_lane_ending_in_deferred_runs confirms SPEC-003 in input with wouldSkip=[] and held=[].)
- [x] PASS: Uncommitted edits in a deferred spec's ## Files don't trip the dirty-tree guard; the specs output carries deferred_reason. (skills/execute/SKILL.md:232 and :243 (dirty guard skips deferred), :225-228 (specs output includes deferred_reason). Tests test_dirty_files_of_a_deferred_spec_do_not_trip_the_guard and test_deferred_holds_and_is_not_in_input confirm both.)
- [x] PASS: Existing execute harness and test_scripts.py cases pass unchanged. (git diff shows execute.test.mjs untouched by SPEC-012 commit. tests/run.sh output: execute.test.mjs 41 passed/0 failed, embedded scripts 236 passed. SPEC-012 only added new DeferredState test class.)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: static 17 OK, execute.test.mjs 41 passed, finalize.test.mjs 9 passed, embedded scripts 236 OK, examples ALL PASS. Exit code 0.)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (warning is ICON_MISSING, unrelated to this spec).)
