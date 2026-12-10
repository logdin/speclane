# Plan Review: .claude/work/plans/lane-rewrite-reconcile.md (revision 1)

**Date**: 2026-12-09 | **Agents**: architecture (general-purpose), code-quality (general-purpose). Fan-out: synchronous `Agent` calls (fallback path), no model overrides.

## Summary

| Reviewer (name / agent) | Verdict | Critical | Warnings |
|-------|---------|----------|----------|
| architecture / general-purpose | APPROVE_WITH_CHANGES | 0 | 6 |
| code-quality / general-purpose | APPROVE_WITH_CHANGES | 0 | 6 |

**Overall Verdict**: APPROVE_WITH_CHANGES

Both reviewers ran the repro in a scratch copy of f359159: the 4 regression tests failed and the 2 control tests passed, as the plan said. Both confirmed:
- The state script is the first `PYEOF` heredoc.
- `item_state.py` reads only `specs` and `laneTable`.
- §8 takes any stop result string.
- The wave loop makes no commit on the target branch between `baseline` and the merges.

## Consolidated Action Items

### 🔴 Critical (Must Address)
None.

### 🟡 Warnings (Should Address), all taken in revision 2
1. **Advancing `state['head']` after each merge hides an outside commit from later lanes.** Keep `head` fixed and leave out the helper's own merges. Add a test for a commit that lands between two merges. (architecture)
2. **`--no-merges` misses edits made inside a merge commit; renames away from a lane path slip through.** Use each commit's first-parent diff with `--no-renames`. (both)
3. **A rewound or rewritten target branch isn't detected** (`head` is not an ancestor of HEAD). (both)
4. **"Every lane with a branch" goes beyond the wave**, so a stale lane can stop an unrelated wave. Scope `compare` to the wave's lanes. (both)
5. **Replacement for `draft`/`deferred` specs relies on a forward pass that never records their commits.** Write the replacement explicitly, and keep today's behaviour for those two. (both)
6. **Candidates exclude recorded commits**, so the backup-branch case (both SHAs recorded, then the old one goes) still moves the spec back. Let patch-id match recorded commits. (both)
7. **The tests don't pin Decision 1**: a trailer-only match would pass them. Add patch-id-only, unmatched-candidate and `rewritten`-key assertions. (code-quality)
8. **No test that the wave's own merges don't trigger the check.** (architecture)
9. **Order of checks in `merge` and `compare` unspecified** (`wrong-branch` before `main-moved`; `moved` vs `ambiguous`; deterministic order). (code-quality)
10. **Recovery from `main-moved` merges without re-grading.** State this plainly. (both; now under "Needs your decision")
11. **Scope checks by merge base don't fit serial mode.** Scope them by trailer, and require the test file unchanged since SPEC-001. (code-quality)

### 🟢 Suggestions, taken in revision 2
- Name the item-branch rebase as the usual trigger, and test it.
- State each failing test's expected assertion in SPEC-001.
- Use an atomic `save()`.
- Store `head_branch`.
- Handle a stale `head` outside a run.
- Treat a `## Files` entry ending in `/` as a prefix.
- Fix the doc drift: the runbook prune note at line 139, and the §7, §8 and §9 lists.
- Keep `compare` at `ok: true`.
- "Two weeks" understates how long objects live after a rebase. Revision 2 says reflog expiry plus gc.

## Open Questions (answered in revision 2)
- **Stop the whole wave or only the hit lane?** The whole wave, as the brief asked and as `ambiguous` does ("Needs your decision" 2).
- **Re-grade after `main-moved`, or accept as graded?** Accept as graded, with revert or fix-in-worktree as the alternatives ("Needs your decision" 1).
- **Should lanes outside the wave be checked?** No. They're checked when they merge (Decision 3).
- **Directory entries in `## Files`?** An entry ending in `/` matches as a prefix (Decision 3).
- **A stateless check in `merge`** (non-trailer commits in `<lane base>..HEAD`)? Not chosen. Every re-run would stop again on the same commit, because there's no way to acknowledge it. A baseline per wave gives that acknowledgement for free.
