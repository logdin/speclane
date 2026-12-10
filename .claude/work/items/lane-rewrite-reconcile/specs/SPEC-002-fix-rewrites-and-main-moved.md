---
id: SPEC-002
title: Match rewritten SHAs in reconcile; stop the wave on outside main commits
priority: P0
lane: B
depends_on: [SPEC-001]
status: done
commits: [9ca2eb40df1dfaf6bbced50843ffbfc215741828]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Makes SPEC-001's tests pass. All design decisions are in `context/PLAN.md` (Decisions 1-6, approved); follow them exactly. Gap 1 is in the state script (the first `<<'PYEOF'` heredoc of `skills/execute/SKILL.md`, §2 "Recorded shas no ref contains"). Gap 2 is in the §9 lane helper (`<<'LANEEOF'`) and the §4 wave loop's step 6. `scripts/item_state.py` runs the state script read-only and reads only `specs` and `laneTable`, so nothing in `scripts/` changes (another session may be editing it). Never edit `tests/scripts/test_lane_rewrites.py`: it is SPEC-001's.

**Related**: the existing `unreachable` handling (state script) and `dirty-overlap` / `ambiguous` handling (helper, §4 step 6, §7, §8) are the patterns to follow.

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | State script §2 match; §2 bullet docs; §4 step 6; §7 recovery list; §8 `--stopped` list; §9 helper code and table |
| MODIFY | `docs/runbook.md` | Parallel runs: outside commits during a wave; Stops table gains `main-moved`; the `prune --force` note |
| MODIFY | `CHANGELOG.md` | Entry under `## Unreleased` |
| TEST   | `tests/scripts/test_lane_rewrites.py` | SPEC-001's regression tests, unchanged |
| TEST   | `tests/scripts/test_scripts.py` | Existing state-script tests, incl. `test_unreachable_sha_is_cleared_and_spec_goes_back_to_approved` |
| TEST   | `tests/scripts/test_lanes.py` | Existing lane-helper tests |
| TEST   | `tests/static_test.py` | Wave-loop step keywords |

## Interfaces

```text
state script output, only when non-empty:  rewritten: {specId: {oldSha: newSha}}
changes line per match:  "SPEC-NNN: recorded commit <old7> rewritten as <new7> (patch-id|subject), <status> kept"
lane helper state file (.git/speclane/<item>.json): + head, head_branch, own
  baseline         -> also stores head (HEAD) and head_branch; resets own to []
  compare [A,B]    -> ok: true; + moved: [{commit: sha|null, path, lane}], message: str   (both only when non-empty)
  merge X          -> checks wrong-branch, then main-moved, then dirty-overlap;
                      main-moved: ok false, result "main-moved", paths, error (names paths, lane X, commits); merges nothing
                      on ff/merge success: appends the lane tip, and the merge commit if any, to own
execute: new stop result `main-moved`
```

## Acceptance

### Functional
- [ ] **Given** SPEC-001's tests, **When** `python3 -m unittest discover -s tests/scripts -p test_lane_rewrites.py` runs, **Then** it exits 0 with 18 tests run.
- [ ] **Given** a gone recorded sha, **Then** the state script tries patch-id against every reachable trailer commit of the spec before any subject match, subject only against candidates not in `commits:` before the run, one to one; `draft` and `deferred` specs and pruned objects keep today's behaviour (PLAN Decisions 1-2).
- [ ] **Given** a wave, **Then** §4 step 6 runs `lane compare` with the wave's lanes; a non-empty `moved` stops every lane of the wave with `main-moved` (it wins over `ambiguous`), nothing merges, and the message is printed; a `main-moved` from `merge X` stops that lane and no more lanes merge.
- [ ] `main-moved` appears in §4 step 6, §7's recovery list, §8's `--stopped` list and the §9 table of `skills/execute/SKILL.md`, and in the Stops table of `docs/runbook.md`; the runbook says ticking a `main-moved` question accepts the lane as graded, and that commits between runs are not checked.
- [ ] The state script is still the first `<<'PYEOF'` heredoc in `skills/execute/SKILL.md`, and the helper's `save()` writes the state atomically (temp file, then `os.replace`).
- [ ] `CHANGELOG.md` has an entry for this fix under `## Unreleased`, above `## 0.3.1`.

### Scope
- [ ] `git diff --quiet $(git log -1 --format=%H --grep='^Spec: lane-rewrite-reconcile/SPEC-001$' HEAD) HEAD -- tests/scripts/test_lane_rewrites.py` exits 0.
- [ ] `git log --format= --name-only --grep='^Spec: lane-rewrite-reconcile/SPEC-002$' HEAD | grep -E '^(scripts|workflows)/'` prints nothing.

### Tests
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: SPEC-001's tests: python3 -m unittest discover exits 0 with 18 tests run (Ran 18 tests in 14.440s, OK (exit 0))
- [x] PASS: State script tries patch-id first (any candidate), subject only against candidates not in commits: before the run, one to one; draft and deferred keep today's behaviour (Decisions 1-2) (skills/execute/SKILL.md:193 (draft/deferred excluded), :196-200 (patch-id against all cands, one-to-one via used set), :201 (fresh = not in recorded[sid]), :202-207 (subject only against fresh, one-to-one))
- [x] PASS: §4 step 6 runs lane compare with wave lanes; non-empty moved stops every lane with main-moved, nothing merges, message printed; main-moved from merge X stops that lane and no more lanes merge (skills/execute/SKILL.md:393 (compare stops all lanes with main-moved, prints message), :399 (merge main-moved stops lane, no more merges))
- [x] PASS: main-moved appears in §4 step 6, §7 recovery list, §8 --stopped list and §9 table of SKILL.md, and in Stops table of runbook; runbook says ticking accepts the lane as graded, and commits between runs are not checked (skills/execute/SKILL.md:393,399 (§4 step 6), :571 (§7 recovery), :746 (§8 --stopped), :991 (§9 table). docs/runbook.md:134 (Stops table, 'tick the question and re-run: that accepts the lane as graded'), :121 ('Commits made between runs, before the next run's snapshot, aren't checked'))
- [x] PASS: State script is still the first PYEOF heredoc; helper save() writes atomically (temp file, then os.replace) (skills/execute/SKILL.md:55 (first PYEOF is the state script), :787-791 (save() uses tmp file + os.replace))
- [x] PASS: CHANGELOG.md has an entry for this fix under ## Unreleased, above ## 0.3.1 (CHANGELOG.md:36-37 (rewritten sha matching and main-moved entries), between ## Unreleased at line 3 and ## 0.3.1 at line 39)
- [x] PASS: git diff --quiet SPEC-001..HEAD -- test_lane_rewrites.py exits 0 (file unchanged since SPEC-001) (Command exited 0, confirming test_lane_rewrites.py unchanged since SPEC-001 commit)
- [x] PASS: git log for SPEC-002 commit | grep scripts/ or workflows/ prints nothing (grep returned exit 1 (no matches), confirming no scripts/ or workflows/ files in SPEC-002 commit)
- [x] PASS: tests/run.sh passes (tests/run.sh exited 0: static 18 OK, workflow harness 50 passed, embedded scripts 267 OK, examples ALL PASS)
- [x] PASS: claude plugin validate . passes (Validation passed with warnings (author info and icon, not errors))
