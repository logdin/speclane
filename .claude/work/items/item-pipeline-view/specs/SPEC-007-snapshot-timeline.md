---
id: SPEC-007
title: "item.state snapshot: compact timeline with size guard"
priority: P1
lane: A
depends_on: [SPEC-001]
status: approved
commits: []
converge: null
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
- [ ] **Given** the existing outbox and shipper tests, **Then** they pass unchanged, and the new events still pass `validate()`.

### Tests
- [ ] `python3 -m unittest tests/scripts/test_outbox.py tests/scripts/test_board_ship.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
