---
id: SPEC-005
title: "execute.js: lane sections up front, implement/converge, header"
priority: P0
lane: C
depends_on: []
status: draft
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

**Starts only after logdin/speclane#23 (converge-parallel) has merged into this branch.** This spec is written against #23's `workflows/execute.js`:
- `lanePhase(l)` (with LANE_LABEL_MAX = 60);
- the new `convergePhase(l)`, used by every `suite:`, `converge:` and `fix:` agent;
- the worker's single `lanePhase(l)` call.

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
| MODIFY | `tests/workflow/harness.mjs` | Provide a recorded `phase` global, if #23 didn't already |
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
