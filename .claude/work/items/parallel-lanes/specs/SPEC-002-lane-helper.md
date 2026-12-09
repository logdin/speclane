---
id: SPEC-002
title: Lane helper heredoc and its tests
priority: P0
lane: A
depends_on: [SPEC-001]
status: done
commits: [12bc3d928e2152f4d370159d2ea98416260079bb]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Every git write in a parallel run happens in the skill's scripts, between waves (plan Decisions 2, 6, 8, 9, 11, 13). This spec adds the lane helper that does them, as a new heredoc in `skills/execute/SKILL.md` placed **after** the four existing ones and delimited `<<'LANEEOF'` … `LANEEOF`. Two readers depend on that: `scripts/item_state.py:191-196` runs the first `<<'PYEOF'` heredoc as the state script, and `tests/scripts/test_scripts.py:27-28` unpacks the `PYEOF` heredocs by position. A separate delimiter leaves both untouched; the tests load the helper by its delimiter. No skill section calls the helper yet (SPEC-007 does). One helper with many subcommands is one spec because it is one script with one test file; the subcommands share state and fixtures.

State lives in `$(git rev-parse --git-common-dir)/speclane/<item>.json` (merge target branch, baseline). Worktrees are `<root>/<worktreeDir>/<item>/<lane>` on branch `speclane/<item>/<lane>`, with `worktreeDir` from SPEC-001 (default `.speclane/worktrees`).

**Related**: the state script's `fm()` and `## Files` parsing in `skills/execute/SKILL.md` §1; `tests/scripts/test_scripts.py` `Repo` fixture

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | New heredoc (`LANEEOF`), after §8; one paragraph on how it is run |
| CREATE | `tests/scripts/test_lanes.py` | Scratch-repo tests for every subcommand |
| TEST   | `tests/scripts/test_scripts.py` | Existing — breaks if a `PYEOF` heredoc is added or reordered |
| TEST   | `tests/scripts/test_item_state.py` | Existing — breaks if the first `PYEOF` heredoc changes |

## Interfaces

Run from the repo root: `python3 -I - "{workDir}/items/{item}" <cmd> [<lane>] [--force] <<'LANEEOF'`. JSON on stdout; exit 0 when `ok`, else 1.

```
create   <item> <lane>          -> { ok, path, branch, base, target, reused, merged, setup: { ran, ok, tail } }
merge    <item> <lane>          -> { ok, result: "ff"|"merge"|"conflict"|"dirty-overlap"|"wrong-branch", head, paths }
remove   <item> <lane> [--force]-> { ok, removed, cleared: [specId] }
prune    <item> [--force]       -> { ok, removed: [lane], cleared: [specId] }
status   <item>                 -> { ok, lanes: [{ lane, path, branch, exists, merged, ahead }] }
baseline <item>                 -> { ok, entries }
compare  <item>                 -> { ok, changed: [{ path, lane }] }     # lane is null when unattributed
```

- `create`: base = HEAD of the main tree's branch; records it as `target` on first create; adds `/<worktreeDir>/` to `<common-dir>/info/exclude` once; runs `commands.setup` (`run` of the string or object form) in the new worktree with `cwd` = the worktree, writes a marker in the worktree's git dir only on success; a reused worktree without the marker re-runs setup; a branch already merged into HEAD returns `merged: true` and creates nothing.
- `merge`: `wrong-branch` if the main tree's branch differs from `target`; `dirty-overlap` (no merge attempted) when dirty main-tree paths intersect `git diff --name-only HEAD...<branch>`; else `git merge --ff` with message `speclane: merge lane <X> of <item>`; on failure, `git merge --abort` only if `MERGE_HEAD` exists, result `conflict`.
- `remove`/`prune`: refuse a branch with commits not in HEAD unless `--force`; with `--force`, `cleared` names the specs whose recorded shas exist only on that branch.
- `baseline`/`compare`: `git status --porcelain -z` plus blob hashes of dirty files, excluding `{workDir}/items/<item>/`; `compare` attributes each new or changed path to the lane whose specs' `## Files` contain it (`os.path.normpath` on both sides).

## Acceptance

### Functional
- [ ] **Given** `create` run twice for one lane, **Then** the second returns `reused: true`; **given** setup killed before its marker was written, **Then** the next `create` re-runs setup; **given** a lane branch already merged into HEAD, **Then** `create` returns `merged: true` and adds no worktree.
- [ ] **Given** a lane branch that conflicts with HEAD, **When** `merge` runs, **Then** it returns `conflict` and afterwards `git status` shows no merge in progress; **given** a dirty main-tree file that the lane also changed, **Then** `merge` returns `dirty-overlap` and `MERGE_HEAD` never existed.
- [ ] **Given** the main tree switched to another branch after `create`, **When** `merge` runs, **Then** it returns `wrong-branch` and HEAD is unchanged; **given** a lane whose branch is a descendant of HEAD, **Then** it returns `ff` and HEAD equals the lane tip; otherwise a clean merge returns `merge` and the merge commit has no `Spec:` trailer.
- [ ] **Given** a lane branch with a commit not in HEAD, **When** `remove` runs without `--force`, **Then** it refuses and the branch and worktree remain; with `--force` it removes both and lists the affected spec in `cleared`.
- [ ] **Given** a baseline, then one new change in a path listed in lane B's specs' `## Files` and one in an unlisted path, **When** `compare` runs, **Then** it returns the first with `lane: "B"` and the second with `lane: null`.
- [ ] **Given** the item's `README.md` and specs were changed after the baseline, **Then** `compare` reports neither; **and** `item_state.state_script()` still returns the state script (its text starts with `import json, os, re, subprocess, sys`).

### Tests
- [ ] `python3 -m unittest discover -s tests/scripts -p test_lanes.py` exits 0 and runs at least 8 tests
- [ ] `python3 -m unittest discover -s tests/scripts` exits 0

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: create returns reused:true on second call, re-runs setup when marker removed, returns merged:true for already-merged branch (skills/execute/SKILL.md:719-739 (merged check, reused check, marker logic); tests/scripts/test_lanes.py:42-96 (test_create_then_reuse_and_exclude_once, test_setup_runs_once_and_reruns_without_marker, test_already_merged_branch_creates_nothing))
- [x] PASS: merge returns conflict with no merge in progress afterwards; dirty-overlap returns without MERGE_HEAD ever existing (skills/execute/SKILL.md:747-755 (dirty-overlap check before merge, conflict abort with MERGE_HEAD guard); tests/scripts/test_lanes.py:126-150 (test_conflict_is_aborted, test_dirty_overlap_attempts_no_merge))
- [x] PASS: merge returns wrong-branch when main tree is on a different branch; ff when lane is descendant of HEAD; merge with no Spec trailer otherwise (skills/execute/SKILL.md:743-758 (wrong-branch guard, ff vs merge result, merge message without Spec trailer); tests/scripts/test_lanes.py:107-124,152-160 (test_fast_forward, test_real_merge_has_no_spec_trailer, test_wrong_branch))
- [x] PASS: remove refuses unmerged branch without --force (branch and worktree remain); --force removes both and lists affected spec in cleared (skills/execute/SKILL.md:678-697 (remove function: ahead check, force logic, cleared computation); tests/scripts/test_lanes.py:164-176 (test_remove_refuses_unmerged_then_force_clears))
- [x] PASS: compare attributes a changed path listed in lane B's ## Files to lane B, and an unlisted path to lane null (skills/execute/SKILL.md:783-787 (owners dict built from specs' files with normpath, attribution picks single-owner lane or null); tests/scripts/test_lanes.py:202-214 (test_compare_attributes_changes_to_lanes))
- [x] PASS: compare reports neither item README.md nor specs changes; item_state.state_script() still returns the state script starting with 'import json, os, re, subprocess, sys' (skills/execute/SKILL.md:706 (snapshot skips item_rel); tests/scripts/test_lanes.py:210-214 (README and spec edits excluded from compare output); tests/scripts/test_lanes.py:233-241 (test_state_script_is_still_the_first_pyeof_heredoc confirms state_script starts correctly and LANEEOF comes after PYEOF heredocs))
- [x] PASS: python3 -m unittest discover -s tests/scripts -p test_lanes.py exits 0 and runs at least 8 tests (Ran 18 tests in 7.835s, OK, exit 0)
- [x] PASS: python3 -m unittest discover -s tests/scripts exits 0 (Ran 142 tests in 77.755s, OK, exit 0)
- [x] PASS: python3 -m unittest tests/static_test.py exits 0 (Ran 10 tests in 0.046s, OK, exit 0)
