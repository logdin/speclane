---
id: SPEC-003
title: Lead status and spec phase
priority: P0
lane: A
depends_on: [SPEC-002]
status: done
commits: [45e16a2489f10c6e736a414ada5603d9d385144b]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Nothing reads `flows.json`'s `leadable` yet. This spec adds the item-level predicate `lead_status()` (plan Decision 5) with a fourth registry, `LEAD_RULES`, beside `CHECKS`; `flows.json` never names its entries and every rule runs. Reconcile's actor lookup (`scripts/item_state.py:408`) becomes: `TYPES[typ].actors[ph]` else the phase row's actor, and when `lead.on`, `ph` in `leadable` and the resolved actor is `human`, it becomes `lead` (Decision 6). The lead replaces only a human, so `review` (actor `agent`) keeps its actor. Hints say why lead mode is off. Inbox copies need `docs/adr/` to resolve repo ADRs (Decision 16). The `approve` row is SPEC-004.

**Related**: `scripts/item_state.py` `CHECKS` (`:51-56`), `reconcile()` (`:354`), `checkout_for_reading()` (`:532-550`, keep list `:545`); `tests/scripts/test_item_state.py` class `Typed`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `LEAD_RULES`, `accepted_plan`, `lead_status`, actor override, `lead` in output, hints, keep list + docstring, registry comment (four registries, three named by `flows.json`) |
| MODIFY | `tests/scripts/test_item_state.py` | Lead status cases |
| MODIFY | `tests/scripts/test_item_status.py` | Renders an item carrying `lead` |
| MODIFY | `tests/scripts/test_item_records.py` | `--inbox` case for a branch no worktree holds |

## Interfaces

```python
LEAD_RULES: dict[str, Callable]  # 'decide-accepted-by-human', 'full-acceptance', 'single-accepted-plan',
                                 # 'review-not-waived', 'readme-pinned'; each returns None or a why-string
def accepted_plan(resolved: list[dict]) -> str | None  # the one accepted file with '## Specification Breakdown'
def lead_status(root, item_abs, cfg, typ, records) -> dict
    # {'on': bool, 'why': str, 'leadable': [..], 'accepted': [..], 'ask_tier': [..]}; never raises
```

Order: `leadable` non-empty → `flows.<typ>.lead` true → every `LEAD_RULES` rule. Rules: decide record `exit: pass` with `accepted_by: human`; every resolved `files` entry is in `accepted_files` (Decision 4); exactly one accepted file has a Specification Breakdown (Decision 8); `review`, when in the type's flow, not waived (config or README; Decision 1); README `type` and `waivers` equal their values at the decide record's commit, i.e. `git log -1 --format=%H -- phases/decide.md` (not the record's `at:` field, which is the HEAD before it) (Decision 17). `ask_tier`: ask-tier ADRs among accepted entries (cited ADRs are added in SPEC-004). Off: `{on: false, why: 'not opted in'}` etc. Reconcile output gains `lead` for every item; lead-owned phases add `actor: 'lead'`. Spec hint with lead on: `lead: run lead-check, then init --lead`. Lead configured but off: `decide` hint `write the decide record: item_records.py write {item} decide --by human files=… accepted_by=human accepted_files=…`; `spec` hint `lead mode off ({why}): run /speclane:init {slug}`; `flows.json` hint text unchanged. `checkout_for_reading` keeps `docs/adr/`.

## Acceptance

### Functional
- [ ] **Given** lead on (`flows.feature.lead: true`, passing decide record with full acceptance of a plan, review recorded, no specs), **Then** the feature item reports `phase: spec`, `state: active`, `actor: lead`, `lead.on: true`, `lead.leadable` equal to `flows.json`'s list; a refactor item likewise.
- [ ] `LEAD_RULES` has exactly the five names above; a test registering an extra failing rule shows `lead_status` runs it; a README `type` or `waivers` changed since the decide commit gives `lead.on: false`.
- [ ] **Given** a feature with lead on stopped at `review` (no record), **Then** its output has no `actor: lead`.
- [ ] `lead.on` is false with a `why` naming the missing piece for: no config; `lead: false`; feature with `review` waived in config, and in README; no decide record; `exit: fail`; no `accepted_by`; a `files` entry not accepted; an unresolved entry; no single accepted plan. bug/chore/spike/legacy: `lead.on: false`. `lead_status` raises for none of these.
- [ ] **Given** lead configured but off, `decide`'s `why` contains `accepted_by=human` and `spec`'s `why` contains `lead mode off`.
- [ ] `item_state.py --inbox` reports the same `lead.on` for an item on a branch no worktree holds as in its worktree, with an `ADR-NNNN` entry resolved from root `docs/adr/`. Existing `test_item_state.py`/`test_item_status.py` cases pass unchanged, and a new `test_item_status.py` case renders an item with `lead`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given lead on (flows.feature.lead: true, passing decide record with full acceptance, review recorded, no specs), the feature item reports phase: spec, state: active, actor: lead, lead.on: true, lead.leadable equal to flows.json's list; a refactor item likewise. (test_item_state.py:428-438 test_lead_on_feature_and_refactor_at_spec asserts all required fields for both feature and refactor; item_state.py:762-768 implements the actor override; flows.json:19,23 declare leadable lists; tests pass (210/210).)
- [x] PASS: LEAD_RULES has exactly the five names above; a test registering an extra failing rule shows lead_status runs it; a README type or waivers changed since the decide commit gives lead.on: false. (test_item_state.py:440-454 test_rule_registry_and_an_extra_rule_runs asserts the exact five keys and the extra rule; test_item_state.py:456-464 test_readme_changed_since_the_decide_commit covers the pinned-README case; item_state.py:433-439 defines LEAD_RULES with exactly those five names.)
- [x] PASS: Given a feature with lead on stopped at review (no record), its output has no actor: lead. (test_item_state.py:466-471 test_feature_at_review_keeps_the_agent: lead is on, phase is review, state is active, and 'actor' not in out; item_state.py:764 only replaces 'human' actors, and review is actor 'agent' in flows.json:8.)
- [x] PASS: lead.on is false with a why naming the missing piece for each off case; bug/chore/spike/legacy: lead.on false; lead_status raises for none of these. (test_item_state.py:473-501 test_off_cases_name_the_missing_piece covers no config, lead false, review waived (config and README), no decide, exit fail, no accepted_by, files not accepted, unresolved, no single plan; test_item_state.py:503-512 test_other_types_are_never_led covers bug/chore/spike/legacy; item_state.py:472 catches all exceptions so lead_status never raises.)
- [x] PASS: Given lead configured but off, decide's why contains accepted_by=human and spec's why contains 'lead mode off'. (test_item_state.py:514-525 test_configured_but_off_hints: decide phase why asserted to contain 'accepted_by=human' (line 518), spec phase why asserted to contain 'lead mode off' (line 522); item_state.py:773-777 implements both hints.)
- [x] PASS: item_state.py --inbox reports the same lead.on for an item on a branch no worktree holds as in its worktree, with an ADR-NNNN entry resolved from root docs/adr/. Existing test cases pass unchanged, and a new test_item_status.py case renders an item with lead. (test_item_records.py:878-898 LeadInbox.test_lead_state_is_the_same_on_a_branch_no_worktree_holds: creates a lead item with ADR-0007 accepted, switches to an orphan branch, runs --inbox, asserts lead state matches; item_state.py:941 keeps docs/adr/ in checkout_for_reading; test_item_status.py:133-142 LeadRows.test_an_item_carrying_lead_renders is the new status view test; all 210 tests pass.)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 13 static tests OK, 48 workflow harness passed, 210 embedded scripts OK, 4/4 examples PASS; exit 0.)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only warnings about missing author and icon, no errors); exit 0.)
