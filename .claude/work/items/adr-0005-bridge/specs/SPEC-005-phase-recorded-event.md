---
id: SPEC-005
title: item.phase.recorded from item_records.write()
priority: P1
lane: A
depends_on: [SPEC-002]
status: done
commits: [f6c0a07a93af57a9c9a1dc684999d8182a81bc05]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 2 names `scripts/item_records.py` as the writer of `item.phase.recorded`. Every recorded phase goes through `write()` (`scripts/item_records.py:173`): `write`, `human` and `finalize` all call it. After its commit succeeds, `write()` appends one event through `outbox.append`. It is best effort, so the record, the commit and the command's JSON output never change.

**Full sha.** `commit_writes` returns the short sha, so the hook resolves the full one with `git rev-parse HEAD`. That keeps the live id equal to the backfill id (SPEC-012).

**When it does nothing.** On a `speclane/*` branch, on a detached HEAD, and when `board` is unset.

**Related**: `scripts/item_records.py` `write`, `commit_writes`, `on_lane_branch`; `tests/scripts/test_item_records.py` `typed`, `Records`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | Hook in `write()` |
| MODIFY | `tests/scripts/test_item_records.py` | Cases below |

## Interfaces

```json
{"type": "item.phase.recorded", "branch": "<current branch>", "item": "<slug>",
 "data": {"phase": "intake", "exit": "pass", "attempt": 1, "commit": "<40 hex>", "checked_by": "human"},
 "content": {"commit": "<40 hex>"}}
```

## Acceptance

### Functional
- [ ] **Given** `board` set, **When** `item_records.py human` records intake on a typed item, **Then** the outbox has exactly one `item.phase.recorded` whose `data.commit` equals `git rev-parse HEAD`, and whose `id` equals `outbox.event_id(repo, branch, item, 'item.phase.recorded', {'commit': <that sha>})`.
- [ ] **Given** no `board`, **Then** the same command's stdout JSON is byte-identical to today's, and no `speclane` folder exists under the git common dir.
- [ ] **Given** `board` set and the outbox folder replaced by a file (unwritable), **Then** `human` exits 0, records intake, and prints one `speclane: board outbox:` line on stderr.
- [ ] **Given** a `fail` record written twice, **Then** two events have `attempt` 1 and 2 and different ids.
- [ ] All existing `tests/scripts/test_item_records.py` cases pass unchanged.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given board set, when item_records.py human records intake, outbox has exactly one item.phase.recorded with data.commit = git rev-parse HEAD and correct id (scripts/item_records.py:210-222 (phase_event); tests/scripts/test_item_records.py:1108-1119 (test_human_intake_appends_one_event passes))
- [x] PASS: Given no board, stdout JSON is byte-identical to before and no speclane folder exists under the git common dir (scripts/item_records.py:214-215 (board_config returns None -> early return); tests/scripts/test_item_records.py:1121-1127 (test_no_board_output_unchanged passes))
- [x] PASS: Given board set and outbox folder replaced by a file, human exits 0, records intake, and prints one speclane: board outbox: line on stderr (scripts/item_records.py:224-229 (exception handler with warn fallback); tests/scripts/test_item_records.py:1129-1138 (test_unwritable_outbox_never_fails_the_record passes))
- [x] PASS: Given a fail record written twice, two events have attempt 1 and 2 and different ids (scripts/item_records.py:206 (phase_event called with attempt from write); tests/scripts/test_item_records.py:1140-1148 (test_fail_twice_two_events passes: attempts [1,2], ids differ))
- [x] PASS: All existing tests/scripts/test_item_records.py cases pass unchanged (git diff shows no changes to existing tests (only additions after line 1068); Records class (10 tests) passes; all 311 script tests pass)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 22 harness tests OK + 311 script tests OK, exit 0)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only ICON_MISSING warning))
