---
id: SPEC-004
title: Rule 6 and wave planning in the state script
priority: P0
lane: A
depends_on: [SPEC-003]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

With `maxParallelLanes` ≥ 2 the skill runs lanes in waves (plan Decisions 2 and 5). The state script plans them, so the plan is deterministic and visible in `--dry-run`. A wave is built greedily in lane input order (`order_in`) from lanes whose dependency lanes are all finished. A lane joins unless its specs' `## Files` paths intersect a lane already in the wave, compared literally after `os.path.normpath`, the same strings the guard passes to git. A wave holds at most `maxParallelLanes` lanes. For planning, every lane is assumed to finish; the skill re-plans after each wave from real state (SPEC-007). `/speclane:init` gets one rule-6 paragraph so planners know shared files serialize lanes. With `maxParallelLanes` unset or 1 nothing in the output changes.

**Related**: the state script's `order` / `wouldSkip` loop in `skills/execute/SKILL.md` §4 (line ~187)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | State script: `waves` output; §4 text: dry-run prints waves |
| MODIFY | `skills/init/SKILL.md` | Rule 6 paragraph under "Form Lanes" (advisory, not a pre-flight error) |
| MODIFY | `tests/scripts/test_scripts.py` | Wave-planning cases |
| TEST   | `tests/scripts/test_item_state.py` | Existing — breaks if output keys change shape |

## Interfaces

```
waves: [["A", "B"], ["C"]]   # only when maxParallelLanes >= 2; lanes from input.lanes, in input order within a wave
```

- Lanes excluded from `input.lanes` (nothing to send) don't appear; a lane in `wouldSkip` doesn't appear.
- A lane whose dependency lane is in `input.lanes` goes in a later wave than that dependency.
- Unmerged lanes (SPEC-003) whose converge results are all pass are not planned: the skill merges them before the first wave.

## Acceptance

### Functional
- [ ] **Given** two independent lanes whose specs share one `## Files` path, and `maxParallelLanes: 2`, **Then** `waves` puts them in different waves; **given** the shared path written as `./src/x.py` in one and `src/x.py` in the other, **Then** they are still treated as shared.
- [ ] **Given** lane C depends on lane A, **Then** A and C are never in the same wave, and C's wave comes after A's.
- [ ] **Given** three independent lanes with disjoint files and `maxParallelLanes: 2`, **Then** `waves` is `[["A","B"],["C"]]` for input order A, B, C.
- [ ] **Given** `maxParallelLanes` unset or 1, **Then** the output has no `waves` key and `order` is unchanged.
- [ ] **Given** `skills/execute/SKILL.md` §4, **Then** it tells the skill to print `waves` in `--dry-run` when present; **and** `skills/init/SKILL.md` names rule 6 (lanes sharing a `## Files` path never run in the same wave).

### Tests
- [ ] `python3 -m unittest discover -s tests/scripts` exits 0

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
