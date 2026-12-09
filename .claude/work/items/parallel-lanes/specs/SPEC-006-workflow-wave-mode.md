---
id: SPEC-006
title: execute.js wave mode and identity checks
priority: P0
lane: B
depends_on: [SPEC-005]
status: done
commits: [1849dab5c3851fea5fbd821f3b77ef2832dd5791]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

The skill calls `execute-lanes` once per wave (plan Decision 2). A wave's lanes are independent by construction, so the workflow runs them with `parallel()` and does no merging: merges, checks and state stay in the skill. Today the scheduler at the bottom of `workflows/execute.js` (line ~468) runs exactly one lane at a time; serial mode must stay exactly as it is. Each wave is a fresh Workflow run, but a result could still come back for the wrong lane or spec (a positional resume cache, a confused agent), so the workflow checks identities on every result (Decision 10). The stub harness already counts concurrency (`maxActive`) but resolves every agent after the same 1 ms and records no start/end order (`tests/workflow/harness.mjs`).

**Related**: `runLane()` and the serial scheduler in `workflows/execute.js`; `parallel` as the harness provides it

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `workflows/execute.js` | `mode: 'wave'` path; identity checks on WORKER, CONVERGE and FIX results |
| MODIFY | `tests/workflow/harness.mjs` | Record start/end order per call; optional per-label delay |
| MODIFY | `tests/workflow/execute.test.mjs` | Wave-mode and identity scenarios |
| TEST   | `tests/workflow/finalize.test.mjs` | Existing — uses the same harness |

## Interfaces

```js
// args in wave mode (serial args unchanged)
{ workItem, mode: 'wave', settings /* maxParallelLanes when set */, lanes: [{ lane, worker, dependsOn: [], workspace, specs }] }
// return: unchanged shape { lanes, skipped }; lanes in input order
```

- Wave mode runs `runLane` for every lane through `parallel()`, at most `settings.maxParallelLanes` at a time (chunked in input order when there are more). A lane with a non-empty `dependsOn` in wave mode is skipped with reason `wave lanes must be independent`.
- Identity checks (both modes): a WORKER result whose `lane` differs from the lane run is treated like a dead worker (`failedAt` = first spec, failure names the mismatch); a CONVERGE or FIX result whose `specId` differs from the one dispatched is treated like a missing result for that spec.
- Harness: `run()` records `{ label, start, end }` (monotonic counters) per call and accepts `delays: { [label]: ms }`.

## Acceptance

### Functional
- [ ] **Given** wave mode with lanes A and B, `maxParallelLanes: 2`, and lane A's worker delayed, **Then** the harness records lane B's worker starting before lane A's worker ends, and `maxActive` counts both.
- [ ] **Given** wave mode with three lanes and `maxParallelLanes: 2`, **Then** no more than two lane workers are ever active at once, and the result lists all three lanes in input order.
- [ ] **Given** a WORKER reply `{ lane: "B", … }` to lane A's worker call, **Then** lane A is not finished, its `failure` names the lane mismatch, and none of B's claimed commits are recorded for A.
- [ ] **Given** a converge reply whose `specId` differs from the dispatched spec, **Then** that spec is not graded `pass`.
- [ ] **Given** no `mode` (serial), **Then** every existing scenario passes unchanged and the log still says `(serial)`.

### Tests
- [ ] `node tests/workflow/execute.test.mjs` prints a summary line ending `0 failed`
- [ ] `node tests/workflow/finalize.test.mjs` prints a summary line ending `0 failed`

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: Wave mode with lanes A and B, maxParallelLanes 2, lane A delayed: harness records B starting before A ends, maxActive counts both (Test wave/1 (execute.test.mjs:320-330) passes. Code: wave scheduler at execute.js:510-539 uses parallel() for the chunk; harness.mjs:34-35 records start/end monotonic counters and tracks maxActive. With lane:A delayed 30ms, B.start < A.end holds.)
- [x] PASS: Wave mode with 3 lanes, maxParallelLanes 2: no more than 2 workers active at once; results in input order (Test wave/2 (execute.test.mjs:332-340) passes. Chunking at execute.js:523 (i += cap) produces chunks [A,B] then [C]. parallel() (Promise.all) runs each chunk, so at most 2 active. Results pushed per chunk in input order.)
- [x] PASS: WORKER reply {lane:'B'} to lane A: lane A not finished, failure names lane mismatch, none of B's commits recorded for A (Test identity/1 (execute.test.mjs:349-355) passes. Code at execute.js:479-487: w.lane !== l.lane triggers failedAt = todo[0].specId, failure includes 'lane mismatch', returns r before recording any commits from w.)
- [x] PASS: Converge reply whose specId differs from dispatched spec: that spec is not graded pass (Test identity/2 (execute.test.mjs:357-362) passes. Code at execute.js:374-379: g.specId !== s.specId triggers block(), returns false. The spec is blocked, never graded pass.)
- [x] PASS: No mode (serial): every existing scenario passes unchanged, log says (serial) (Test 'serial: no mode -> log still says (serial)' (execute.test.mjs:372-375) passes. All SPEC-004 serial tests (lines 47-105) pass. Serial scheduler at execute.js:564 logs '(serial)'. Wave scheduler only triggers when args.mode === 'wave' (line 510).)
- [x] PASS: node tests/workflow/execute.test.mjs prints summary line ending 0 failed (Output: 'execute.test.mjs: 39 passed, 0 failed')
- [x] PASS: node tests/workflow/finalize.test.mjs prints summary line ending 0 failed (Output: 'finalize.test.mjs: 9 passed, 0 failed')
- [x] PASS: python3 -m unittest tests/static_test.py exits 0 (Output: 'Ran 10 tests in 0.039s / OK' with exit code 0)
