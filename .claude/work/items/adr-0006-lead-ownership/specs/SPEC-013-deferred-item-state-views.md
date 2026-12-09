---
id: SPEC-013
title: Deferred status in item state and views
priority: P0
lane: D
depends_on: [SPEC-012]
status: done
commits: [0972ca9d76b266add056b015a7151da21f434238]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`item_state.py` passes `approve` and `execute` through the registered `all-approved` and `all-done` checks (`scripts/item_state.py:51-56`). ADR-0007 decision 3 foresees extending `all-done` in place for `deferred`; `flows.json` doesn't change. Plan Decision 18 adds a deliberate narrowing: at least one spec must be `done`, so an item with nothing built can't reach finalize. The inbox must show specs held only behind deferred ones as waiting on you (when nothing else can run), with the ways out, and not count deferred specs as waiting. `reconcile`'s spec fields gain `deferred_reason` (from SPEC-012's state-script output).

**Related**: `scripts/item_state.py` `CHECKS`, `finish()` (`:421`); `scripts/item_status.py` `SPEC_CLASS`; `tests/scripts/test_item_status.py` class `Rows`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `all-approved`, `all-done`, `finish()`, spec fields carry `deferred_reason` |
| MODIFY | `scripts/item_status.py` | `deferred` class; reason in note column |
| MODIFY | `tests/scripts/test_item_state.py` | Deferred cases |
| MODIFY | `tests/scripts/test_item_status.py` | Rendering case |

## Interfaces

- `all-approved`: every spec in `LATER` or `deferred` (and at least one spec).
- `all-done`: every spec `done` or `deferred`, and at least one `done`.
- Every spec deferred: `waiting-on-human`, `why` contains "every spec is deferred: undefer one or drop the item".
- Specs held only behind deferred specs, when no spec is runnable (every unfinished spec is deferred or held behind a deferred one): `waiting-on-human`, `why` e.g. "SPEC-010 waits on deferred SPEC-009 (outbox not built): defer SPEC-010 too, or undefer SPEC-009". When some other spec can still run, `execute` stays `active` (execute runs it; SPEC-012 lets later lanes run their unheld specs). This narrows the plan's wording to match Decision 18's intent.
- Item whose only unfinished specs are deferred: `phase: finalize`, `state: active`.

## Acceptance

### Functional
- [ ] `all-approved` passes with approved plus deferred specs; `all-done` passes with done plus deferred specs and at least one done, and fails with all deferred.
- [ ] `git diff --quiet main -- flows.json` exits 0 (an acceptance command, not a static test).
- [ ] All specs deferred gives `waiting-on-human` with "every spec is deferred" in `why`.
- [ ] A spec held only behind a deferred one, with no other spec runnable, gives `waiting-on-human` naming the deferred spec, its reason, and both ways out.
- [ ] **Given** one spec held behind a deferred spec and another approved spec that can run, **Then** `execute` is `active`, not `waiting-on-human`.
- [ ] An item whose unfinished specs are all deferred reports `phase: finalize`, `state: active`, and `--inbox` lists it as ready to run.
- [ ] `item_status.py` renders a `deferred` spec with its own class and shows `deferred_reason`; existing `test_item_state.py` and `test_item_status.py` cases pass unchanged.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: all-approved passes with approved plus deferred specs; all-done passes with done plus deferred specs and at least one done, and fails with all deferred (scripts/item_state.py:57-61 (CHECKS lambdas); tests/scripts/test_item_state.py:738-749 (Deferred.test_checks))
- [x] PASS: git diff --quiet main -- flows.json exits 0 (Ran `git diff --quiet main -- flows.json` in the worktree, exit code 0)
- [x] PASS: All specs deferred gives waiting-on-human with 'every spec is deferred' in why (scripts/item_state.py:823 (deferred_hold returns the message); tests/scripts/test_item_state.py:757-763 (test_every_spec_deferred_waits_on_you))
- [x] PASS: A spec held only behind a deferred one, with no other spec runnable, gives waiting-on-human naming the deferred spec, its reason, and both ways out (scripts/item_state.py:825-838 (deferred_hold builds the message); tests/scripts/test_item_state.py:765-772 (test_held_only_behind_deferred_waits_on_you verifies the full message text))
- [x] PASS: Given one spec held behind a deferred spec and another approved spec that can run, execute is active not waiting-on-human (scripts/item_state.py:831 (any(k not in behind for k in unfinished) returns None); tests/scripts/test_item_state.py:774-779 (test_another_runnable_spec_keeps_execute_active))
- [x] PASS: An item whose unfinished specs are all deferred reports phase: finalize, state: active, and --inbox lists it as ready to run (scripts/item_state.py:60-61 (all-done passes for done+deferred with at least one done); tests/scripts/test_item_state.py:781-788 (test_only_deferred_left_goes_to_finalize_and_inbox))
- [x] PASS: item_status.py renders a deferred spec with its own class and shows deferred_reason; existing test cases pass unchanged (scripts/item_status.py:35 (SPEC_CLASS includes deferred), :153-154 (spec_note), :190 (CSS .spec.deferred); tests/scripts/test_item_status.py:158-166 (test_deferred_spec_has_its_class_and_reason); all 236 tests pass)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 236 tests OK, exit code 0)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: Validation passed with warnings, exit code 0)
