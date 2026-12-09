---
id: SPEC-001
title: Config flows lead setting
priority: P0
lane: A
depends_on: []
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`load_config` (`scripts/item_state.py:246`) accepts only `waive` and `run` under `flows.<type>`, and the schema says "Only waive and run for now". ADR-0006 needs a per-type opt-in, `flows.<type>.lead`. Which types may set it comes from data: a type whose `flows.json` entry has a non-empty `leadable` list (today `feature` and `refactor`). Nothing in this spec names a type. `flows.json` itself does not change (ADR-0007 decision 6). Plan: `context/PLAN.md` Decision 15.

**Related**: `tests/static_test.py` `test_schema_flows_match_flows_json` (pattern for the new static test); `tests/check_examples.py` `check()`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `load_config`: accept `lead` (boolean) for types with `leadable`; error texts name `waive, run and lead` |
| MODIFY | `schema/speclane.schema.json` | `$defs.flowLead` = full copy of `$defs.flow` plus `lead: boolean`; used by types with `leadable`; drop "Only waive and run" |
| MODIFY | `docs/config.md` | `lead` row in the `flows` table, linking ADR-0006 |
| MODIFY | `tests/scripts/test_item_state.py` | Config cases |
| MODIFY | `tests/static_test.py` | `flowLead` types equal `leadable` types |
| TEST   | `tests/check_examples.py` | Existing — validates examples against the schema |

## Interfaces

- `flows.<type>.lead`: `true` | `false`, default `false`.
- Errors (pre-flight, `item_state.py` exit 1): `flows.<type>.lead: <type> has no leadable phases (flows.json)`; non-boolean: `flows.<type>.lead: must be true or false`; unknown key: `flows.<type>.<k>: unknown setting (only waive, run and lead)` (and the non-object message names `waive, run and/or lead`).
- `load_config` returns `flows` unchanged in shape (the dict, now possibly with `lead`).

## Acceptance

### Functional
- [ ] **Given** `.claude/speclane.json` `{"flows": {"feature": {"lead": true}}}`, and separately `{"flows": {"refactor": {"lead": false}}}`, **When** `item_state.py` runs, **Then** it exits 0.
- [ ] **Given** `flows.bug.lead: true`, **Then** `item_state.py` exits 1 with `flows.bug.lead: bug has no leadable phases (flows.json)`; **given** `flows.feature.lead: "yes"`, it exits 1 with an error containing `must be true or false`.
- [ ] **Given** `flows.feature.foo: 1`, **Then** it exits 1 with an error containing `waive, run and lead`.
- [ ] **Given** an inline config, **When** `tests/check_examples.check()` validates it against the schema, **Then** `lead` is accepted under `feature` and `refactor` and rejected under `bug`.
- [ ] A static test asserts the set of `flows` properties in the schema that use `flowLead` equals the set of `flows.json` types with a non-empty `leadable`.
- [ ] `git diff --quiet main -- flows.json` exits 0 (`flows.json` is unchanged; an acceptance command, not a static test, because CI's shallow checkout has no `main` and later `flows.json` changes must stay possible).
- [ ] `docs/config.md` documents `lead` in the `flows` table with a link to `adr/0006-lead-owns-delivery-after-doc-set-acceptance.md`; `git grep -n "Only waive and run" schema docs` prints nothing.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
