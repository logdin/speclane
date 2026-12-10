---
id: SPEC-005
title: "execute.js: lane sections up front, implement/converge, header"
priority: P0
lane: C
depends_on: []
status: done
commits: [4357b10ce72bc88ed0610162f345c588323e2c56]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

This spec is written against `workflows/execute.js` as logdin/speclane#23 (converge-parallel) left it. #23 is merged on main (0528590), and that is merged into this branch:
- `lanePhase(l)` at line 313 (with LANE_LABEL_MAX = 60);
- `convergePhase(l)` at line 323, used by every `suite:`, `converge:` and `fix:` agent (lines 486, 541, 617);
- the worker's single `lanePhase(l)` call at line 672.

The `/workflows` panel (rendering spikes, plan "Evidence"):
- draws sections in the order they are created, if there are no `meta.phases`;
- never changes a title after creation;
- doesn't show `log()`.

So this spec creates every lane's sections **before** any agent runs, splits each lane into `implement` and `converge`, and adds an optional header section at the top. Prompts, labels, agent order and return values don't change. Only `opts.phase` strings and `phase()` calls change.

**Related**: `workflows/execute.js` (`lanePhase`, `convergePhase`, the serial scheduler loop, the wave branch), `tests/workflow/harness.mjs`, `tests/workflow/execute.test.mjs`.

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `workflows/execute.js` | `implementPhase`, `convergePhase` body, planned-order sections, `pipelineHeader`; header comment |
| MODIFY | `tests/workflow/harness.mjs` | Add a `phase` global, which the harness doesn't have today (see Interfaces) |
| MODIFY | `tests/workflow/execute.test.mjs` | Update section assertions, add section-order scenarios |
| MODIFY | `docs/runbook.md` | The "Lanes" paragraph on `/workflows` groups |

## Interfaces

```js
const implementPhase = (l) => /* `Lane ${l.lane} · implement · <spec titles joined ' → '>`, cut at LANE_LABEL_MAX
                                  like lanePhase; plain `Lane ${l.lane} · implement` when there are no titles */
const convergePhase = (l) => `Lane ${l.lane} · converge`
// args.pipelineHeader?: string   — when a non-empty string: phase(<header cut to 80 code points>) is the FIRST call
// Then, before the first agent: phase(implementPhase(l)); phase(convergePhase(l)) for each lane in planned order.
//   serial: the order the scheduler would run them if every lane finished (first ready lane in input order),
//           leaving out lanes skipped up front for a missing dependency.
//   wave:   the wave's runnable lanes, in input order.

// tests/workflow/harness.mjs: the body function also receives `phase`. Each call is recorded in order,
// interleaved with agent calls, in a list that run() returns alongside `calls`:
//   phase(title)  → returns undefined; records { kind: 'phase', title }
//   run(...)      → { ..., calls, phases: string[] /* titles in call order */, order: Array<{kind:'phase',title}|{kind:'agent',label}> }
// Existing fields of run()'s result keep their shapes, so existing scenarios don't change.
```

## Acceptance

### Functional
- [ ] **Serial order.**
  - **Given** serial lanes A, B (B depends on A) and C, in input order C, B, A,
  - **When** the workflow runs in the harness,
  - **Then** the recorded `phase()` calls are, in order: `Lane C · implement…`, `Lane C · converge`, `Lane A · implement…`, `Lane A · converge`, `Lane B · implement…`, `Lane B · converge`. All of them come before the first `agent()` call.
- [ ] **Header.** **Given** `pipelineHeader: '✓ spec 25m · ▶ execute · · finalize'`, **Then** it is the first `phase()` call. **Given** it is missing, empty or not a string, **Then** no header section is created.
- [ ] **Routing.** Workers run in their lane's `implement` section. `suite:`, `converge:` and `fix:` agents run in its `converge` section.
- [ ] **Lanes that never run.** **Given** lane A blocks, **Then** lane B's sections still exist and get no agents, and the return value is the same as before this change.
- [ ] **Wave mode.** **Given** a wave of lanes D and E, **Then** their four sections are created in input order before any agent runs.
- [ ] **Nothing else changes.** Every existing scenario passes. Assertions are changed only where they check a section name. A test compares each scenario's `(label, prompt, agentType, model, effort, schema)` list and return value with the version before this change.

### Tests
- [ ] `for f in tests/workflow/*.test.mjs; do node "$f" || exit 1; done`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Serial order: given serial lanes C, B (depends A), A in input order C, B, A, phase calls are C implement, C converge, A implement, A converge, B implement, B converge, all before the first agent call (tests/workflow/execute.test.mjs:751-758 — test 'sections: serial lanes get implement + converge sections in planned order, all before the first agent' passes; direct execution confirms phases [Lane C · implement, Lane C · converge, Lane A · implement, Lane A · converge, Lane B · implement, Lane B · converge] all before any agent)
- [x] PASS: Header: given pipelineHeader string, it is the first phase call; missing, empty or non-string produces no header section (tests/workflow/execute.test.mjs:767-779 — test 'sections: pipelineHeader is the first section; missing, empty or not a string -> no header' passes; workflows/execute.js:342-343 checks typeof header === 'string' && header)
- [x] PASS: Routing: workers run in implement section; suite, converge and fix agents run in converge section (tests/workflow/execute.test.mjs:782-797 — test 'sections: workers run in implement; suite, converge and fix agents run in converge' passes; direct execution confirms lane:A -> Lane A · implement, suite/converge/fix -> Lane A · converge. Code: workers at execute.js:698 use implementPhase(l), converge at :566, fix at :641, suite at :510 all use convergePhase(l))
- [x] PASS: Lanes that never run: when lane A blocks, lane B's sections still exist with no agents, and the return value shape is unchanged (tests/workflow/execute.test.mjs:799-806 — test 'sections: a lane that never runs keeps its sections, with no agents in them' passes; direct execution confirms phases include 'Lane B · implement|Lane B · converge' with 0 agents in those sections, return shape {lanes, skipped})
- [x] PASS: Wave mode: given a wave of lanes D and E, their four sections are created in input order before any agent runs (tests/workflow/execute.test.mjs:816-822 — test 'sections: wave lanes get their sections in input order before any agent runs' passes; direct execution confirms phases D implement, D converge, E implement, E converge all before agents. Code: execute.js:746 calls openSections(runnable) before the parallel() loop)
- [x] PASS: Nothing else changes: every existing scenario passes, assertions changed only for section names, and a before/after test compares each scenario's dispatch list and return value with the pre-change version (tests/workflow/execute.test.mjs:825-844 — test 'before/after: every scenario dispatches the same agents and returns the same result as before sections' passes, replaying 400+ recorded runs against the 1b538c8 version and comparing (label, prompt, agentType, model, effort, schema) and return values)
- [x] PASS: for f in tests/workflow/*.test.mjs; do node "$f" || exit 1; done (execute.test.mjs: 74 passed, 0 failed; finalize.test.mjs: 9 passed, 0 failed)
- [x] PASS: tests/run.sh (All suites pass: static 22 OK, workflow harness 83 passed 0 failed, embedded scripts 379 OK, examples ALL PASS)
- [x] PASS: claude plugin validate . (Validation passed with warnings (missing icon/author only, no errors))
