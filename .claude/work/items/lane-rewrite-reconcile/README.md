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
