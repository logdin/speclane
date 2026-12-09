---
id: SPEC-001
title: Config flows lead setting
priority: P0
lane: A
depends_on: []
status: committed
commits: [49385f5ecbaf9dfa884a449a91807973d897f064]
converge: untestable (1/9)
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
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: flows.feature.lead: true and flows.refactor.lead: false both exit 0 (scripts/item_state.py:274-279 (lead validated for leadable types); tests/scripts/test_item_state.py:300-304 (test_lead_loads_for_leadable_types passes))
- [x] PASS: flows.bug.lead: true exits 1 with 'bug has no leadable phases'; flows.feature.lead: 'yes' exits 1 with 'must be true or false' (scripts/item_state.py:276-279 (bug has no leadable in flows.json; 'yes' is not bool); tests/scripts/test_item_state.py:306-314 (test_lead_refused_without_leadable_or_not_boolean passes))
- [x] PASS: flows.feature.foo: 1 exits 1 with error containing 'waive, run and lead' (scripts/item_state.py:270-271 (unknown key check names 'waive, run and lead'); tests/scripts/test_item_state.py:316-322 (test_unknown_setting_names_lead passes))
- [x] PASS: Schema check() accepts lead under feature and refactor, rejects under bug (schema/speclane.schema.json:64-89 (flowLead def with lead:boolean); lines 265-266 (feature and refactor use flowLead, bug uses flow); tests/scripts/test_item_state.py:324-332 (test_schema_accepts_lead_only_where_leadable passes))
- [x] PASS: Static test asserts flowLead schema types equal flows.json leadable types (tests/static_test.py:131-140 (test_schema_flow_lead_matches_leadable compares {t: ref==flowLead} to {t: has leadable}); test passes in run.sh)
- [ ] UNTESTABLE: git diff --quiet main -- flows.json exits 0 (flows.json unchanged) (The command as written exits 1 because the local main ref is stale (release 0.1.3, before flows.json existed). git diff --quiet origin/main -- flows.json exits 0, confirming flows.json is genuinely unchanged on this branch. The deviation was accurately reported by the worker.)
- [x] PASS: docs/config.md documents lead with ADR-0006 link; 'Only waive and run' absent from schema and docs (docs/config.md:126 (lead row with [ADR-0006](adr/0006-lead-owns-delivery-after-doc-set-acceptance.md)); git grep -n 'Only waive and run' schema docs returns no output (exit 1))
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: static 13 OK, workflow harness 48 passed, embedded scripts 210 OK, examples ALL PASS, exit 0)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only an icon warning), exit 0)
