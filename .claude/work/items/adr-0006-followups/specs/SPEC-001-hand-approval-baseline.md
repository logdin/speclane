---
id: SPEC-001
title: Hand-approval baseline is the approval's first commit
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

With lead mode on, `changed_hand_approvals()` (`scripts/item_state.py:604-619`) flags a hand-approved spec whose body changed after approval. Today it walks `git log -- <spec>` newest first and compares against the *latest* commit at `status: approved`. So an edit committed with `status: approved` becomes its own baseline, and only uncommitted edits are caught. It also skips any truthy `approved_by`, so `approved_by: human` (ADR-0006 decision 3) is never checked. The plan (Decision 1) changes the baseline to the oldest hand-approved version of the *current approval run*. Execute's own status moves don't reset it; every deliberate re-approval does.

**Related**: `scripts/item_state.py` `changed_hand_approvals`, `reconcile()` (the `guard['error']` lines), `finish()`; existing test `test_hand_approval_edited_afterwards_is_an_error_with_lead_on` in `tests/scripts/test_item_state.py` (its helpers `approvable_item`, `S`, `write_handoff`, `r.set_fm`, `r.commit_all`); execute's statuses in `skills/execute/SKILL.md` (State table; `skipped → approved` and the unreachable-sha move)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `changed_hand_approvals` run rule; `why` suffix |
| MODIFY | `tests/scripts/test_item_state.py` | Run-rule cases |
| MODIFY | `docs/runbook.md` | "Commit your hand approvals" bullet in Lead mode |
| MODIFY | `CHANGELOG.md` | Unreleased entry |

## Interfaces

`changed_hand_approvals(root, item_abs, specs) -> list[str]`: signature unchanged.

- **Hand-approved version**: frontmatter `status: approved` and `approved_by` absent or `human`.
- **Applies to** a spec whose reconciled status is `approved` and whose working file is hand-approved. Others are skipped, as today.
- **Walk**: `git log --first-parent --format=%H -- <spec path>`, newest first.
  - Versions at `committed`, `done` or `skipped` continue the run.
  - The run ends at the first version that is not hand-approved and not one of those three: `draft`, `blocked`, `deferred`, `approved_by: lead`, any other or unparseable status, or the file missing at that commit.
- **Baseline**: the oldest hand-approved version in the run. **Empty run** (no hand-approved version before the run ends) → not flagged.
- **Compared text**: the body (text after the frontmatter) up to, not including, a `### Converge Checklist` heading line, with trailing whitespace stripped. Execute writes that section (`skills/execute/SKILL.md`, the converge-result script). A spec that execute moves `committed`/`done` → `approved` (the unreachable-sha move) carries a checklist that the hand-approved baseline lacks. That must not read as your edit. Today's guard doesn't trip on it either: its baseline is the latest approved version, which already has the checklist.
- **Flagged** when the working file's compared text differs from the baseline's.
- **Error `why`**, per flagged spec: `SPEC-NNN changed after you approved it: revert the edit, or set it to draft and approve it again`. Multiple specs are joined with `; `, as today.
- Lead off: not called, no `git log` (unchanged).

## Acceptance

### Functional
- [ ] **Given** lead on and a hand-approved spec committed, **When** a body edit is left uncommitted, **Then** `state: error` and `why` contains `SPEC-001 changed after you approved it`.
- [ ] **Given** the same, **When** the body edit is committed with `status: approved` kept, **Then** the same error. Also when the spec carries `approved_by: human`.
- [ ] **Given** approve (commit), then status `skipped` plus a body edit (commit), then `approved` (commit), **Then** the error. With `committed` in place of `skipped`, also the error. **Given** `approved_by: lead` (commit), then the line removed (commit), then a body edit (commit), **Then** the error.
- [ ] No error for each of these:
  - a frontmatter-only commit after approval;
  - approve (commit), then `committed` plus a `### Converge Checklist` section appended (commit), then `approved` again (commit), the unreachable-sha move;
  - approve (commit), then `draft` plus a body edit (commit), then `approved` (commit);
  - the same through `blocked`;
  - `approved_by: lead` (commit), then the line removed with no body change (commit);
  - a committed `draft` with the approval uncommitted;
  - lead off with a committed body edit.
- [ ] **Given** a side branch that commits a body edit to the approved spec, merged with `git merge --no-ff`, **Then** the error.
- [ ] The error `why` ends with `revert the edit, or set it to draft and approve it again`. `git grep -n "first-parent" scripts/item_state.py` matches inside `changed_hand_approvals`.
- [ ] `docs/runbook.md` Lead mode says committed edits are caught, recommends reverting, and says to commit `draft` then `approved` back to back before running `/speclane:next`. `CHANGELOG.md` Unreleased has an entry for this fix.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- Written by /speclane:execute from speclane:converge's result. Don't fill in by hand. -->
