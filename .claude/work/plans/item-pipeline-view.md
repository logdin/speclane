# Implementation Plan: Item pipeline view (`/workflows` sections + timeline)

> **Goal**: Click an item's run in `/workflows` and see its whole pipeline: every phase as a section in flow order, with the live phase's agents inside it and what's left visible. Also show a timeline of each phase's start, end and duration, and how much of it was waiting on you.
> **Status**: Draft, revision 3 (applies the reviews of revisions 1 and 2, and spikes 1–3)
> **Created**: 2026-12-09

---

## Problem Statement

### Current State
- Three steps run as Workflows today, each as its own run: `review-plan-agents` ("Review"), `execute-lanes` (one `Lane A · <spec titles>` section per lane, created at runtime), and `finalize-agents` ("Finalize", "Verify").
- A section appears only once an agent runs in it, and its counter counts only agents that have started. In a running `execute-lanes`, a single `lane:A` agent implements every spec in the lane. So a 31-minute run shows `Lane A … 0/1 · Running`, with nothing about which spec is in progress or what's left (your screenshot, 2026-12-09).
- Plan writing, spec writing, the hand-off check and human gates run in the main session. None of them shows in `/workflows`.
- `item_state.py` knows an item's phase and state, but no times.

### Desired State
- An execute or finalize run, or an explicit draw, shows the item's whole pipeline in `/workflows`:
  - `✓` for done phases, with commit and duration;
  - the sections this run works on, with one ✓/running row per agent, and per spec when you turn that on;
  - `·` for pending phases.
- `/speclane:status <item>` shows a text timeline and an HTML pipeline strip.
- The v1 `item.state` snapshot can carry an optional, additive timeline.

---

## Rendering spikes (done before this plan)

These were three throwaway runs, each with 2–4 cheap Haiku agents. The evidence comes from each run's `workflowProgress` and your `/workflows` screenshots.

| # | Run | What it showed |
|---|---|---|
| 1 | `spike-pipeline-render` (`wf_0897cd91-c94`) | **Finished view**: every `meta.phases` entry is drawn in `meta` order. One with no agents says "No agents ran in this phase", and a `phase()` call with no agents looks exactly like an untouched one. A `phase()` on an unlisted title, such as `✓ Intake · a1b2c3d · 3m`, **is drawn as a section with that title**, but after every `meta` section. An unlisted `opts.phase` likewise gets its own section, appended. A nested `workflow()` becomes one `▸ name` section with its agents flattened into it. **`log()` lines show nowhere in the panel.** Each agent row shows ✓/running, tokens and time. |
| 2 | `spike-pipeline-running` (`wf_316b342f-cdb`) | Without `meta.phases`, sections follow **creation order**, and `phase()` calls with no agents still create sections. The live section was created last, so it landed after `Finalize (pending)`. |
| 3 | `spike-pipeline-running-2` (`wf_3e2cefd9-522`) | Creating every section in pipeline order up front, then sending agents to them with `opts.phase`, gives the right order. |
| — | Running view (screenshots) | Sections show a counter and dots, and agents show `Running`. Spikes 2 and 3 finished in about 15 s, so we never saw whether a running run also shows its **empty** sections. Nothing below depends on that. |

Section titles can't be changed after creation, and a section created mid-run is appended at the end (spike 2). So **a title can only carry status that won't change during the run**. Live progress has to come from the agent rows.

Side observation: workflow agents can see the `ccd_session` tools. In spike 1, a Haiku agent tried `hand_off_to_session` and auto mode denied it. This plan gives agents no new tools.

---

## Design Decisions

### Decision 1: An optional `pipeline` arg on execute and finalize, plus a zero-agent draw workflow
**Options considered**:
1. Six generated per-type workflows that inline the bodies (revision 1). Rejected: about 5,100 lines of copied highRisk code.
2. `log()` lines. Rejected: the panel doesn't show them.
3. **Chosen**: `execute.js` and `finalize.js` take an optional `args.pipeline` (shape below). A new `workflows/item-pipeline.js` (`meta.name: 'item-pipeline'`) runs only the shared prelude and **no agents**, for draws.

`review-plan.js` is **unchanged**. It runs before an item exists, and nothing ties a plan file to an item (review finding). The plan phase still appears in every item's pipeline from git (Decision 4).

**The `pipeline` contract**, rendered by Python (Decision 5) and used verbatim by the scripts:
```json
{ "sections": ["✓ Plan · 325e205 · 1h15m", "✓ Spec · f720465 · 25m", "✓ Approve · 1c102a4 · 14m",
               "Execute · Lane A · SPEC-001..003", "Execute · Lane B · SPEC-004..005", "· Finalize"],
  "route": { "default": "Execute · Lane A · SPEC-001..003",
             "lanes": { "A": "Execute · Lane A · SPEC-001..003", "B": "Execute · Lane B · SPEC-004..005" },
             "verify": null } }
```
- **Prelude** (one identical block in `execute.js`, `finalize.js` and `item-pipeline.js`, checked by a static test): when `pipeline` is set, call `phase(t)` for each `sections` entry in order.
- **Routing**: in execute, an agent's section is `route.lanes[lane]`, else `route.default`. In finalize, it is `route.default`, or `route.verify` for the cross-model verify when set.
- **Bad input**: a malformed `pipeline` (not an object, `sections` not an array of strings, or a route naming a title missing from `sections`) is ignored as a whole, with one `log()` line, and the run behaves as if `pipeline` were unset. It never fails.
- **Execute**: the prelude sits **above** the `lanes.length === 0` early return.

**Default path (no `pipeline`)**:
- **execute**: every `agent()` call is byte-identical to today (prompt, opts and order), and so is the return value. Labels are unchanged in both modes.
- **finalize**: `meta.phases` is removed, because otherwise its `Finalize` and `Verify` sections would sit above the pipeline. On the default path it calls `phase('Finalize')` and then `phase('Verify')` (the latter only when verify runs), so the sections and agent calls are the same. **Known display change**: the meta `detail` text and the Verify `model` annotation no longer show in `/workflows`. The verify agent still passes `model: 'claude-opus-4-6'`, and a scenario asserts that in its call opts instead of in `meta`.
- **Harness**: `tests/workflow/harness.mjs` gains a recorded `phase` global, so the existing scenarios run and section order can be asserted.

### Decision 2: Titles carry only status that is fixed for the run
- **Sections this run won't touch** (done phases, waived ones, later phases) get their status in the title:
  - `✓ Spec · f720465 · 25m (you 5m)`;
  - `~ Review · waived`;
  - `· Finalize`.
- **Sections this run works on** get a title with no count or state:
  - `Execute · Lane A · SPEC-001..003`;
  - one per lane, in run order, including lanes a later wave or a dependency may skip;
  - in wave mode, one per lane of the wave.

  Their progress is the agent rows (✓, running, tokens, time), which the panel already updates live.
- The **draw** run (Decision 6) runs no agents, so every title can carry full status, including `▶ Execute · lanes 1/2 · specs 3/5` and a last `Waiting on you: <why>` / `Next: <step>` section.
- Titles are capped at 80 characters and built from fixed glyphs, phase names, spec-id ranges, short shas and durations. The only repo text is `why`, in the draw's last section, and it is cut to one line and to fit the cap.

### Decision 3: A per-spec execute worker, opt-in (`workerPerSpec`, default `false`)
**Why**: a single lane worker is the reason a lane shows `0/1 · Running` for 31 minutes.

**Semantics (keeps today's converge)**:
- Step 2 becomes one worker per approved spec, run **in order** (`lane:A:SPEC-001`, `lane:A:SPEC-002`, …). Each worker's prompt adds the lane's earlier spec ids and their commit shas.
- The first worker that fails stops the lane, with the same `failedAt` and `notRun` as a lane worker failing at that spec today.
- Step 3 then converges every fresh spec **unchanged**. A grader still sees later lane-mates' commits, so `introducedBy` and fix rounds work as today.
- Return shapes are identical.

**Setting**: its own `.claude/speclane.json` key, independent of `pipeline` and `pipelineView`, so a view switch or a timeline error never changes how code gets implemented. It passes through execute's state script into `settings`, and is added to the schema and docs. The default is `false`, and **this repo turns it on** in its own `.claude/speclane.json`, so it runs on real items first.

**Tests**:
- the default path's 41 scenarios pass unchanged;
- new scenarios for per-spec mode: success, a worker failure at spec 2, resume with spec 1 committed, wave mode, a later spec introducing an earlier spec's failure (`introducedBy`), and an untestable spec 1.

The `execute.js` header comment and the runbook record the trade-off: no in-context carry-over between specs, and more agent starts.

### Decision 4: Timeline data in `item_state.py`, only on request
- **API**: `item_state.timeline(root, ref, item_rel, row, now)` returns data only: phases, times and routes, with no glyphs or wording.
  - `item_state.py <item> --timeline` and `item_status.py` call it for the **winning copy's branch**, using `git log <ref>` from the repo root.
  - It never runs for `--all`, `--inbox` or plain `<item>`, so `next` and pre-flight cost the same as today.
  - Any exception gives `timeline: {"error": "…"}`. State and exit code never change, and a test covers broken history.
- **History walk**: commits are those touching the item folder, from `git log <ref> --format='%H %at' -- <item>` (author time, not first-parent), capped at 500. Past the cap, the earliest phases get `estimate`. At each commit, a **historical loader** reads the README (type, lanes table) and the spec frontmatter with `git show <sha>:<path>`.
- **Phase state** comes from reconcile's walk, and **times** come from git.

**End of each phase**:
- **record**: the latest commit that added or changed `phases/<phase>.md` with `exit: pass`, but only when that record exists at `ref`.
- **derived** (`spec`, `approve`, `execute`): `derived_pass()` on the loaded specs and lanes at each commit, taking the **last fail→pass**. This covers undefer, re-approval, specs added later, and test-first lanes added in a commit that only changes the README. Lead revocation isn't detectable from history, so the claim that it is handled is dropped.
- **approve cap**: hand approvals are often committed only by execute's bookkeeping commit. So `spec` and `approve` ends are capped at the **execute start**: the earliest of the first `Spec: <item>/…` trailer commit's author time and the first bookkeeping commit's author time minus its `Agent-Time`. When capped, the phase is marked `estimate`, and execute starts at the cap.
- **legacy finalize**: the commit that added the validation report.
- **pre-item `Plan`**, for types with no `review` phase: from the first commit of `plans/<slug>.md` (else `context/PLAN.md`) to the first commit holding the item's spec files.

**Rules on top**:
- **Start** = the previous phase's end.
- **Clamp** an end before its start, and mark it `estimate`.
- **Passed with no pass commit**: `end: now`, `estimate`, `uncommitted`.

**Agent time and wait**:
- **actor**: the effective actor from reconcile (type `actors`, then the lead override; the lead state is the current one);
- **`human`**: the whole span is `you`;
- **`agent` and `lead`**: `agent` is the sum of `Agent-Time` trailers in (start, end], clamped to the span. The rest is `unmeasured`, never `you`. With no trailers, `agent` is `null` and the phase is marked `≈`.

**Execute detail**: `lanes {A: {done, total}}`, `specs {done, total}`, and `converge_rounds_min`. Reconcile's `out['specs']` gains `rounds`, which reset on unblock, so this is a lower bound.

### Decision 5: All rendering in `item_status.py`
`item_status.py` owns the glyphs, `≈`, the 80-character cap, `TIMELINE_CLASS` and `LEGEND`:
- `item_status.py <item>` adds a `### Timeline` text block and an HTML pipeline strip. The strip uses fixed classes and integer widths, and has a minimum cell width. It shows an explicit "timeline unavailable: reason" row on error.
- `item_status.py <item> --pipeline [--step execute|finalize|draw] [--lanes A,B]` prints the Decision 1 JSON for the run about to start. `--lanes` names the lanes of this run or wave, in order, and the skill passes them from the lane plan it already has.

The status skill stays read-only: it runs only the text and HTML form.

### Decision 6: `Agent-Time` trailer and the draw run
- **`Agent-Time: <s>`** is **Workflow wall time**: from launch to completion notice.
  - The skill writes `date +%s` to `${TMPDIR}/speclane-agent-time/<item>-<step>` before the Workflow call, and reads it back when the notice arrives. If the start file is missing (compaction or crash), the trailer is left out rather than guessed.
  - In wave mode, each wave's time is added to the same file, and the bookkeeping commit carries the sum. If no bookkeeping commit happens, the time stays in the file for the next one.
  - The trailer is written by execute's bookkeeping commit, by `item_records.py finalize --agent-time N`, and by `write --agent-time N` (for recorded agent phases run through `next`).
  - `handoff-record --agent-time N` times the synchronous `Agent()` call with `date` on both sides.
  - Plan review isn't committed by a skill, so plan time shows `≈`.
- **Draw**: `/speclane:next {item} --draw` runs `item_status.py <item> --pipeline --step draw` and launches `item-pipeline` with that pipeline. That means zero agents, every phase with full status, and `Waiting on you` last. `next` gains `Workflow` in its allowed-tools.
  - Run with no args (it is also a slash command), it logs one line and returns `{error}`.
  - Draws are on request only, not automatic at every gate (each run adds a `/workflows` entry).

### Decision 7: Skills pass `pipeline`, and `pipelineView` switches it off
- Execute and finalize run `item_status.py <item> --pipeline --step …` before their Workflow call. Execute runs it per wave in wave mode.
- With `pipelineView: false` (a new key, default `true`, in the schema and docs) or a timeline error, they pass **no** `pipeline`. Execute's agent calls are then identical to `origin/main`.
- The choice is made before the call. A failed run is reported, never retried another way.
- The hand-off check stays an `Agent()` call in init.

### Decision 8: Snapshot field, after the bridge merges (spec drafted `deferred`)
- Once the ADR-0005 bridge's `item.state` builder is on `origin/main`, `data` gains an optional `timeline`.
  - Done phases carry `start`/`end`.
  - The live phase, and any phase whose end is `now`, carry `start` only.
  - There are no totals that depend on `now`.
- Content then changes only when git does, so ADR-0005's id rule (hash of `data` plus tip) holds unchanged. The field is additive, and ADR-0005 already has consumers ignore unknown v1 fields.
- **agent-board's Items view would need**:
  1. pass `data.timeline` through;
  2. show a strip per item, with a minimum cell width;
  3. compute live elapsed time from `start`;
  4. show `≈` for null or estimated values, never 0;
  5. optionally, a total for "waiting on you";
  6. keep the ordering unchanged (`tip_time`, then `at`, then `id`).

  agent-board isn't edited here.

---

## Architecture

```
scripts/item_state.py      + timeline() data, historical loader, --timeline, rounds in specs
scripts/item_records.py    + --agent-time on write / finalize / handoff-record
scripts/item_status.py     + text timeline, HTML strip, --pipeline renderer
workflows/execute.js       + prelude, lane routing, workerPerSpec
workflows/finalize.js      + prelude, routing; meta.phases → phase() calls
workflows/item-pipeline.js NEW: prelude only, no agents (draw)
skills/execute, finalize, next SKILL.md; schema; docs/config.md; docs/runbook.md; .claude/speclane.json (workerPerSpec: true)
tests: harness phase global; workflow scenarios; static (prelude identical, dispatch names + item-pipeline); scripts
```

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | `timeline()` skeleton: `--timeline`, error isolation, record and legacy-finalize boundaries, pre-item Plan, waived and dropped, author time, clamping | P0 | — |
| SPEC-002 | Derived boundaries: historical loader, last fail→pass, approve cap at execute start, 500-commit cap | P0 | SPEC-001 |
| SPEC-003 | Wait and agent time: effective actor, `Agent-Time` sums, `unmeasured`; execute detail and `rounds`; `item_records --agent-time` | P0 | SPEC-002 |
| SPEC-004 | `item_status.py`: text timeline, HTML strip, `--pipeline` renderer (contract + 80-character titles) | P0 | SPEC-003 |
| SPEC-005 | Harness `phase` global; prelude and routing in `finalize.js` (meta.phases → phase()); new `item-pipeline.js`; prelude-identity test | P0 | — |
| SPEC-006 | `execute.js`: prelude above the empty-lanes guard, lane routing; default path byte-identical | P0 | SPEC-005 |
| SPEC-007 | `execute.js`: `workerPerSpec` (ordered per-spec workers, then converge unchanged), header comment | P0 | SPEC-006 |
| SPEC-008 | Config `pipelineView` and `workerPerSpec` (schema, docs, state-script pass-through); execute and finalize skills pass `pipeline` and write Agent-Time | P1 | SPEC-004, SPEC-007 |
| SPEC-009 | `next --draw` through `item-pipeline`; runbook (Lanes, Model routing, pipeline view) | P1 | SPEC-008 |
| SPEC-010 | Optional `timeline` in the v1 `item.state` snapshot (**drafted `deferred`** until the bridge merges) | P2 | SPEC-003 |

### Lanes (advisory)

| Lane | Specs (in order) | Depends on lanes |
|------|------------------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004 | — |
| B | SPEC-005, SPEC-006, SPEC-007 | — |
| C | SPEC-008, SPEC-009 | A, B |

SPEC-010 stays deferred and outside the lanes until the bridge is on `origin/main`.

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| A regression in the highRisk `execute.js` | The default path is byte-identical (41 scenarios pass unchanged). Pipeline and per-spec modes get their own scenarios, and per-spec is opt-in. Finalize runs the cross-model verify. |
| A boundary heuristic puts a phase edge in the wrong place | Each phase carries its `commit`, and doubtful edges get `estimate`. Tests cover redo, undefer, re-approval, uncommitted approval followed by execute (the cap), drafts and approvals in one commit, a rebased item, an item read on `main` after merge, a bug type with a README-only lanes change, waived, dropped and legacy. A golden check over this repo's items is recorded in the PR. |
| The timeline breaks `next` or pre-flight | It runs only on request, behind try/except. A test checks that state is unchanged on broken history. |
| Titles go stale during the run | Only fixed status goes in titles of sections the run touches (Decision 2). |
| Repo text in titles | Titles use a fixed vocabulary. `why` appears only in the draw's last section, as one line within the cap. |
| finalize's display loses `detail` and model text | This is a known, documented change. The model pin is still asserted in the call opts. |

**Rollback**: revert the merge commit (`git revert -m 1 <merge>`). Short of that, `"pipelineView": false` puts execute's dispatch back to `origin/main` exactly, and finalize's too, apart from the known `meta.detail` display change. `"workerPerSpec": false` brings back lane workers. The timeline is additive and computed only on request.

---

## Success Criteria

- [ ] An execute run on an item with `workerPerSpec` shows, in order:
  - `✓` done phases with commit and duration;
  - one section per lane of the run, with ✓/running rows per spec worker and converge;
  - `·` later phases.
- [ ] `/speclane:next <item> --draw` shows the pipeline with full status and `Waiting on you`.
- [ ] `item_state.py <item> --timeline` and `/speclane:status <item>` show the timeline, with `≈` for estimates.
- [ ] Without `pipeline`, execute's agent calls equal `origin/main` (the 41 scenarios pass unchanged).
- [ ] `tests/run.sh` and plugin validate pass, CI is green, and an independent check against the specs is done.
