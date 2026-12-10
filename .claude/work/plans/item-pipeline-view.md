# Implementation Plan: Item pipeline view (`/workflows` sections + timeline)

> **Goal**: Click an item's run in `/workflows` and see its whole pipeline: every phase as a section in flow order, with status and time in each section's title and the live phase's agents inside it. Get a timeline of when each phase started and ended, how long it took, and how much of that time was spent waiting on you.
> **Status**: Draft, revision 2 (applies the review of revision 1 and spikes 2–3)
> **Created**: 2026-12-09

---

## Problem Statement

### Current State
- Three steps run as Workflows, each as its own run with its own sections: `review-plan-agents` ("Review"), `execute-lanes` (one `Lane A · <spec titles>` section per lane, created at runtime), and `finalize-agents` ("Finalize", "Verify").
- A section only appears once an agent runs in it, and its counter (`0/1`) counts only the agents that have started. In a running `execute-lanes`, one `lane:A` agent implements every spec of the lane, so a 31-minute run shows `Lane A … 0/1 · Running`. Nothing says which spec is in progress or what's left (screenshot, 2026-12-09).
- Plan writing, spec writing, the hand-off check and human gates run in the main session. None of them appear in `/workflows`.
- `item_state.py` knows the phase and state, but no times.

### Desired State
- Every item run in `/workflows` shows the item's whole pipeline: `✓` done phases with commit and duration, the `▶` live phase with its agents (one per spec), and `·` pending phases.
- `/speclane:status <item>` shows a text timeline and an HTML pipeline strip.
- The v1 `item.state` snapshot can carry an optional, additive timeline.

---

## Rendering spikes (done before this plan)

Three throwaway runs, each with 2–4 cheap Haiku agents. The evidence is in their `workflowProgress` and the `/workflows` screenshots you took.

| # | Run | What it showed |
|---|---|---|
| 1 | `spike-pipeline-render` (`wf_0897cd91-c94`) | **Finished view**: every `meta.phases` entry is drawn in `meta` order. One with no agents says "No agents ran in this phase", and a `phase()` call with no agents looks exactly the same as a phase that was never touched. A `phase()` on an unlisted title, like `✓ Intake · a1b2c3d · 3m`, **is drawn as a section with that title**, but after every `meta` section. `opts.phase` with an unlisted title also gets its own section, appended. A nested `workflow()` gets one `▸ name` section with its agents flattened into it. **`log()` lines don't appear anywhere in the panel.** Each agent row shows ✓/running, tokens and time. |
| 2 | `spike-pipeline-running` (`wf_316b342f-cdb`) | With **no `meta.phases`**, sections are ordered by **creation**: `phase()` calls with no agents still create sections. The live section was created last, so it landed after `Finalize (pending)`. |
| 3 | `spike-pipeline-running-2` (`wf_3e2cefd9-522`) | Creating every section in pipeline order up front, including the live one, then running agents with `opts.phase` = the live title, gives the right order. |
| — | Running view (screenshots) | A running run shows its sections with a counter and dots, and agents as `Running`. Whether a running run also shows its **empty** sections wasn't caught: spikes 2 and 3 finished in about 15 s. The design doesn't depend on it (Decision 2). |

Side observation: workflow agents can see the `ccd_session` tools. A Haiku agent in spike 1 tried `hand_off_to_session`, and auto mode denied it. Nothing in this plan gives agents new tools.

---

## Design Decisions

### Decision 1: No new workflows; the three existing ones take an optional `pipeline`
**Options considered**:
1. Six generated per-type workflows that inline the three bodies (revision 1). This means about 5,100 lines of copied highRisk code, six new slash commands, and a generator. Rejected in review.
2. `log()` lines only. Rejected: the panel doesn't show logs (spike 1).
3. **Chosen**: `review-plan.js`, `execute.js` and `finalize.js` each take an optional `args.pipeline`, built by Python (Decision 4).

**How it works**: when `pipeline` is set, a short prelude, the same block in all three files, runs before any agent.
- It omits `meta.phases` for that run: there is no `meta` entry to append after, because the `meta.phases` literal is removed from `review-plan.js` and `finalize.js`, and `execute.js` already has none. Without `pipeline`, those two files call `phase('Review')` and `phase('Finalize')` / `phase('Verify')` themselves, so their sections look as they do today.
- It calls `phase(title)` for every entry of `pipeline.sections`, in order.
- It sends each agent to the section that `pipeline.route` names for it: one live section, or for execute one section per lane.

**Without `pipeline`**, every `opts.phase`, label, prompt and return value is byte-identical to today. A static test checks that the prelude block is identical in all three files. Scripts can't import modules.
**Why**: there is no new code path for execution, labels are unchanged (harness parity is a deep-equal), and there are no new commands.

### Decision 2: Section titles carry the status, including "what's left"
Since logs are invisible and a section has no state of its own, **the title is the only status channel**. Titles are rendered once in Python (`item_state.py --timeline`, Decision 4), and the workflows use them verbatim:

```
✓ Plan · 325e205 · 1h15m (you ≈40m)
✓ Spec · f720465 · 25m
✓ Approve · 1c102a4 · 14m (you)
▶ Execute · Lane A · 2/3 specs · converge rounds ≥1
· Execute · Lane B · 2 specs (pending)
· Finalize (pending)
```

- The live title also names what comes after it, for the case where a running run hides empty sections: `▶ Execute · Lane A · 2/3 specs · then Lane B, Finalize`.
- Titles are capped at 80 characters, built from fixed glyphs and phase names, and contain no repo free text: no spec titles, no `why`.
- A step run ends **without** a "Waiting on you" section. It can't know the state the skill records after it. That belongs to the draw run (Decision 5).

### Decision 3: Execute runs one worker per spec when `pipeline` is set (recommended; your call)
**Context**: one worker per lane is why a lane shows `0/1 · Running` for 31 minutes. Converge already runs per spec. The hand-off check already requires every spec to stand on its own.
**Options**:
1. Keep one worker per lane. The section then shows only `lane:A Running`.
2. **Per-spec worker** (recommended): `lane:A:SPEC-001`, `converge:SPEC-001`, `lane:A:SPEC-002`, … each with its own ✓, tokens and time.
   - Each worker's prompt adds the lane's earlier spec ids and their commit shas ("already implemented in this lane: …; read their diffs if you need context").
   - A worker failure stops the lane at that spec, exactly as a lane worker failing at that spec does today (`failedAt`).
   - Return shapes are unchanged.
**Scope**: opt-in through `settings.workerPerSpec` (default `true` when `pipeline` is set, `false` otherwise). The default path and its 41 harness scenarios stay byte-identical. New scenarios cover per-spec mode: success, failure at spec 2, resume with spec 1 already committed, and wave mode.
**Cost**: more agent starts (about 50k tokens of system prompt each), and no carry-over of in-context understanding between specs. `execute.js` is `highRisk`, so finalize runs the cross-model verify.

### Decision 4: Timeline in `item_state.py`, computed only on request
- `item_state.timeline(root, ref, item_rel, row, now)` is a function. `item_state.py <item> --timeline` and `item_status.py <item>` call it for the **winning copy's branch**, reading `git log <ref>` from the repo root, never through a temporary worktree.
- It never runs for `--all`, `--inbox`, or plain `<item>`, so `/speclane:next` and pre-flight keep their cost. Any exception becomes `timeline: {"error": "…"}`: the state and the exit code never change, and a test covers broken history.

**Phase state** comes from reconcile's walk (`done`, `current`, `pending`, `waived`, `dropped`). **Times** come from git **author** time (`%at`), which survives rebase and cherry-pick. The history is read without `--first-parent` and ordered by author time. Wave-lane merges are covered by tests.

**End of each phase**:
- **record**: the latest commit that added or changed `phases/<phase>.md` with `exit: pass`, and only if that record exists at `ref`. A redone phase is therefore pending, not shown with its old pass.
- **derived** (`spec`, `approve`, `execute`): re-run the existing `derived_pass()` on the spec frontmatter at each commit that touched `specs/`. The end is the **last fail→pass transition**, which handles undefer, re-approval, lead revocation and specs added later.
- **legacy finalize**: the commit that added the validation report.
- **pre-item `Plan`**, for types with no `review` phase: from the first commit of `plans/<slug>.md` (else `context/PLAN.md`) to the first commit that holds the item's spec files.

**Start** = the previous phase's end. **Clamping**: an end before its start (`--redo decide` after approval, or a rewritten history) is clamped to the start, and the phase gets `estimate: true`. When drafts and approvals land in one commit, approve has length 0 and `estimate`.

**Passed but not committed** (uncommitted approvals or work that reconcile counts): `end: now`, `estimate`, and `uncommitted`.

**Agent time and wait**:
- The actor is the **effective actor** from reconcile: type `actors`, then the lead override. The lead state is the current one, as documented.
- `human` phases: the whole span is `you`.
- `agent` and `lead` phases: `agent` is the sum of every `Agent-Time: <s>` trailer on commits in (start, end], clamped to the span. The rest is `unmeasured`, never `you`.
- Pre-plan time and phases with no trailer (every item made before this change) show `≈`.

**Execute detail**: `lanes {A: {done, total}}`, `specs {done, total}`, and `converge_rounds_min`. Reconcile's `out['specs']` gains `rounds`. The total is a lower bound, because rounds reset on unblock.

**Output** gains `timeline: {now, phases: [...], total: {...}, pipeline: {sections, route}}`. `pipeline` is the Decision 2 rendering, so the workflows only paste it.

### Decision 5: Who writes `Agent-Time`, and the draw run
- **Agent-Time writers.** The trailer is measured from Workflow launch to the completion notice, with `date +%s` on both sides. Workflow runs in the background, so a timer around the call itself would measure nothing. The flag is on:
  - `item_records.py write`, `finalize` and `handoff-record`, which take `--agent-time N`;
  - execute's bookkeeping commit;
  - review-plan's report, which isn't committed by a skill, so the user's commit carries none, and plan agent time shows `≈`.
- **Draw run.** `/speclane:next {item} --draw` launches `execute-lanes` with `{ pipeline, lanes: [] }`. It runs no agents, and its last section is `Waiting on you: <why>` (title only, at most 80 characters, with `why` cut short and stripped of newlines) or `Next: <phase>`. It only draws, so the status skill stays read-only. `next`'s gate output mentions `--draw` once. A draw run is **not** launched automatically at every gate: each run adds a `/workflows` entry. You can ask for automatic draws later.

### Decision 6: Skills pass `pipeline`; `pipelineView` switches it off
- Execute, finalize and review-plan (when the plan belongs to an item) run `item_state.py <item> --timeline` before their Workflow call and pass `timeline.pipeline` as `args.pipeline`. In wave mode it is recomputed per wave.
- `.claude/speclane.json` gets a new `pipelineView`, default `true`, added to the schema and docs. When it is `false`, or the timeline came back as `{error}`, the skill passes **no** `pipeline`, and the call is byte-for-byte today's.
- The choice is made before the call. A failed run is reported and never retried another way.
- Hand-off check stays an `Agent()` call in init (its JSON and observed-model contract is unchanged). It appears in the timeline only.

### Decision 7: Snapshot field, after the bridge merges (SPEC drafted deferred)
- Once the ADR-0005 bridge's `item.state` builder is on `origin/main`, `data` gains an optional `timeline`: phases with `start` and `end` for done phases, `start` only for the live phase, and no totals that depend on `now`. Content changes only when git changes, so the ADR-0005 id rule (hash of `data` plus tip) holds unchanged.
- The field is additive: ADR-0005 already says consumers ignore unknown v1 fields.
- **agent-board's Items view would need**:
  1. pass `data.timeline` through (a validator that rejects it would be a conformance bug under ADR-0005);
  2. a per-item strip from `timeline.phases`, with a minimum cell width;
  3. live elapsed time computed from `start`;
  4. `≈` for null or estimate values, never 0;
  5. optionally, a total for "waiting on you";
  6. snapshot ordering unchanged (`tip_time`, then `at`, then `id`).

  agent-board itself isn't edited.

---

## Architecture

```
scripts/item_state.py     + timeline(), --timeline, rounds in specs, pipeline rendering
scripts/item_records.py   + --agent-time on write / finalize / handoff-record
scripts/item_status.py    + text timeline, HTML strip (TIMELINE_CLASS, ≈ in LEGEND)
workflows/{execute,review-plan,finalize}.js   + optional pipeline prelude; execute + workerPerSpec
skills/{execute,finalize,review-plan,next}/SKILL.md, schema, docs/config.md, docs/runbook.md
.claude/speclane.json     highRisk unchanged (execute.js and its SKILL.md are already in it)
tests: static (prelude identical, dispatch names unchanged), workflow harness, scripts
```

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | `timeline()` phase boundaries: record, derived (last fail→pass), legacy, pre-item Plan, waived, dropped; author time; clamping; `--timeline` flag; error isolation | P0 | — |
| SPEC-002 | Timeline wait and agent time: effective actor, `Agent-Time` sums, `unmeasured`; execute detail and `rounds`; `item_records --agent-time` | P0 | SPEC-001 |
| SPEC-003 | `timeline.pipeline` rendering: section titles (80-char cap, fixed vocabulary) and routes | P0 | SPEC-002 |
| SPEC-004 | `/speclane:status <item>`: text timeline and HTML strip for the winning branch; "timeline unavailable" row | P1 | SPEC-002 |
| SPEC-005 | Pipeline prelude in review-plan and finalize workflows (default output unchanged; prelude-identity static test) | P0 | — |
| SPEC-006 | Execute: pipeline prelude, lane routing and `workerPerSpec` (default path byte-identical; new harness scenarios) | P0 | SPEC-005 |
| SPEC-007 | Skills: `pipelineView` config and schema; execute, finalize and review-plan pass `pipeline` and Agent-Time; `next --draw`; runbook | P1 | SPEC-003, SPEC-006 |
| SPEC-008 | Optional `timeline` in the v1 `item.state` snapshot (**drafted `deferred`** until the bridge merges) | P2 | SPEC-001 |

### Lanes (advisory)

| Lane | Specs (in order) | Depends on lanes |
|------|------------------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004 | — |
| B | SPEC-005, SPEC-006 | — |
| C | SPEC-007 | A, B |

SPEC-008 stays deferred and outside the lanes until the bridge is on `origin/main`.

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| A highRisk `execute.js` regression | The default path is byte-identical: all 41 existing scenarios pass unchanged. Per-spec mode gets its own scenarios. Finalize's cross-model verify covers `execute.js`. |
| Heuristics misplace a boundary | Each phase carries its `commit`, and doubtful cases get `estimate`. There are tests for redo, undefer, re-approval, drafts-and-approvals in one commit, a rebased item, an item read on `main` after merge, waived, dropped, and legacy. A golden check over this repo's own items is recorded in the PR. |
| Timeline breaks `next` or pre-flight | It is only computed on request and isolated by try/except. A broken-history test checks that state is unchanged. |
| Repo text in titles | Titles use fixed vocabulary, hashes and numbers only. `why` appears only in the draw run's last section, cut short and single-line. |
| Running view hides empty sections | The live title names what comes next (Decision 2). |
| Per-spec workers cost more tokens | Opt-out with `settings.workerPerSpec: false`. |

**Rollback**: revert the merge commit (`git revert -m 1 <merge>`). For the `/workflows` change alone, `"pipelineView": false` in `.claude/speclane.json` makes every dispatch identical to `origin/main`. The timeline is additive and opt-in.

---

## Success Criteria

- [ ] An execute run on an item shows the pipeline in order: `✓` done phases with commit and duration, a `▶` live lane with one ✓/running row per spec worker and converge, and `·` pending lanes and phases.
- [ ] `/speclane:next <item> --draw` shows the pipeline and a `Waiting on you` section.
- [ ] `item_state.py <item> --timeline` and `/speclane:status <item>` show the timeline, with `≈` for estimates.
- [ ] With `pipelineView: false`, dispatches are identical to `origin/main`, and the existing harness scenarios pass unchanged.
- [ ] `tests/run.sh` and plugin validate pass, CI is green, and an independent check against the specs is done.
