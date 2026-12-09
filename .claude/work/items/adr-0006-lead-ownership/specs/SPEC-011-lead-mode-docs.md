---
id: SPEC-011
title: Lead mode docs
priority: P1
lane: C
depends_on: [SPEC-010]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Lanes A and B build lead mode; the user-facing docs describe it. The design doc (§3.2 rows 4-7, §3.4, §3.5, §4.2, §5) still describes `spec` and `approve` as yours. The runbook gets a "Lead mode" section covering opt-in, the exact decide command, what the lead may and may not do, and what stays yours. `CHANGELOG.md` gets `## Unreleased` entries only (no version bump; release commits are separate). Plan: `context/PLAN.md` Decisions 1-17.

**Related**: `docs/runbook.md` "Driving an item with `/speclane:next`"; `CHANGELOG.md` existing entries

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `docs/work-item-flows/design.md` | §3.2, §3.4, §3.5, §4.2, §5 |
| MODIFY | `docs/runbook.md` | "Lead mode" section |
| MODIFY | `README.md` | Lists lead mode |
| MODIFY | `CHANGELOG.md` | `## Unreleased` entries |

## Acceptance

### Functional
- [ ] `docs/work-item-flows/design.md` §3.2 rows 4-7 name the opted-in actors and the decide keys `accepted_by`/`accepted_files`; §3.4 lists `decisions.md`; §3.5 shows the decide record with `accepted_by: "human"` and `accepted_files`; §4.2 describes the lead path, lead spec updates (drafts only) and `--until finalize`; §5 shows `flows.feature.lead`.
- [ ] `docs/runbook.md` has a `## Lead mode` section covering: opt-in (`flows.<type>.lead`); the full decide command with `--by human` and `accepted_by=human accepted_files=`; adding acceptance to an existing decide record needs `--redo decide` (which deletes later records); commit your hand approvals; your approval covers the hash on the `**Checked**:` line; the lead updates drafts only and a change to an approved spec comes to you; a feature needs a review record; drafts prompt under `.claude/`; `decisions.md` and the PR "Decisions made" list; a hand-unblocked lead-approved spec keeps `approved_by: lead`; run `decision` from the session worktree; what stays yours (finalize, merge, ask-tier, refactor approval).
- [ ] `README.md` mentions lead mode.
- [ ] `CHANGELOG.md` `## Unreleased` names `flows.<type>.lead`, `accepted_by`, `accepted_files`, `approved_by`, `lead-check`, `approve --lead`, `handoff-record`, `decision`, `decisions`, `decisions.md` and `--until finalize`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
