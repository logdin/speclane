---
id: SPEC-002
title: Match rewritten SHAs in reconcile; stop the wave on outside main commits
priority: P0
lane: B
depends_on: [SPEC-001]
status: approved
commits: []
converge: null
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
