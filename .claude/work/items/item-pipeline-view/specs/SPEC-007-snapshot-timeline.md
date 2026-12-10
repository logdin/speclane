---
id: SPEC-007
title: "item.state snapshot: compact timeline with size guard"
priority: P1
lane: A
depends_on: [SPEC-001]
status: done
commits: [0dcdb3f53afb8c2e6f9de51c919ba78b0dd4d1c3, a409cc263324f64881b1f8288d2897d25e7b126b]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

The ADR-0005 bridge (logdin/speclane#21) builds `item.state` snapshots in `scripts/outbox.py` (`_data`, `_fit`, `snapshot_events`). This spec adds an optional, additive `timeline` to the snapshot's `data`. It is compact (one entry per phase, execute as counts only) and never depends on `now`, so a snapshot's content and digest change only when git changes, and ADR-0005's id rule holds.

agent-board accepts unknown `data` keys, but it rejects a whole snapshot whose rendered feed body is over 10,000 characters (agent-board main 9ffecee, `src/speclane/ingest.ts:85-86`, `src/events.ts:46`). So the timeline is left out when the rendered body with it would go over 8,000 characters. The snapshot then ships without it.

**Related**: `scripts/outbox.py` `_data()` (around line 502), `_fit()`, `feed_body()`, `snapshot_events()`; `item_state.timeline()` (SPEC-001).

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/outbox.py` | Compact timeline in `_data`, the size guard |
| MODIFY | `tests/scripts/test_outbox.py` | New tests |
| TEST   | `tests/scripts/test_board_ship.py` | Existing. Breaks if the snapshot shape stops validating |

## Interfaces

```json
"timeline": [
  {"phase": "spec", "state": "done", "actor": "agent", "start": 1796850000, "end": 1796853900, "agent": 2700, "wait": 1200},
  {"phase": "execute", "state": "current", "actor": "agent", "start": 1796853900,
   "lanes": {"done": 1, "total": 2}, "specs": {"done": 3, "total": 5}},
  {"phase": "finalize", "state": "pending", "actor": "agent"}
]
```

**What each phase carries**:
- `phase`, `state` and `actor` always;
- done phases add `start` and `end`, plus `agent` and `wait` when they are not null;
- the current phase adds `start` only;
- execute adds `lanes` (totals across lanes) and `specs` counts;
- `estimate` is carried only as `true`.

**How it is built**: `item_state.timeline(root, "refs/heads/<branch>", <item path>, <scan row>, None)`. On `{"error": …}`, or any exception, the key is left out. The rendered-size check runs before `_fit`.

## Acceptance

### Functional
- [ ] **Given** a board-configured scratch repo with an item in execute, **When** `outbox.py snapshot <item>` runs, **Then** the appended `item.state` has `data.timeline` in the shape above, with no key that depends on the current time.
- [ ] **Given** two snapshots taken minutes apart with no new commits, **Then** the second is reported `unchanged`: the same digest, and no new event.
- [ ] **Given** an item whose rendered body with the timeline would be over 8,000 characters, for example a long `why`, **Then** the snapshot is appended **without** `timeline`, and every other field is as before.
- [ ] **Given** `timeline()` returns `{"error": …}`, **Then** the snapshot is appended without `timeline` and nothing is logged as an error.
- [ ] **Given** no `board` in config, **Then** nothing is computed or written, as today.
- [ ] **Given** the existing outbox and shipper tests, **Then** they pass unchanged, except that the exact `data` key-set assertion in `test_outbox.py` `test_one_per_branch_then_unchanged` is extended by `timeline`; the new events still pass `validate()`.

### Tests
- [ ] `python3 -m unittest tests/scripts/test_outbox.py tests/scripts/test_board_ship.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
<!-- converge 2026-12-10, round 0 -->
- [x] PASS: Board-configured item in execute: snapshot has data.timeline in compact shape, no time-dependent key (scripts/outbox.py:527 calls st.timeline(..., None); _timeline (lines 520-547) builds the compact shape (phase/state/actor always, done phases with start/end/agent/wait, current with start, execute with lanes/specs, estimate as True). Test test_compact_timeline_with_no_time_dependent_key asserts the full shape and proves unchanged after sleep.)
- [x] PASS: Two snapshots minutes apart with no new commits: second reported unchanged (same digest, no new event) (tests/scripts/test_outbox.py test_compact_timeline_with_no_time_dependent_key: time.sleep(1.1) then asserts {'appended': 0, 'unchanged': 1} and len(outbox_lines)==1)
- [x] PASS: Rendered body with timeline over 8000 chars: snapshot appended without timeline, other fields as before (scripts/outbox.py:550-557 _with_timeline checks len > TIMELINE_TARGET and returns data without timeline; test_too_large_ships_without_timeline verifies timeline not in data, BASE_KEYS present, questions kept whole)
- [x] PASS: timeline() returns {error: ...}: snapshot appended without timeline and nothing logged as error (scripts/outbox.py:528-529 returns None on error dict; :546-547 catches all exceptions and returns None; test_timeline_error_leaves_the_key_out_quietly verifies no timeline key and stderr is empty)
- [x] PASS: No board in config: nothing computed or written, as today (test_no_board_computes_nothing removes board config, patches timeline, verifies called==[] and returns {'appended': 0, 'skipped': 'no board'})
- [x] PASS: Existing outbox and shipper tests pass unchanged, except key-set assertion extended by timeline; new events pass validate() (tests/scripts/test_outbox.py:304-305 (commit 0dcdb3f5): key-set assertion in test_one_per_branch_then_unchanged extended with 'timeline', exactly the exception the criterion allows. The sys.path.insert additions (commit a409cc2) are non-behavioral. test_compact_timeline_with_no_time_dependent_key calls m.validate(e). All 41 tests pass.)
- [x] PASS: python3 -m unittest tests/scripts/test_outbox.py tests/scripts/test_board_ship.py (Ran 41 tests in 52.115s — OK)
- [x] PASS: tests/run.sh (379 tests OK; execute 74 passed; finalize 9 passed; examples ALL PASS)
- [x] PASS: claude plugin validate . (Validation passed with warnings (author info, icon — pre-existing, unrelated to this spec))
