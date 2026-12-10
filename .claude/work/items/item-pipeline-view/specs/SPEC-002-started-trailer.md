---
id: SPEC-002
title: item_records.py --started trailer
priority: P0
lane: B
depends_on: []
status: done
commits: [6a3bfd31edd17aa5f1cef600c44da5fb24ddaa3d]
converge: pass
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
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: write --started 1796860000 produces a commit whose message ends with `Started: 1796860000` and whose trailer prints the value (scripts/item_records.py:145 (with_started), :225 (commit_writes call with with_started), :772 (check_started before writes), :828 (started= passed to write); test_write_adds_the_trailer passes)
- [x] PASS: finalize --started N and handoff-record --started N carry the same Started: trailer (scripts/item_records.py:345 (finalize passes started to write), :592 (handoff_record uses with_started); tests test_finalize_adds_the_trailer, test_handoff_record_adds_the_trailer pass)
- [x] PASS: Without --started, the commit message is byte-identical to today's (scripts/item_records.py:145 with_started returns msg unchanged when started is None; three *_without_the_flag_is_unchanged tests pass)
- [x] PASS: --started that is not a positive integer or is >300s after now exits 1 with error naming --started, nothing written or committed (scripts/item_records.py:132-140 check_started rejects bad values; :772 runs before resolve/writes; test_bad_values_are_refused_before_anything_is_written checks 7 bad values, HEAD unchanged, no phase file, clean tree)
- [x] PASS: --started on other commands (e.g. redo) is refused as an unknown flag (scripts/item_records.py:496-499 VALUE_FLAGS only lists --started for write/finalize/handoff-record; :518-519 parse raises 'unexpected argument' for unknown --flags; test_other_commands_refuse_the_flag confirms redo/human/decisions)
- [x] PASS: python3 -m unittest tests/scripts/test_item_records.py passes (Ran 81 tests in 70.619s, OK)
- [x] PASS: tests/run.sh passes (379 tests discovered, ALL PASS)
- [x] PASS: claude plugin validate . passes (Validation passed with warnings (author info, icon — no errors))
