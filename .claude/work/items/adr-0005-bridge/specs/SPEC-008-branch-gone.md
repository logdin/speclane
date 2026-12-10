---
id: SPEC-008
title: branch.gone and the forward-only shipped record
priority: P1
lane: A
depends_on: [SPEC-007]
status: done
commits: [72a0d30681f63b819a859e33d8dbbb4c32e98ada]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 3 marks deleted branches with an explicit `branch.gone`. Plan Decisions 7.7, 7.8 and 8 cover how speclane does it.
- **`shipped`.** `outbox.state.shipped["<item>\t<branch>"]` holds `{tip, tip_time, at, id}` of the newest accepted `item.state`. It only moves forward: an older snapshot accepted later never replaces it.
- **When `branch.gone` is emitted.** After the responses are applied, each (item, branch) in `shipped`, **or with a pending snapshot**, whose branch has neither `refs/heads/<b>` nor `refs/remotes/origin/<b>` gets a `branch.gone`.
- **What it carries.** The newest tip known for that branch. Its id hashes `repo`, `branch`, **`item`**, the type and `{"tip": ...}` (needs-decision 3). Its `data` carries `tip` and `tip_time`.
- **Cleanup.** Pending snapshots for that branch are removed. Once the board accepts the `branch.gone`, the `shipped` entry is dropped.

**Related**: SPEC-007 shipper; agent-board `src/speclane/snapshots.ts` `applyBranchGone`, `isGone`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/board_ship.py` | `shipped` update + gone step |
| MODIFY | `tests/scripts/test_board_ship.py` | Cases below |

## Interfaces

```json
{"type": "branch.gone", "item": "<item>", "branch": "<deleted branch>",
 "data": {"tip": "<40 hex>", "tip_time": "<%cI>"}, "content": {"tip": "<40 hex>"}}
```

The summary's `gone` field counts `branch.gone` events accepted in the run.

## Acceptance

### Functional
- [ ] **Given** an item shipped from branches `b1` and `b2`, **When** `b2` is deleted and the shipper runs, **Then** one `branch.gone` for (item, `b2`) is accepted, the fake board marks `b2`'s card gone, `shipped` no longer has `b2`, and running again sends nothing.
- [ ] **Given** two items on one deleted branch, **Then** two `branch.gone` events are accepted, with different ids.
- [ ] **Given** `b2` deleted locally but `refs/remotes/origin/b2` present, **Then** no `branch.gone` is sent.
- [ ] **Given** a snapshot at tip T2 accepted, and then an older one at T1 accepted later (`tip_time` older), **Then** `shipped` still holds T2. When the branch is deleted, `branch.gone.data.tip` is T2.
- [ ] **Given** a branch whose snapshot was never shipped (no credentials earlier) and then deleted, **When** the shipper runs with credentials, **Then** its pending snapshot isn't sent, and a `branch.gone` with that snapshot's tip is accepted.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Deleted branch b2 gets one branch.gone accepted, shipped drops b2, re-run sends nothing (tests/scripts/test_board_ship.py:239-254 (test_deleted_branch_gets_one_gone); scripts/board_ship.py:195-224 (gone method), 165-184 (applied drops shipped entry))
- [x] PASS: Two items on one deleted branch produce two branch.gone events with different ids (tests/scripts/test_board_ship.py:256-265 (test_two_items_on_one_deleted_branch); scripts/board_ship.py:209-216 iterates known keys which include item, so fx\tb2 and fy\tb2 are separate)
- [x] PASS: Remote branch refs/remotes/origin/b2 present prevents branch.gone (tests/scripts/test_board_ship.py:267-276 (test_remote_branch_keeps_it); scripts/board_ship.py:186-193 refs() collects both refs/heads and refs/remotes/origin, line 211 checks branch in live)
- [x] PASS: shipped never moves backwards: older snapshot accepted later keeps newer tip; branch.gone carries the newer tip (tests/scripts/test_board_ship.py:278-291 (test_shipped_never_moves_backwards); scripts/board_ship.py:178 entry_order(new) > entry_order(shipped[k]) guard)
- [x] PASS: Branch deleted before first ship: pending snapshot not sent, branch.gone with that tip accepted (tests/scripts/test_board_ship.py:293-306 (test_branch_deleted_before_its_first_ship); scripts/board_ship.py:238-242 held snapshots excluded from ship, passed to gone(); line 206-207 adds them to known, line 222 removes them)
- [x] PASS: tests/run.sh exits 0 (Test output: static 22 OK, workflow harness 41+9 passed, embedded scripts 311 OK)
- [x] PASS: claude plugin validate . exits 0 (Output: Validation passed with warnings (warnings are about missing author/icon, not errors))
