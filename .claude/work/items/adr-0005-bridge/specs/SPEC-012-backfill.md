---
id: SPEC-012
title: board_ship.py --backfill <item>
priority: P2
lane: A
depends_on: [SPEC-005, SPEC-008, SPEC-009]
status: approved
commits: []
converge: null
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
