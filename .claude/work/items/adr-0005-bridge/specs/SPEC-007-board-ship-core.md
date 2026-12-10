---
id: SPEC-007
title: board_ship.py core: batches, response handling, failures
priority: P0
lane: A
depends_on: [SPEC-003, SPEC-006]
status: done
commits: [ca0a9a36b9e273eddd5ce5df5f7554f75cfd2223]
converge: pass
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
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given no board, prints skipped: no board and fake board logs no request. Given board but no matching SPECLANE_BOARD_URL, prints skipped: no credentials and logs no request. (scripts/board_ship.py:371-381 (cfg is None -> skipped: no board; creds is None -> skipped: no credentials). Test test_no_board_and_no_credentials at tests/scripts/test_board_ship.py:122-133 covers both paths and asserts b.requests == [].)
- [x] PASS: Given 1,050 valid feed events, they arrive in 3 POSTs of at most 400 events and 900,000 bytes each. All accepted and outbox empty. (scripts/board_ship.py:44 BATCH_EVENTS=400, BATCH_BYTES=900_000; ship() at line 125-128 builds batches respecting both limits. Test test_1050_events_in_three_posts at tests/scripts/test_board_ship.py:137-151 asserts 3 batches of [400,400,250], byte limits, outbox empty, and last_ship state.)
- [x] PASS: Given one invalid event and one forbidden repo among valid events, the invalid one is in outbox.rejected.jsonl with reason invalid, the forbidden one stays, the valid ones are removed, and the run reports one warning naming the ingest grant. (scripts/board_ship.py:136-156 handles retry:false -> rejected file, forbidden -> stop with warning. Test test_invalid_forbidden_and_unparseable at tests/scripts/test_board_ship.py:163-181 asserts rejected reasons (invalid, unparseable), forbidden stays in pending, 3 accepted, warning contains 'ingest grant'.)
- [x] PASS: Given three pending item.state events for one (item, branch) with different tip_time, only the newest is sent, and none remain afterwards. (scripts/board_ship.py:69-80 compact() keeps only the winner by snapshot_order (tip_time, at, id), losers removed via outbox.remove. Test test_snapshots_compacted_to_the_winner at tests/scripts/test_board_ship.py:183-191 sends 3 events, asserts 1 sent (the one with highest tip_time), outbox empty.)
- [x] PASS: Given the fake board dies after the first batch, the run exits 0 with one warning, and every unsent event is still in the outbox. When run again, they are accepted, and the fake board stores each id once. (scripts/board_ship.py:100-104 catches BoardError, stops with warning, keeps events. Test test_board_dies_after_the_first_batch at tests/scripts/test_board_ship.py:193-209 uses Hooked subclass, asserts exit 0, 400 accepted/650 kept, one warning, pending == evs[400:], second run accepts 650, 1050 unique ids in board.feed.)
- [x] PASS: Given a line appended to the outbox by another process between the read and the apply (simulated by a hook in the fake board's handler), that line is still in the outbox after the run. (Test test_line_appended_during_the_post_is_kept at tests/scripts/test_board_ship.py:211-225 uses Hooked subclass to append a late event during ingest; asserts 5 accepted and the late event's id is still in pending. outbox.remove (line 148) only removes by accepted ids, so the late event survives.)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh exited 0, 311 tests OK, ALL PASS)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only author info and icon warnings, no errors), exit 0)
