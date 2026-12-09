---
id: SPEC-015
title: Finalize gate accepts deferred
priority: P0
lane: D
depends_on: [SPEC-014]
status: done
commits: [4ccebc2d127e92f892f46cb6f8d0f9f7026de57d]
converge: pass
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
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Finalize script exits 0 with one done and one deferred spec (no trailer), output lists deferred: [{spec, reason}] (skills/finalize/SKILL.md:91-96 (deferred handling with continue); line 77 (deferred key in output); test_done_and_deferred_passes_and_lists_deferred at tests/scripts/test_scripts.py:1082)
- [x] PASS: Exits 1 with undefer remedy when a deferred spec has a trailer commit; exits 1 when no spec is done (skills/finalize/SKILL.md:92-94 (deferred with commits -> notDone with remedy message); lines 110-111 (no spec done -> error); tests at test_scripts.py:1097 and 1108)
- [x] PASS: Changed-file collection and reviewer groups exclude deferred specs (skills/finalize/SKILL.md:96 (continue skips deferred before entering specs dict used by lines 116-130); test_done_and_deferred_passes_and_lists_deferred asserts only done spec in groups and files at test_scripts.py:1093-1095)
- [x] PASS: Report template has a ## Deferred specs table and says to omit it when deferred is empty (skills/finalize/SKILL.md:229-235 (## Deferred specs section with Spec/Title/Reason table and omit instruction); test_report_template_has_deferred_section at test_scripts.py:1116)
- [x] PASS: FinalizeGate gains the three cases above; existing cases and the finalize harness pass unchanged (tests/scripts/test_scripts.py:1082-1120 (four new tests in FinalizeGate); tests/run.sh exits 0 with 236 embedded script tests and 9 finalize harness tests all passing)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 17 static OK, 41 execute OK, 9 finalize OK, 236 embedded scripts OK, all examples PASS, exit code 0)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: Validation passed with warnings (missing icon/author only, no errors))
