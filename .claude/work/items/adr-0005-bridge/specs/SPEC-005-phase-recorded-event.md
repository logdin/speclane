---
id: SPEC-005
title: item.phase.recorded from item_records.write()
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
