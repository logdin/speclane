---
id: SPEC-004
title: Rule 6 and wave planning in the state script
priority: P0
lane: A
depends_on: [SPEC-003]
status: done
commits: [9efeb8152a42af2fa2cebef00a34f76be3111c11]
converge: pass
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
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: Two independent lanes sharing a ## Files path (including ./src/x.py vs src/x.py after normpath) are placed in different waves when maxParallelLanes: 2 (skills/execute/SKILL.md:251 uses os.path.normpath; line 257 checks lane_files[n] & used for intersection; test_shared_file_splits_waves_after_normpath covers both exact match and ./src/x.py vs src/x.py)
- [x] PASS: Lane C depending on lane A is never in the same wave as A, and C's wave comes after A's (skills/execute/SKILL.md:258 requires all(d in placed for d in l['dependsOn'] if d in planned) — placed only contains lanes from earlier waves; test_dependent_lane_comes_in_a_later_wave confirms waves=[['A','B'],['C']] with maxParallelLanes:3)
- [x] PASS: Three independent lanes with disjoint files and maxParallelLanes:2 produce waves [["A","B"],["C"]] in input order A, B, C (skills/execute/SKILL.md:253-261 greedy loop fills waves up to par; test_three_independent_lanes asserts waves==[['A','B'],['C']])
- [x] PASS: With maxParallelLanes unset or 1, output has no waves key and order is unchanged (skills/execute/SKILL.md:247 guard: isinstance(par, int) and not isinstance(par, bool) and par >= 2 — skipped when None or 1; test_serial_config_has_no_waves_and_same_order confirms assertNotIn('waves', ...) for both cases and identical order)
- [x] PASS: execute SKILL.md §4 tells the skill to print waves in --dry-run when present; init SKILL.md names rule 6 (lanes sharing a ## Files path never run in the same wave) (skills/execute/SKILL.md:306 (after §4 heading) mentions printing waves and --dry-run; skills/init/SKILL.md:126 has 'Rule 6 (advisory)' paragraph with 'share a `## Files` path never run in the same wave'; test_skill_text verifies both)
- [x] PASS: python3 -m unittest discover -s tests/scripts exits 0 (Ran 142 tests in 81.883s — OK (exit 0))
- [x] PASS: python3 -m unittest tests/static_test.py exits 0 (Ran 10 tests in 0.042s — OK (exit 0))
