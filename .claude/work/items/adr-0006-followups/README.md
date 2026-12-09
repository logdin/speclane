# ADR-0006 follow-ups: hand-approval guard, ask-tier path, accepted ask-tier ADRs

> **Slug**: `adr-0006-followups`
> **Plan**: `.claude/work/plans/adr-0006-followups.md` (copied to `context/PLAN.md`)
> **Issue**: none filed
> **Created**: 2026-12-09

---

## Overview

Closes the three spec-level gaps that the independent review of logdin/speclane#17 found in lead mode (ADR-0006), before any project turns lead mode on. A committed edit to a spec you approved by hand is now caught. The lead gets a documented, working way to write the Proposed ADR that `decision --tier ask` needs. An ask-tier ADR you accepted, unchanged since, no longer stops `--until finalize` on every pass. Items with lead mode off see no change.

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Hand-approval baseline | Oldest hand-approved version of the current run, walked with `--first-parent`. Execute-only statuses (`committed`, `done`, `skipped`) continue the run. `draft`, `blocked`, `deferred` and `approved_by: lead` end it (plan D1) | Committed edits are caught; deliberate re-approvals get a fresh baseline |
| Ask-tier path | Keep the Proposed-ADR check and document how the lead writes the ADR. Fix the template header and id. Clearer refusal message (plan D2) | Matches ADR-0006 decision 5 and the script as built |
| `--until` and accepted ADRs | New `lead.ask_tier_open`: ask-tier ADRs except accepted ones unchanged since the decide commit. Stop 4 reads it (plan D3) | `ask_tier` unchanged; specs that cite the ADR still wait on you |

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
| A | SPEC-001, SPEC-002, SPEC-003 | default | — |

## Specifications

<!-- Status here is a summary of each spec's frontmatter, which is reconciled from `Spec:` trailers in git. -->

| ID | Title | Lane | Depends on | Status |
|----|-------|------|------------|--------|
| [SPEC-001](specs/SPEC-001-hand-approval-baseline.md) | Hand-approval baseline is the approval's first commit | A | — | approved |
| [SPEC-002](specs/SPEC-002-ask-tier-proposed-adr.md) | Lead path to a Proposed ADR for ask-tier decisions | A | SPEC-001 | approved |
| [SPEC-003](specs/SPEC-003-accepted-ask-tier-until.md) | Accepted ask-tier ADRs don't stop until-finalize | A | SPEC-002 | approved |

---

## Reports

| File | Written by |
|------|-----------|
| `reports/handoff-check.md` | /speclane:init (speclane:handoff-check findings, before approval) |
| `reports/deviations.md` | lane workers, whenever they depart from a spec |
| `reports/validation-{date}.md` | /speclane:finalize |
