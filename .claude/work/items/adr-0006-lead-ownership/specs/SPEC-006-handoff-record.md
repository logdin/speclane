---
id: SPEC-006
title: Hand-off record command
priority: P0
lane: A
depends_on: [SPEC-005]
status: done
commits: [9ce253c2ed30107a067471367d3363999a367ee1]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

In lead mode the lead may edit its drafts and re-run the hand-off check, so the report must bind to content (plan Decision 9): `handoff-record` is the only writer of `reports/handoff-check.md` in lead mode. It writes init's step 5 format plus `**Round**` and a `**Checked**` hash for every draft, and commits the report with the drafts. SPEC-004's `handoff()` reads this format. `reopen --lead` was dropped (plan revision 6): no `reopen` command exists.

**Related**: the report format in `skills/init/SKILL.md` step 5; `scripts/item_records.py` `commit_writes()`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | `handoff-record`, docstring |
| MODIFY | `tests/scripts/test_item_records.py` | Command cases |

## Interfaces

```
item_records.py handoff-record <item> --json FILE    # FILE: the handoff-check agent's JSON {summary, findings[], clean[]}
```

Report: init step 5 layout (`# Hand-off check: <slug>`, Date/Agent, Summary, Blockers/Warnings/Notes tables by finding severity, `**Clean**:`), plus `**Round**: N` and `**Checked**: SPEC-001=<hash>, SPEC-002=<hash>` covering every `status: draft` spec (`git hash-object --no-filters <file>`). Unparsable JSON: the raw text under `## Unparsed output`, still with Round and Checked. Round = number of `handoff-record` commits since the item's last `approve --lead` commit (or since the first), plus one. One commit: the report and every draft, `chore(items): <slug> handoff-check round N`. Refused (exit 1, nothing written): lead off, `elsewhere` set, branch under `speclane/`.

## Acceptance

### Functional
- [ ] **Given** a lead-on item with drafts and a valid JSON file, **When** `handoff-record` runs, **Then** `reports/handoff-check.md` has the step 5 sections, `**Round**: 1`, and `**Checked**` with each draft's `git hash-object --no-filters`; the report and drafts are in one commit.
- [ ] **Given** unparsable JSON, the report has `## Unparsed output` and no spec is approvable.
- [ ] Running it again gives `**Round**: 2`; after an `approve --lead` commit, the next run gives `**Round**: 1`.
- [ ] **Given** a draft edited after `handoff-record`, `approve --lead` refuses it (hash differs) until `handoff-record` runs again.
- [ ] Refused with exit 1 and nothing written when lead is off, `elsewhere` is set, or on a `speclane/` branch.
- [ ] `git grep -n reopen -- scripts skills` finds no `reopen` command.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given a lead-on item with drafts and valid JSON, handoff-record writes reports/handoff-check.md with step 5 sections, Round: 1, and Checked hashes; report and drafts in one commit (scripts/item_records.py:496-536 builds the report with title, Date/Agent, Round, Checked, Summary, severity tables, Clean; commit_writes at line 533 commits report + drafts in one shot. Test test_report_round_and_checked_in_one_commit (test_item_records.py:697-713) passes.)
- [x] PASS: Given unparsable JSON, the report has ## Unparsed output and no spec is approvable (scripts/item_records.py:518-521 writes '## Unparsed output' with 4-space indented raw text. lead_approvable (item_state.py:581-582) returns 'hand-off output unparsed' for all drafts. Test test_unparsable_json_approves_nothing (test_item_records.py:725-735) passes.)
- [x] PASS: Running again gives Round: 2; after an approve --lead commit, the next run gives Round: 1 (scripts/item_records.py:483-493 handoff_round counts handoff-record commits since last approve --lead commit, plus one. Test test_round_counts_up_and_resets_after_approve_lead (test_item_records.py:742-753) passes.)
- [x] PASS: Given a draft edited after handoff-record, approve --lead refuses it (hash differs) until handoff-record runs again (scripts/item_state.py:587 compares current hash-object to the Checked hash from the report; returns 'changed since its hand-off check' on mismatch. Test test_edited_draft_is_refused_until_recorded_again (test_item_records.py:755-766) passes.)
- [x] PASS: Refused with exit 1 and nothing written when lead is off, elsewhere is set, or on a speclane/ branch (scripts/item_records.py:500-507 checks lead off, lane branch, and elsewhere; all raise st.Error caught at line 659 returning exit 1. Test test_refusals_write_nothing (test_item_records.py:768-788) passes.)
- [x] PASS: git grep -n reopen -- scripts skills finds no reopen command (Ran `git grep -n reopen -- scripts skills` in the worktree: no output (exit 1, no matches).)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 210 tests OK, 39+9 workflow harness passed, 13 static OK, examples ALL PASS.)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (exit 0, warnings are non-blocking: missing icon and author).)
