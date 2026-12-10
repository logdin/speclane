---
id: SPEC-004
title: "Status view: live lane progress and run marker"
priority: P0
lane: A
depends_on: [SPEC-003]
status: done
commits: [5cf278db1fd57d63f1107953c62c181138437883]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

During an execute run, `/workflows` shows one lane worker as "Running" for its whole lane, which can be 30 minutes or more. The data to show what's left already exists:
- every spec lands as its own commit with a `Spec: <item>/SPEC-NNN` trailer, on the item branch or on a `speclane/<item>/<lane>` lane branch;
- reconcile reports a spec's uncommitted `## Files` paths as `dirty`.

This spec adds per-spec progress to the status view's lanes table. It also reads a **run marker** that execute writes (SPEC-006) at `${TMPDIR}/speclane-run/<item>.json`, so the view can say how long the run has been going. The marker never affects state.

**Related**: `scripts/item_status.py` `lane_rows()` and `lane_table()` (around lines 136–168), and the `git log … --format=%(trailers:key=Spec,valueonly)` pattern in `scripts/item_records.py` `defer()`.

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_status.py` | Progress column, run line, marker reading |
| MODIFY | `tests/scripts/test_item_status.py` | New tests |

## Interfaces

```text
Run marker (written by SPEC-006, read here): ${TMPDIR}/speclane-run/<item>.json
    {"started": <epoch int>, "lanes": ["A", "B"]}           # TMPDIR = tempfile.gettempdir()

Lanes table gains a "Progress" column, one value per spec:
    committed HH:MM (<age> ago)     the author time of its newest Spec: trailer commit, read from the winning
                                    branch and from refs/heads/speclane/<item>/*
    in progress                     see the rules below
    left                            any other spec that is not done, deferred, skipped or blocked
    (empty)                         done, deferred, skipped or blocked: the Status column already says it

Run line, above the lanes table, only while a marker exists:
    "execute running 31m · lane A 1/3 · next SPEC-002"
    "a run may still be active (marker 7h old)"      when the marker is older than 6 hours
```

**"In progress"**: in each lane named in the marker that is not finished, it is the first spec without a trailer commit. With no marker, no spec is "in progress".

**This rule replaces plan Decision 3's wording** ("the first approved spec with `dirty` files, else the first approved spec"). A lane worker takes the specs in lane order and commits each one before starting the next, so the first spec without a trailer commit is the one being worked on. Uncommitted files aren't needed to find it. `dirty` isn't used here.

## Acceptance

### Functional
- [ ] **Given** a scratch item whose lane A has 3 specs, with SPEC-001 committed (a `Spec:` trailer commit) and a marker `{"started": now-1860, "lanes": ["A"]}`,
  - **When** `item_status.py <item>` runs,
  - **Then**:
    - SPEC-001 shows `committed HH:MM (… ago)`;
    - SPEC-002 shows `in progress`;
    - SPEC-003 shows `left`;
    - the run line reads `execute running 31m · lane A 1/3 · next SPEC-002`.
- [ ] **Given** the same item with SPEC-001's trailer commit only on `speclane/<item>/A` (wave mode), **Then** SPEC-001 still shows `committed`.
- [ ] **Given** no marker file, **Then** there is no run line and no spec shows `in progress`.
- [ ] **Given** a marker that is 7 hours old, **Then** the run line reads `a run may still be active (marker 7h old)`.
- [ ] **Given** a marker that isn't valid JSON, **Then** it is ignored: no run line, and no error.
- [ ] **Given** any of the above, **Then** no file in the repo or in git state changes. A test compares `git status --porcelain` and every `refs/` before and after.

### Tests
- [ ] `python3 -m unittest tests/scripts/test_item_status.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
<!-- converge 2026-12-10, round 0 -->
- [x] PASS: SPEC-001 shows committed HH:MM (age ago), SPEC-002 shows in progress, SPEC-003 shows left, run line reads 'execute running 31m · lane A 1/3 · next SPEC-002' (test_committed_in_progress_left_and_run_line passes; lane_progress() at scripts/item_status.py:136-164 builds committed/in progress/left and the run line; test assertions at tests/scripts/test_item_status.py:430-439)
- [x] PASS: SPEC-001 committed on speclane/<item>/A (wave mode) still shows committed (test_wave_mode_trailer_on_the_lane_branch passes; trailer_times() at scripts/item_status.py:123 uses --glob=refs/heads/speclane/{item}/* to search lane branches; test at tests/scripts/test_item_status.py:441-453)
- [x] PASS: No marker file: no run line, no spec shows in progress (test_no_marker passes; lane_progress() returns None at scripts/item_status.py:150 when marker absent; main() skips run_line at line 515-516; test at tests/scripts/test_item_status.py:455-463)
- [x] PASS: Marker 7 hours old: run line reads 'a run may still be active (marker 7h old)' (test_stale_marker passes; MARKER_STALE=6*3600 at scripts/item_status.py:45, stale path at line 162-163; test at tests/scripts/test_item_status.py:465-472)
- [x] PASS: Invalid JSON marker is ignored: no run line, no error (test_invalid_marker_is_ignored passes; run_marker() catches ValueError/OSError at scripts/item_status.py:115 and validates shape at lines 111-113; test at tests/scripts/test_item_status.py:474-481)
- [x] PASS: No file in the repo or git state changes: test compares git status --porcelain and every refs/ before and after (state() helper at tests/scripts/test_item_status.py:419-421 captures status --porcelain, for-each-ref, rev-parse HEAD; assertEqual(self.state(r), before) asserted in tests at lines 439, 453, 462, 472; all pass)
- [x] PASS: python3 -m unittest tests/scripts/test_item_status.py passes (Ran all tests including 6 LiveProgress tests: 'Ran 6 tests in 4.440s OK' (verbose run); full suite also OK)
- [x] PASS: tests/run.sh passes (tests/run.sh output: 'Ran 379 tests in 72.054s (discovered 379) OK' and 'ALL PASS')
- [x] PASS: claude plugin validate . passes (claude plugin validate . output: 'Validation passed with warnings' (only author and icon warnings, no errors))
