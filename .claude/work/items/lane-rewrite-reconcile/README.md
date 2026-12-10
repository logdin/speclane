---
type: bug
---
# Rewritten spec SHAs and main-tree commits during a wave

> **Slug**: `lane-rewrite-reconcile`
> **Plan**: `.claude/work/plans/lane-rewrite-reconcile.md` (copied to `context/PLAN.md`)
> **Issue**: none filed
> **Created**: 2026-12-09

---

## Overview

Fixes the critical finding of the parallel-lanes review. A `done` spec whose recorded commits are rewritten (a rebase of a lane branch or of the item branch) reconciles back to `approved` and is graded again but never rebuilt. A commit on the main tree's branch to a path a running lane owns doesn't stop the wave. Reconcile now matches a rewritten commit by its `Spec:` trailer and patch-id or subject, and the lane helper stops the wave with `main-moved`, naming the path and the lane.

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Rewritten-sha match | Spec trailer, then patch-id (any reachable trailer commit), then subject (unrecorded ones only), one to one; pruned objects, `draft` and `deferred` keep today's behaviour (plan D1, D2) | Keeps done specs done across rebases without a format change |
| Outside main commits | `baseline` records HEAD and branch; the helper's own merges are left out; per-commit first-parent paths; rewound branches count (plan D4) | Catches commits, merge-commit edits and resets during a wave |
| Owned paths | `## Files` of the lane's specs plus its branch diff, for the wave's lanes only (plan D3) | No false stops from lanes outside the wave |
| Recovery | Ticking `main-moved` accepts the lane as graded; whole wave stops (plan D5, your decisions) | As approved |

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
| A | SPEC-001 | default | — |
| B | SPEC-002 | default | A |

## Specifications

<!-- Status here is a summary of each spec's frontmatter, which is reconciled from `Spec:` trailers in git. -->

| ID | Title | Lane | Depends on | Status |
|----|-------|------|------------|--------|
| [SPEC-001](specs/SPEC-001-regression-tests.md) | Regression tests for rewritten spec SHAs and main commits during a wave | A | — | approved |
| [SPEC-002](specs/SPEC-002-fix-rewrites-and-main-moved.md) | Match rewritten SHAs in reconcile; stop the wave on outside main commits | B | SPEC-001 | approved |

---

## Reports

| File | Written by |
|------|-----------|
| `reports/handoff-check.md` | /speclane:init (speclane:handoff-check findings, before approval) |
| `reports/deviations.md` | lane workers, whenever they depart from a spec |
| `reports/validation-{date}.md` | /speclane:finalize |
