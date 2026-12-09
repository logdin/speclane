# ADR-0006 lead ownership after doc-set acceptance, and the deferred spec status

> **Slug**: `adr-0006-lead-ownership`
> **Plan**: `.claude/work/plans/adr-0006-lead-ownership.md` (copied to `context/PLAN.md`)
> **Issue**: none filed
> **Created**: 2026-12-09

---

## Overview

Builds ADR-0006: on a project that sets `flows.<type>.lead: true`, a `decide` record with `accepted_by: human` lets the lead session own `spec` (feature, refactor) and `approve` (feature), behind script guards (`lead-check`, `approve --lead`, `handoff-record`), with every lead decision logged in `decisions.md`. `/speclane:next {item} --until finalize` loops an item and stops before finalize. Lanes A–C build lead mode; lane D adds a `deferred` spec status, set only by you, that execute skips and finalize's done gate accepts. Projects that don't opt in see no change.

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Opt-in | `flows.<type>.lead: true`, only for types whose `flows.json` entry has a non-empty `leadable` (plan D15) | The plugin says what may be led; the project says whether |
| Acceptance | Optional `accepted_by: human` and `accepted_files` on the `decide` record, validated when present (D2, D3) | No change to the decide record of non-opted projects |
| Shared predicates | `lead_status()` (with a `LEAD_RULES` registry) and `lead_approvable()` in `item_state.py` (D5) | Reconcile, `lead-check` and `approve --lead` agree |
| Actor | Lead replaces a human actor only, for phases in `leadable` (D6) | No type or phase named in code |
| Trace | Spec id and title equal a row of the single accepted plan's Specification Breakdown (D8) | A non-tautological trace |
| Hand-off gate | `handoff-record` writes the report with a `**Checked**` hash per draft and commits it (D9) | Edits after the check are caught |
| Decisions | `item_records.py decision` writes `decisions.md`; `--tier ask` opens a question (D11) | The third tier stops only that phase |
| Spec updates | Lead edits only its own drafts; no `reopen` (D17, revision 6) | Approved specs stay out of the lead's reach |
| `--until finalize` | Built as its own spec (SPEC-010) (D14) | ADR-0006 decision 7 is marked Proposed; droppable alone |
| `deferred` status | Set only by `item_records.py defer --by human`; execute skips it, finalize accepts it (D18) | A parked spec no longer blocks finalize |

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
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004, SPEC-005, SPEC-006, SPEC-007 | default | — |
| B | SPEC-008, SPEC-009, SPEC-010 | default | A |
| C | SPEC-011 | default | B |
| D | SPEC-012, SPEC-013, SPEC-014, SPEC-015, SPEC-016 | default | C |

## Specifications

<!-- Status here is a summary of each spec's frontmatter, which is reconciled from `Spec:` trailers in git. -->

| ID | Title | Lane | Depends on | Status |
|----|-------|------|------------|--------|
| [SPEC-001](specs/SPEC-001-config-lead-setting.md) | Config flows lead setting | A | — | approved |
| [SPEC-002](specs/SPEC-002-decide-acceptance-keys.md) | Decide acceptance keys | A | SPEC-001 | approved |
| [SPEC-003](specs/SPEC-003-lead-status-spec-phase.md) | Lead status and spec phase | A | SPEC-002 | approved |
| [SPEC-004](specs/SPEC-004-lead-approvable-specs.md) | Lead approvable specs | A | SPEC-003 | approved |
| [SPEC-005](specs/SPEC-005-lead-check-approve-lead.md) | Lead-check and approve --lead commands | A | SPEC-004 | approved |
| [SPEC-006](specs/SPEC-006-handoff-record.md) | Hand-off record command | A | SPEC-005 | approved |
| [SPEC-007](specs/SPEC-007-decisions-log.md) | Decisions log commands | A | SPEC-006 | approved |
| [SPEC-008](specs/SPEC-008-init-lead-mode.md) | Init lead mode | B | SPEC-007 | approved |
| [SPEC-009](specs/SPEC-009-next-lead-path.md) | Next lead path | B | SPEC-008 | approved |
| [SPEC-010](specs/SPEC-010-next-until-finalize.md) | Next until finalize | B | SPEC-009 | approved |
| [SPEC-011](specs/SPEC-011-lead-mode-docs.md) | Lead mode docs | C | SPEC-010 | approved |
| [SPEC-012](specs/SPEC-012-deferred-execute-state.md) | Deferred status in execute's state script | D | SPEC-011 | approved |
| [SPEC-013](specs/SPEC-013-deferred-item-state-views.md) | Deferred status in item state and views | D | SPEC-012 | approved |
| [SPEC-014](specs/SPEC-014-defer-undefer.md) | Defer and undefer commands | D | SPEC-013 | approved |
| [SPEC-015](specs/SPEC-015-finalize-accepts-deferred.md) | Finalize gate accepts deferred | D | SPEC-014 | approved |
| [SPEC-016](specs/SPEC-016-deferred-docs.md) | Deferred status docs and skill text | D | SPEC-015 | approved |

---

## Reports

| File | Written by |
|------|-----------|
| `reports/handoff-check.md` | /speclane:init (speclane:handoff-check findings, before approval) |
| `reports/deviations.md` | lane workers, whenever they depart from a spec |
| `reports/validation-{date}.md` | /speclane:finalize |
