---
id: SPEC-012
title: board_ship.py --backfill <item>
priority: P2
lane: A
depends_on: [SPEC-005, SPEC-008, SPEC-009]
status: done
commits: [c0c54d8abc6a7e4ec55ca433d6b0974b01f649ba]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 4 adds `board_ship.py --backfill <item>` for a board configured after the work started.

**What it appends,** for every local branch that holds the item (not `speclane/*`):
- **A current `item.state`.** It uses SPEC-003's builder, limited to this item.
- **One `item.phase.recorded` per `phases/*.md` on that branch.**
  - Its `at` is the commit time of the record's last commit, converted to UTC `Z`.
  - Its `content.commit` is that commit's full sha (`git log -1 --format=%H <branch> -- <record>`). That matches SPEC-005's live id.
  - `data` holds the record's `phase`, `exit`, `attempt` and `checked_by`, and `commit`.
- **One `question.answered` per answered entry** whose continuation line has `source: board`. Its content commit is the commit that added that line (`git log -S'<continuation line>' --format=%H --reverse <branch> -- <questions.md>`, first).

Then it ships as usual.

**What it can't rebuild.** `question.asked`, `lane.*` and `run.summary` (ADR-0005), and the help text says so.

**Related**: SPEC-003 `snapshot_events`, SPEC-005 hook, SPEC-007 shipper; `scripts/item_state.py` `scan`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/board_ship.py` | `--backfill` |
| MODIFY | `scripts/outbox.py` | Shared builder helpers if needed |
| MODIFY | `tests/scripts/test_board_ship.py` | Cases below |

## Acceptance

### Functional
- [ ] **Given** a typed item with an `intake` record written while `board` was unset, **When** `board` is set and `--backfill <item>` runs, **Then** the fake board receives one `item.state` and one `item.phase.recorded`. The latter's id equals the id SPEC-005 would have written live for that record.
- [ ] **Given** the item on two branches, **Then** each branch gets its own snapshot and phase events, with `branch` set right.
- [ ] **Given** a `questions.md` entry with a `source: board` continuation line, **Then** one `question.answered` is sent with `data.question` and `thread_url` from that line.
- [ ] **Given** `--backfill` run twice, **Then** the fake board stores each id once.
- [ ] **Given** an unknown item, **Then** it exits 2 with an error naming the item.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Typed item with intake record, board set later, --backfill sends one item.state and one item.phase.recorded whose id matches SPEC-005 live id (test_board_ship.py:337-349 (test_state_and_phase_events passes); board_ship.py:335 builds content={'commit': sha} matching SPEC-005 id; test_board_ship.py:351-359 (test_live_and_backfill_ids_are_equal) confirms id equality)
- [x] PASS: Item on two branches gets its own snapshot and phase events with branch set correctly (test_board_ship.py:362-368 (test_two_branches passes); verifies item.state and item.phase.recorded on both main and side branches)
- [x] PASS: questions.md entry with source: board continuation sends one question.answered with data.question and thread_url (test_board_ship.py:371-384 (test_board_answer_and_twice passes); board_ship.py:340-355 parses board answer lines and builds question.answered events with question id and thread_url)
- [x] PASS: --backfill run twice stores each id once (idempotent) (test_board_ship.py:385-388 (test_board_answer_and_twice second run); verifies stored count unchanged and all feed ids unique)
- [x] PASS: Unknown item exits 2 with error naming the item (test_board_ship.py:391-394 (test_unknown_item passes); board_ship.py:368-370 checks item_branches and prints error with item name, returns 2)
- [x] PASS: tests/run.sh exits 0 (All 311 embedded-script tests pass (including 17 board_ship tests), 22 static tests pass, 50 workflow harness tests pass, examples pass. Full suite exits 0.)
- [x] PASS: claude plugin validate . exits 0 (Plugin validation passed with warnings only (no author, no icon); exit code 0)
