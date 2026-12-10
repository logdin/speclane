---
id: SPEC-002
title: item_records.py --started trailer
priority: P0
lane: B
depends_on: []
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

The timeline (SPEC-001) splits agent time from waiting time using `Started: <epoch>` trailers. A trailer marks the start of the run that a commit closes. `scripts/item_records.py` is the only writer of phase records, and it commits each one itself through `commit()` and `commit_writes()`. Three of its commands close an agent run: `write` (recorded agent phases), `finalize` and `handoff-record`. Each gains an optional `--started N`, which adds the trailer to that commit's message. Nothing derives state from the trailer, so ADR-0003 holds.

**Related**: `scripts/item_records.py` `commit_writes()` (around line 95), `VALUE_FLAGS` and `parse()` (around line 474), `handoff_record()` (around line 534).

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | `--started` on write, finalize and handoff-record; the message trailer; usage docstring |
| MODIFY | `tests/scripts/test_item_records.py` | New tests for the flag |

## Interfaces

```text
item_records.py write <item-dir> <phase> [--started N] ...
item_records.py finalize <item-dir> --verdict ... --report ... [--started N] ...
item_records.py handoff-record <item-dir> --json FILE [--started N]

Commit message with the flag:  "<subject as today>\n\nStarted: N"     (N = epoch seconds, decimal)
```

## Acceptance

### Functional
- [ ] **Given** `write <item> intake --by human type=… --started 1796860000`, **When** it commits, **Then** `git log -1 --format=%B` ends with the line `Started: 1796860000`. `git log -1 --format='%(trailers:key=Started,valueonly)'` prints `1796860000`.
- [ ] **Given** `finalize … --started N` and `handoff-record … --started N`, **Then** their commits carry the same trailer.
- [ ] **Given** any of the three commands without `--started`, **Then** the commit message is byte-identical to today's.
- [ ] **Given** `--started` that is not a positive integer, or is more than 300 seconds after the current time, **Then** the command exits 1 with an error naming `--started`, and nothing is written or committed.
- [ ] **Given** `--started` on a command other than these three (for example `redo`), **Then** it is refused as an unknown flag, as unknown flags are today.

### Tests
- [ ] `python3 -m unittest tests/scripts/test_item_records.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
