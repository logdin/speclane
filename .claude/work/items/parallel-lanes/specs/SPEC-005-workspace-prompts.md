---
id: SPEC-005
title: Workspace-aware prompts and §5 worktree rules
priority: P0
lane: B
depends_on: []
status: done
commits: [4a700947910b92ad530bb1c886827dfc915c94c3]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

In wave mode each lane's agents work in a lane worktree, while the item folder (specs, README, context) stays in the main tree, usually uncommitted (plan Decision 4). A subagent's Bash cwd resets between calls and relative file-tool paths resolve to the session root. So every prompt must name the absolute workspace, require `cd <workspace> &&` on each Bash call and absolute paths in every file tool, and pass the spec file as an absolute main-tree path. Today `workerPrompt`, `convergePrompt` and `fixPrompt` in `workflows/execute.js` (lines ~251-325) print `s.specPath` as given and assume the session's tree. `agents/converge.md` allows only bare `git show/log/blame/diff` and grades "at the current HEAD". Workers sharing one `.git` can hit `index.lock`/`packed-refs.lock` races, so commits use `-c gc.auto=0 -c maintenance.auto=false` and retry once on a lock error (Decision 6). Without a `workspace` on a lane, every prompt is byte-identical to today.

**Related**: `ITEMS_RULE` and `contractNote` in `workflows/execute.js`; `skills/execute/SKILL.md` §5 (Worker contract)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `workflows/execute.js` | Worker, converge and fix prompts read `lane.workspace` when present |
| MODIFY | `agents/converge.md` | Grade at the workspace's HEAD when one is given; allow `git -C <workspace>` |
| MODIFY | `skills/execute/SKILL.md` | §5: worktree rules (cd/absolute paths, gc flags, one retry on a lock error) |
| MODIFY | `tests/workflow/execute.test.mjs` | Prompt cases with and without `workspace` |
| TEST   | `tests/static_test.py` | Existing — checks the §5 commit line and agent pins |

## Interfaces

```js
// args.lanes[i], optional new field; specs[].specPath is absolute when workspace is set
{ lane, worker, dependsOn, workspace?: '/abs/.speclane/worktrees/<item>/<lane>', specs: [...] }
```

With `workspace` set, each of the three prompts contains: the absolute workspace; the instruction "run every Bash command as `cd <workspace> && …`; use absolute paths in Read/Edit/Write/Glob/Grep"; that spec and context files are read from the paths given (main tree) while code is edited and committed only inside the workspace; and the commit form `git -c gc.auto=0 -c maintenance.auto=false commit --only …`, retried once on an `index.lock` or `packed-refs.lock` error. The converge prompt also says to grade at the workspace's HEAD, with `git -C <workspace>`.

## Acceptance

### Functional
- [ ] **Given** lanes without `workspace`, **When** every existing scenario in `tests/workflow/execute.test.mjs` runs, **Then** all pass unchanged, and a new scenario asserts the worker prompt contains neither `cd ` nor `gc.auto`.
- [ ] **Given** a lane with `workspace: "/w/A"` and `specPath: "/m/.claude/work/items/x/specs/SPEC-001-a.md"`, **Then** the worker, converge and fix prompts each contain `/w/A`, that spec path, and `cd /w/A &&`.
- [ ] **Given** the same lane, **Then** the worker and fix prompts contain `gc.auto=0` and `maintenance.auto=false` and mention one retry on `index.lock`.
- [ ] **Given** `agents/converge.md`, **Then** its read-only rules allow `git -C <workspace>` forms of `show/log/blame/diff`, and its procedure says to grade at the workspace's HEAD when the prompt names one; it still forbids edit, stage, commit, checkout, reset and restore.
- [ ] **Given** `skills/execute/SKILL.md` §5, **Then** it states the worktree rules above, and the existing line `git commit --only -F <msgfile> -- <every new, modified, deleted, old and new path>` is still present.

### Tests
- [ ] `node tests/workflow/execute.test.mjs` prints a summary line ending `0 failed`

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: No-workspace lanes: existing tests pass unchanged; new scenario asserts worker prompt lacks 'cd ' and 'gc.auto' (tests/workflow/execute.test.mjs:297-304 (workspace/1 scenario); all 39 tests pass with 0 failed; SPEC-005 commit diff shows only additions to the test file, no existing scenario was modified)
- [x] PASS: Workspace lane: worker, converge and fix prompts each contain the workspace path, the spec path, and 'cd /w/A &&' (workflows/execute.js:266-277 (wsRules, wsCommit), :289-291 (workerPrompt), :322-323 (convergePrompt), :343-353 (fixPrompt); confirmed by test workspace/2 at tests/workflow/execute.test.mjs:306-317 which passes)
- [x] PASS: Worker and fix prompts contain gc.auto=0, maintenance.auto=false and mention one retry on index.lock (workflows/execute.js:274-277 (wsCommit returns gc flags and retry text); worker prompt includes wsCommit at :291, fix prompt at :353; test workspace/2 lines 314-315 assert gc.auto=0, maintenance.auto=false, index.lock, 'retry it once' for both worker and fix labels)
- [x] PASS: agents/converge.md allows git -C <workspace> forms, grades at workspace HEAD, still forbids edit/stage/commit/checkout/reset/restore (agents/converge.md:18 allows 'git -C <workspace> ... forms when the prompt names a workspace'; :23 and :36 say grade at workspace HEAD; :21 forbids 'edit, write, stage, commit, check out, reset, restore, or set work aside')
- [x] PASS: skills/execute/SKILL.md section 5 states worktree rules; existing commit line still present (skills/execute/SKILL.md:330 'git commit --only -F <msgfile> -- <every new, modified, deleted, old and new path>'; :348-352 worktree rules: cd <workspace>, absolute paths, gc.auto=0, maintenance.auto=false, one retry on index.lock/packed-refs.lock, grader at workspace HEAD)
- [x] PASS: node tests/workflow/execute.test.mjs prints summary ending '0 failed' (Test output: 'execute.test.mjs: 39 passed, 0 failed')
- [x] PASS: python3 -m unittest tests/static_test.py exits 0 (Test output: 'Ran 10 tests in 0.038s OK')
