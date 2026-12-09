---
id: SPEC-011
title: Lead mode docs
priority: P1
lane: C
depends_on: [SPEC-010]
status: done
commits: [3a09d82ac82c90f0fb9037ba207e68711d0af773]
converge: pass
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
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: design.md §3.2 rows 4-7 name opted-in actors and decide keys accepted_by/accepted_files; §3.4 lists decisions.md; §3.5 shows decide record with accepted_by: human and accepted_files; §4.2 describes lead path, lead spec updates (drafts only) and --until finalize; §5 shows flows.feature.lead (docs/work-item-flows/design.md:144-147 (§3.2 rows 4-7), :191 (§3.4 decisions.md), :228-241 (§3.5 decide record), :302-307 (§4.2 lead path and --until finalize), :382 (§5 flows.feature.lead))
- [x] PASS: runbook.md has a ## Lead mode section covering: opt-in, full decide command with --by human and accepted_by/accepted_files, --redo decide, commit hand approvals, checked hash, lead updates drafts only, feature needs review record, drafts prompt under .claude/, decisions.md and PR list, hand-unblocked lead-approved spec keeps approved_by: lead, run decision from session worktree, what stays yours (docs/runbook.md:38-63 (## Lead mode section with all required sub-topics: opt-in :42, full decide command :43-49, --redo decide :52, commit approvals :59, checked hash :58, drafts only :56, review record :53, .claude/ prompt :57, decisions :61, unblocking :60, session worktree :62, what stays yours :63))
- [x] PASS: README.md mentions lead mode (README.md:27 ('**Lead mode (opt-in).**' paragraph))
- [x] PASS: CHANGELOG.md ## Unreleased names flows.<type>.lead, accepted_by, accepted_files, approved_by, lead-check, approve --lead, handoff-record, decision, decisions, decisions.md and --until finalize (CHANGELOG.md:3-18 (Unreleased section: flows.<type>.lead :7, accepted_by :8, accepted_files :8, approved_by :11, lead-check :10, approve --lead :11, handoff-record :12, decision :13, decisions :14, decisions.md :13, --until finalize :16))
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 16 static tests OK, 50 workflow harness tests passed, 212 embedded script tests OK, 4 example schemas PASS)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (exit 0, warnings are author info and icon only))
