---
id: SPEC-015
title: Finalize gate accepts deferred
priority: P0
lane: D
depends_on: [SPEC-014]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Finalize's done gate passes only when every spec is `done` (`skills/finalize/SKILL.md` ~`:95-100`, exit 1 ~`:129`). Plan Decision 18: it passes a `deferred` spec with no trailer commit, fails one with commits (with the remedy), and needs at least one `done` spec. Reviewers and changed-file collection skip deferred specs, and the validation report lists them.

**Related**: `tests/scripts/test_scripts.py` class `FinalizeGate`; `workflows/finalize.js` (reads the script output; unchanged)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/finalize/SKILL.md` | Finalize script gate, grouping, file collection, `deferred` output; report template `## Deferred specs` |
| MODIFY | `tests/scripts/test_scripts.py` | `FinalizeGate` cases |
| TEST   | `tests/workflow/finalize.test.mjs` | Existing — harness unchanged |

## Interfaces

- Script output gains `deferred: [{"spec": "SPEC-NNN", "reason": "<deferred_reason>"}]` (empty list when none).
- Gate: exit 0 when every spec is `done` or `deferred` without a trailer commit, and at least one is `done`. Exit 1 when a deferred spec has a trailer commit ("SPEC-009 was deferred but has commits: undefer it, approve it, then execute") or when nothing is `done`.
- Report template: `## Deferred specs` table (Spec, Title, Reason) filled from `deferred`, omitted when empty.

## Acceptance

### Functional
- [ ] The finalize script exits 0 with one `done` and one `deferred` spec (no trailer), and its output lists `deferred: [{spec, reason}]`.
- [ ] It exits 1, with the undefer remedy in its error, when a deferred spec has a trailer commit; and exits 1 when no spec is `done`.
- [ ] Changed-file collection and reviewer groups exclude deferred specs.
- [ ] The report template has a `## Deferred specs` table and says to omit it when `deferred` is empty.
- [ ] `FinalizeGate` gains the three cases above; existing cases and the finalize harness pass unchanged.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
