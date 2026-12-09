---
id: SPEC-003
title: Reconcile across lane branches, refusals, inbox exclusion
priority: P0
lane: A
depends_on: [SPEC-002]
status: done
commits: [ed8ee0f740b6e57435d6acfee65ccdda39557918]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

A killed parallel run leaves work on lane branches `speclane/<item>/<lane>` that are not merged. Today reconcile (`skills/execute/SKILL.md` §2, the `git log` at line ~132) reads trailers from HEAD only. This spec teaches the state script about lane branches (plan Decisions 10, 11, 12) and keeps lane copies out of the flows inbox (Decision 14). The state script's `specs` and `laneTable` keep their shape, because `scripts/item_state.py` reads them; new facts go in new keys. A spec committed only on a lane branch reports `committed`, so `item_state.py` keeps the item in `execute`.

`scripts/item_state.py`'s `scan()` (line ~398) reads every branch under `refs/heads`, through its worktree or a temporary one, and falls back to scanning the root (`seen_root`, line ~426) when the root's branch wasn't seen. Skip `refs/heads/speclane/` at the top of the ref loop. From inside a lane worktree that fallback would scan the lane branch as current, so refuse there instead. Execute edits frontmatter line by line (`SKILL.md:201`, `:334-336`), so ADR-0006's `approved_by` survives; keep it that way.

**Related**: `tests/scripts/test_item_records.py` class `Inbox` (worktree and temporary-checkout fixtures); `tests/scripts/test_scripts.py` class `StateScript`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | State script: lane-branch reconcile, `unmerged`, unreachable shas, refusals, worktree guard; single-spec refusal; §2 text |
| MODIFY | `scripts/item_state.py` | `scan()` skips `refs/heads/speclane/`; refuse when the current branch is under `speclane/` |
| MODIFY | `tests/scripts/test_scripts.py` | State-script and single-spec cases |
| MODIFY | `tests/scripts/test_item_records.py` | Inbox cases with lane branches |
| TEST   | `tests/scripts/test_item_state.py` | Existing — breaks if `specs`/`laneTable` change shape |
| TEST   | `tests/scripts/test_item_status.py` | Existing — reads the same scan |

## Interfaces

State-script output gains (keys absent when empty, so existing output is unchanged):

```
unmerged:    { "<lane>": ["SPEC-NNN", ...] }   # specs whose trailer commits exist on speclane/<item>/<lane> but not in HEAD
unreachable: { "SPEC-NNN": ["<sha>", ...] }    # recorded shas no ref contains
```

- Trailers come from `git log HEAD --branches='speclane/<item>/*'`.
- New pre-flight errors (JSON `errors[]`, exit 1, never exit 2): a merge, rebase or cherry-pick in progress in the main tree; `maxParallelLanes` unset or 1 while `unmerged` is non-empty (message names re-running with parallel on, or `lane prune <item> --force`).
- `--write` clears `unreachable` shas and moves that spec back to `approved`, with a line in `changes`. That is the only backward move reconcile makes.
- Guard (§3): also checks each existing lane worktree for uncommitted changes in its specs' `## Files`; reports them in `dirty` with the worktree path.
- Single-spec script: refuses a spec whose lane is in `unmerged`, pointing to a full run.
- `item_state.py`: refusal text `run this from the session worktree, not a lane worktree`, as `state: error` with that message in `errors`.

## Acceptance

### Functional
- [ ] **Given** a spec whose only trailer commit is on `speclane/<item>/B`, **When** the state script runs with `maxParallelLanes: 2`, **Then** `unmerged` is `{"B": [that spec]}` and its `specs` status is `committed`; with `maxParallelLanes` unset it exits 1 and an error names `lane prune`.
- [ ] **Given** `MERGE_HEAD` present in the main tree, **Then** the state script prints `errors[]` and exits 1.
- [ ] **Given** a spec whose recorded sha no ref contains, **Then** it is listed in `unreachable`; **with `--write`** the sha is removed from `commits:`, the status is `approved`, and `changes` says so.
- [ ] **Given** lane branch `speclane/fx/B` exists (once with a lane worktree, once without), **When** `item_state.py --inbox` runs from the main tree, **Then** item `fx` appears once, its `copies` name no `speclane/` branch, and `item_state.py <item>` returns `elsewhere: null`.
- [ ] **Given** `item_state.py --inbox` is run with cwd inside a lane worktree, **Then** it exits non-zero with the refusal text above; **and** the single-spec script refuses a spec of an unmerged lane.
- [ ] **Given** a spec frontmatter carrying `approved_by: lead`, **When** the state script runs with `--write` and changes its status, **Then** the `approved_by: lead` line is still there.

### Tests
- [ ] `python3 -m unittest discover -s tests/scripts` exits 0

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: Spec on lane branch only: unmerged reports it, status committed; serial config exits 1 naming lane prune (skills/execute/SKILL.md:145-184 — lane_refs + unmerged computation (lines 145-152), reconcile moves approved->committed when add is non-empty (lines 158-164), serial config exits 1 with lane prune message (lines 178-184). Tests test_commit_only_on_lane_branch_is_unmerged_and_committed and test_unmerged_lane_with_serial_config_is_a_preflight_error confirm.)
- [x] PASS: MERGE_HEAD present -> errors[] and exit 1 (skills/execute/SKILL.md:130-134 — checks MERGE_HEAD, CHERRY_PICK_HEAD, REVERT_HEAD, rebase-merge, rebase-apply; appends to errors and exits 1. Test test_merge_in_progress_is_a_preflight_error confirms.)
- [x] PASS: Unreachable sha listed in unreachable; --write clears it, status back to approved, changes says so (skills/execute/SKILL.md:167-177 — unreachable detection (gone list), out['unreachable'] set (line 173), commits cleared (line 174), status set to approved unless draft/blocked (line 175), changes appended (line 177). Lines 264-269 write on --write. Test test_unreachable_sha_is_cleared_and_spec_goes_back_to_approved confirms both dry and write modes.)
- [x] PASS: Lane branch speclane/fx/B in inbox: item fx appears once, copies name no speclane/ branch, elsewhere null (scripts/item_state.py:410-412 — refs loop skips refs/heads/speclane/ so lane branches (with or without worktrees) are never scanned as copies. Test test_lane_branches_are_never_copies confirms: copies list only the base branch; elsewhere is None.)
- [x] PASS: item_state.py --inbox from lane worktree refuses; single-spec refuses unmerged lane (scripts/item_state.py:402-404 — scan() raises Error('run this from the session worktree, not a lane worktree') when current branch starts with 'speclane/'. skills/execute/SKILL.md:508-511 — single-spec checks for unmerged trailer commits on lane branch. Tests test_refuses_inside_a_lane_worktree and test_single_spec_refuses_unmerged_lane confirm both.)
- [x] PASS: approved_by: lead survives --write when status changes (skills/execute/SKILL.md:266-268 — write uses re.sub on status: and commits: lines only, so approved_by: is untouched. Test test_approved_by_survives_write confirms: after write that changes status to committed, approved_by remains 'lead'.)
- [x] PASS: python3 -m unittest discover -s tests/scripts exits 0 (Ran 142 tests in 78.854s — OK)
- [x] PASS: python3 -m unittest tests/static_test.py exits 0 (Ran 10 tests in 0.042s — OK)
