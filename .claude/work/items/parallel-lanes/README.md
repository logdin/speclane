# Parallel Lanes (waves)

> **Slug**: `parallel-lanes`
> **Plan**: `.claude/work/plans/parallel-lanes.md` (copied to `context/PLAN.md`)
> **Issue**: none filed
> **Created**: 2026-12-08

---

## Overview

Lets `/speclane:execute` run independent lanes at the same time, each in its own local git worktree, in waves that the skill plans and runs. Between waves the skill merges each lane (never rebases), runs the project's checks, and records state. A lane is finished only when converge passed, its branch merged, and the post-merge check passed. With `maxParallelLanes` unset or `1`, a run behaves exactly as today.

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Opt-in | `maxParallelLanes` (integer ≥ 1, default 1); new keys are emitted only when set | It is the feature flag; dry-run output stays byte-identical when off |
| Scheduling | Waves planned by the skill, one `execute-lanes` call per wave | Every git write stays in the skill's scripts; a conflict becomes a question between waves |
| Worktrees | `.speclane/worktrees/<item>/<lane>` on branch `speclane/<item>/<lane>`, excluded via `info/exclude` | Inside the project (no per-folder permission), outside `.claude/` (no per-edit approval) |
| Spec paths | Absolute main-tree paths for spec, contract and context files; code edits in the worktree | The item folder is usually uncommitted during a run |
| Wave membership (rule 6) | Greedy in lane order; lanes whose `## Files` intersect wait for the next wave | Derived-file collisions surface as merge conflicts, which the user resolves |
| Merge | Fast-forward or a merge commit with no `Spec:` trailer; never rebase | Recorded shas and trailers stay valid |
| Finished | converge pass + merged + post-merge check passed (check skipped on fast-forward) | Nothing is `done` or depended on before it is on the session branch |
| Stops | conflict, dirty-overlap, wrong-branch or failed check stop before the next wave, keep the worktree, and append a `questions.md` entry | The stop shows in the inbox as waiting on you |
| Inbox | `item_state.py` skips `refs/heads/speclane/` and refuses to scan from inside a lane worktree | An item never shows once per lane |
| Lane helper | A heredoc in the execute skill with its own delimiter (`LANEEOF`) | `item_state.py` runs the first `PYEOF` heredoc |
| Outbox events | SPEC-009, draft until ADR-0005's outbox writer is on main | v1 ships without them |

---

## Lanes

<!-- A lane is the specs one worker implements in sequence, keeping its context.
     Lanes run one at a time, in dependency order. Rules (/speclane:init enforces them; pre-flight re-checks):
       1. Specs within a lane are ordered so their depends_on are satisfied.
       2. A lane depends on every lane that holds a dependency of one of its specs.
       3. A spec that another lane depends on must be the LAST spec in its lane.
       4. The lane graph must be acyclic. Split lanes until it is.
       5. Worker = sonnet only when every spec in the lane is mechanical; otherwise default. -->

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004 | default | — |
| B | SPEC-005, SPEC-006 | default | — |
| C | SPEC-007 | default | A, B |
| D | SPEC-008 | default | C |
| E | SPEC-009 | default | C |

## Specifications

<!-- Status here is a summary of each spec's frontmatter, which is reconciled from `Spec:` trailers in git. -->

| ID | Title | Lane | Depends on | Status |
|----|-------|------|------------|--------|
| [SPEC-001](specs/SPEC-001-config-keys.md) | Config keys maxParallelLanes, worktreeDir, commands.setup | A | — | draft |
| [SPEC-002](specs/SPEC-002-lane-helper.md) | Lane helper heredoc and its tests | A | SPEC-001 | draft |
| [SPEC-003](specs/SPEC-003-reconcile-lane-branches.md) | Reconcile across lane branches, refusals, inbox exclusion | A | SPEC-002 | draft |
| [SPEC-004](specs/SPEC-004-wave-planning.md) | Rule 6 and wave planning in the state script | A | SPEC-003 | draft |
| [SPEC-005](specs/SPEC-005-workspace-prompts.md) | Workspace-aware prompts and §5 worktree rules | B | — | draft |
| [SPEC-006](specs/SPEC-006-workflow-wave-mode.md) | execute.js wave mode and identity checks | B | SPEC-005 | draft |
| [SPEC-007](specs/SPEC-007-skill-wave-loop.md) | Skill wave loop, merge gating and stop questions | C | SPEC-004, SPEC-006 | draft |
| [SPEC-008](specs/SPEC-008-docs.md) | Docs, plugin description and CHANGELOG | D | SPEC-007 | draft |
| [SPEC-009](specs/SPEC-009-lane-events.md) | Emit lane events to the outbox (ADR-0005) | E | SPEC-007 | draft |

---

## Reports

| File | Written by |
|------|-----------|
| `reports/handoff-check.md` | /speclane:init (speclane:handoff-check findings, before approval) |
| `reports/deviations.md` | lane workers, whenever they depart from a spec |
| `reports/validation-{date}.md` | /speclane:finalize |
