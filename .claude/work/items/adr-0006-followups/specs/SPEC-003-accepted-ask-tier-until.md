---
id: SPEC-003
title: Accepted ask-tier ADRs don't stop until-finalize
priority: P1
lane: A
depends_on: [SPEC-002]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`lead_status()` lists every ask-tier ADR in the decide record's `accepted_files` in `lead.ask_tier` (`scripts/item_state.py:457`). `reconcile()` adds the ask-tier ADRs that specs cite. `/speclane:next --until finalize` stop 4 (`skills/next/SKILL.md` §3e) stops whenever `lead.ask_tier` is non-empty, so an accepted ask-tier ADR stops the loop on every pass. The plan (Decision 3, approved with its reversal of the lead-ownership plan's Decision 7) adds `lead.ask_tier_open`. It leaves out accepted ADRs whose file is unchanged since the decide record's commit, and stop 4 reads it. `ask_tier` itself is unchanged. Specs that cite an ask-tier ADR stay unapprovable by the lead (`lead_approvable`, unchanged). Depends on SPEC-002 only because both edit `skills/next/SKILL.md`, `tests/static_test.py`, `docs/runbook.md` and `CHANGELOG.md`.

**Related**: `scripts/item_state.py` `lead_status`, `_readme_pinned` (finds the decide commit with `git log -1 -- {item}/phases/decide.md`), `reconcile()` (the `lead['ask_tier'] +=` loop), `cited_ask_tier`, `resolve_entries`; `test_each_reason_holds_approve` (asserts `ask_tier`) in `tests/scripts/test_item_state.py`; `test_next_until_finalize` in `tests/static_test.py`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `ask_tier_open` in `lead_status` and `reconcile` |
| MODIFY | `tests/scripts/test_item_state.py` | `ask_tier_open` cases |
| MODIFY | `skills/next/SKILL.md` | §3e stop 4 |
| MODIFY | `tests/static_test.py` | Stop 4 assertion |
| MODIFY | `docs/runbook.md` | Lead mode `--until` sentence |
| MODIFY | `CHANGELOG.md` | Unreleased entry |

## Interfaces

**`lead_status(...)`** returns `{on, why, leadable, accepted, ask_tier, ask_tier_open}`. `ask_tier_open` is computed right after `ask_tier`, before the leadable and opt-in checks, so it holds the same rule on every path. It defaults to `[]`, which is what the exception path returns if it fails first.

**Settled ADR**: an ask-tier ADR is settled when all three hold:
- its resolved path equals the resolved path of an `accepted_files` entry;
- the commit that last touched `{item}/phases/decide.md` exists (`<sha>`), and the file exists in it (`git cat-file -e <sha>:<rel>`);
- `git diff --quiet <sha> -- <rel>` exits 0. That compares `<sha>` with the working tree, so committed and uncommitted edits both count as changes.

With no such commit (decide record not committed), no ADR is settled. The calls run in the checkout being read. Inbox copies of other branches keep `docs/adr/` and `{workDir}/` on disk and mark every other file skip-worktree (`checkout_for_reading`), so the diff stays accurate there.

**`ask_tier_open`** is the `ask_tier` entries that aren't settled, in `ask_tier` order. `reconcile()` extends it with cited ADRs by the same rule.

**§3e stop 4**: `` `lead.ask_tier_open` is non-empty: stop and name those ADRs. Each is yours: an accepted one that changed needs your acceptance again, and a cited one you haven't accepted needs adding to `accepted_files`; both through `--redo decide`. ``

**Runbook**: the `--until` sentence says the loop stops "when the item touches an ask-tier ADR you haven't accepted, or one that changed since you accepted it".

## Acceptance

### Functional
- [ ] **Given** lead on and an ask-tier ADR in `accepted_files`, unchanged, **Then** `lead.ask_tier` contains it and `lead.ask_tier_open` is `[]`. With the same decide record and lead not opted in, `ask_tier_open` is still a list (`[]`). With the decide record not committed, the ADR is in `ask_tier_open`.
- [ ] **Given** that ADR edited and committed after the decide commit, **Then** it is in `ask_tier_open`. Edited and left uncommitted, it is also in `ask_tier_open`.
- [ ] **Given** a spec that cites an ask-tier ADR not in `accepted_files`, **Then** the ADR is in both `ask_tier` and `ask_tier_open`.
- [ ] **Given** an ADR accepted by path (`docs/adr/0009-x.md`) and cited by id (`ADR-0009`), unchanged, **Then** it is not in `ask_tier_open`.
- [ ] **Given** a draft that cites an accepted, unchanged ask-tier ADR, **Then** `approve` is `waiting-on-human` with `cites ask-tier ADR-0009` in `why`.
- [ ] Static test: §3e stop 4 contains `` `lead.ask_tier_open` is non-empty `` and `--redo decide`; the five stops are still in order. The runbook contains `you haven't accepted, or one that changed since you accepted it`. `CHANGELOG.md` Unreleased has an entry naming `ask_tier_open`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- Written by /speclane:execute from speclane:converge's result. Don't fill in by hand. -->
