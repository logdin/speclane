---
id: SPEC-002
title: Lane helper heredoc and its tests
priority: P0
lane: A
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
