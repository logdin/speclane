---
id: SPEC-007
title: board_ship.py core: batches, response handling, failures
priority: P0
lane: A
depends_on: [SPEC-003, SPEC-006]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 4 and plan Decision 7, steps 1–6. `scripts/board_ship.py` runs in three phases:
1. It reads pending events under the lock, then releases it. Pending `item.state` events for one (item, branch) are compacted to the winner by (`tip_time`, `at`, `id`); the losers are removed without sending.
2. It POSTs batches without the lock. A batch holds at most 400 events and 900,000 bytes, counted as compact UTF-8 JSON. The board's limits are 500 and 1,000,000 (agent-board `ingest.ts:14-15`).
3. It applies each response through `outbox.remove`, removing by id.

**Rejections.**
- `retry: false` goes to the rejected file and is removed.
- `retry: true` stays.
- `batch_limit` continues with the next batch in the same run.
- `forbidden` stops the run with one warning.

**Other failures.** Any `BoardError` stops the run with everything kept and one warning. An unparseable line goes to the rejected file as `unparseable`. A single event over 900,000 bytes goes there as `too_large` without being sent.

**Exit status.** It always exits 0, except for bad arguments, which exit 2.

**Related**: SPEC-002 `read_pending`, `remove`, `update_state`; SPEC-006 `board_http.request`, `FakeBoard`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| CREATE | `scripts/board_ship.py` | Shipper CLI |
| CREATE | `tests/scripts/test_board_ship.py` | Cases below |

## Interfaces

```
python3 -I scripts/board_ship.py
-> {"sent": N, "accepted": N, "rejected": N, "kept": N, "gone": 0}   or   {"skipped": "no board" | "no credentials"}
```

**`last_ship` record.** At the end of every run that reached the board, it writes `outbox.state.last_ship = {"at", "accepted", "rejected", "kept"}` through `update_state`.

**Rejections without an id** are matched by `index` within the batch.

## Acceptance

### Functional
- [ ] **Given** no `board`, **Then** it prints `skipped: no board` and the fake board logs no request. **Given** `board` but no matching `SPECLANE_BOARD_URL`, **Then** it prints `skipped: no credentials` and logs no request.
- [ ] **Given** 1,050 valid feed events, **Then** they arrive in 3 POSTs of at most 400 events and 900,000 bytes each. All are accepted and the outbox is empty.
- [ ] **Given** one `invalid` event and one `forbidden` repo among valid events, **Then** the invalid one is in `outbox.rejected.jsonl` with reason `invalid` and gone from the outbox, the forbidden one stays, the valid ones are removed, and the run reports one warning naming the ingest grant.
- [ ] **Given** three pending `item.state` events for one (item, branch) with different `tip_time`, **Then** only the newest is sent, and none remain afterwards.
- [ ] **Given** the fake board dies after the first batch (connection closed), **Then** the run exits 0 with one warning, and every unsent event is still in the outbox. **When** run again, **Then** they are accepted, and the fake board stores each id once.
- [ ] **Given** a line appended to the outbox by another process between the read and the apply (simulated by a hook in the fake board's handler), **Then** that line is still in the outbox after the run.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
