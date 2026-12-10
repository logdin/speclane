# Item pipeline view: status timeline, live lane progress, `/workflows` lanes up front

> **Slug**: `item-pipeline-view`
> **Plan**: `.claude/work/plans/item-pipeline-view.md` (revision 4, approved; copied to `context/PLAN.md`)
> **Issue**: none filed
> **Created**: 2026-12-09

---

## Overview

You can see an item's whole pipeline and what is left in it, from two places:

- **`/speclane:status <item>`** shows:
  - a timeline of every phase (start, end, duration, time spent waiting on you);
  - live lane progress during a run: per spec, whether it is committed, in progress or left, and how long the run has been going.
- **`/workflows`** shows an execute run's every lane from its first second, as `implement` and `converge` sections, under a single header section that gives the item's pipeline on one line.

Timing comes from git commit times plus a `Started:` trailer that skills add to commits they already make. The `item.state` snapshot carries a compact timeline for agent-board.

**Order with other open PRs**:
- Lanes A and B change `scripts/item_state.py` and `scripts/item_records.py`, which logdin/speclane#24 also changes. Run them after #24 merges.
- Lane C changes `workflows/execute.js`. It is written against logdin/speclane#23's `convergePhase(l)` helper. #23 is merged (main 0528590) and is in this branch, so Lane C can run now.

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Primary surface | `/speclane:status <item>` (text + HTML), still read-only | It reads git, so it covers every phase and works during a run, from any session (plan D1) |
| Timing source | Author times of commits, plus a `Started: <epoch>` trailer | Exact where recorded; no reconstruction from history (plan D2). Items made before this change show `≈` |
| Wait split | Human phases: the whole span is "you". Agent or lead phases: the sum of their runs is agent time, and gaps are "you" | A gap before a run is the item waiting for someone to start it (plan D2) |
| `/workflows` | Every lane's `implement` and `converge` sections created up front, plus one header section | Titles can't change once created, and `log()` isn't shown. Agent rows give live progress (plan D4, D5) |
| Snapshot | Compact timeline, counts only, left out above 8,000 rendered characters | agent-board rejects feed bodies over 10,000 characters (plan D6) |
| Per-spec workers | Not in this item | They change how code gets built; follow-up (plan "Not in this plan") |

---

## Lanes

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-003, SPEC-007, SPEC-004 | default | — |
| B | SPEC-002 | default | — |
| C | SPEC-005 | default | — |
| D | SPEC-006 | default | A, B, C |

## Specifications

| ID | Title | Lane | Depends on | Status |
|----|-------|------|------------|--------|
| [SPEC-001](specs/SPEC-001-timeline-data.md) | item_state.timeline(): phase times, runs and wait split | A | — | approved |
| [SPEC-002](specs/SPEC-002-started-trailer.md) | item_records.py --started trailer | B | — | approved |
| [SPEC-003](specs/SPEC-003-status-timeline.md) | Status view: text timeline, HTML strip, --pipeline-header | A | SPEC-001 | approved |
| [SPEC-004](specs/SPEC-004-live-lane-progress.md) | Status view: live lane progress and run marker | A | SPEC-003 | approved |
| [SPEC-005](specs/SPEC-005-execute-lane-sections.md) | execute.js: lane sections up front, implement/converge, header | C | — | approved |
| [SPEC-006](specs/SPEC-006-skills-wiring.md) | Skills: Started trailers, run marker, header; runbook | D | SPEC-002, SPEC-004, SPEC-005 | approved |
| [SPEC-007](specs/SPEC-007-snapshot-timeline.md) | item.state snapshot: compact timeline with size guard | A | SPEC-001 | approved |

---

## Reports

| File | Written by |
|------|-----------|
| `reports/handoff-check.md` | /speclane:init (speclane:handoff-check findings, before approval) |
| `reports/deviations.md` | lane workers, whenever they depart from a spec |
| `reports/validation-{date}.md` | /speclane:finalize |
