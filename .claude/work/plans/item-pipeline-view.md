# Implementation Plan: Item pipeline view (status timeline, live lane progress, `/workflows` lanes up front)

> **Goal**: See an item's whole pipeline, what is done, what is running, what is left and what took long, with a timeline of each phase that includes the time it waited on you.
> **Status**: Approved, revision 4 (approved by you 2026-12-09), with coordination amendments from after the bridge merged (see "Coordination")
> **Created**: 2026-12-09

---

## Problem Statement

### Current State
- Three steps run as Workflows, each as a separate run:
  - `review-plan-agents` ("Review");
  - `execute-lanes` (one `Lane A · <spec titles>` section per lane, created when the lane starts);
  - `finalize-agents` ("Finalize", "Verify").
- In `/workflows` a section only appears once an agent runs in it. Its counter counts only agents that have started. One `lane:A` worker implements every spec in the lane, so a 31-minute run shows `Lane A … 0/1 · Running`: nothing says which spec is underway or what is left (your screenshot, 2026-12-09).
- Plan writing, spec writing, the hand-off check and human gates run in the main session.
- `item_state.py` knows an item's phase and state, but not when anything happened. `/speclane:status <item>` shows lanes and specs, with no times and no live progress.

### Desired State
- **`/speclane:status <item>` is the main view.** Run it at any time, including during a run, from the same session or another one, to see:
  - a pipeline timeline: each phase with start, end, duration, and time spent on you;
  - live lane progress: per spec, committed (when), in progress, or left, plus how long the current run has been going.

  It works as text and in the HTML page it already writes.
- **In `/workflows`, an execute run shows**, from its first second:
  - one header section with the item's pipeline on one line;
  - every lane it will run, each split into `implement` and `converge` sections. Lanes that haven't started show as empty sections.
- The v1 `item.state` snapshot can carry the timeline (deferred until the ADR-0005 bridge merges).

---

## Evidence

### Rendering spikes
Three throwaway runs (`wf_0897cd91-c94`, `wf_316b342f-cdb`, `wf_3e2cefd9-522`) plus your `/workflows` screenshots showed:
- `meta.phases` entries are always drawn, in `meta` order. An empty one shows "No agents ran in this phase", whether it is done or was never reached.
- A `phase()` or `opts.phase` title not in `meta` gets its own section, placed **after** all `meta` sections. Without `meta.phases`, sections appear in **creation order**, and a `phase()` call with no agents still creates one. Status text in a title renders well, for example `✓ Intake · a1b2c3d · 3m`.
- **A title can't change after the section is created**, and a section created mid-run is added at the end.
- **`log()` lines aren't shown in the desktop panel.**
- A nested `workflow()` becomes one `▸ name` section at the end, with the child's sections flattened into it.
- Agent rows show ✓ or running, tokens and time.

### Final design review (2 independent agents, after revision 3)
- One agent designed from the goal and spike facts **without seeing the plan**.
- The other challenged revision 3 (verdict: TRIM).
- Both reached the same conclusions:
  - **The data for "what's left" already exists.** Every spec lands as its own commit with a `Spec: <item>/SPEC-NNN` trailer (the worker contract). Execute's state script already reconciles those trailers, including lane branches, and reports a spec's uncommitted `## Files` paths as `dirty`. The gap is in the display, not the data.
  - **Rebuilding phase times from history** (re-running the spec checks at every commit, capping approve, estimates everywhere) is where review rounds 1 and 2 kept finding bugs. Recording a start time on commits the skills already make is exact, and far less code.
  - **Per-section status titles** in `/workflows` are frozen at launch, so they mostly repeat what the status view shows better. One header line is enough.
  - **One worker per spec** is the only way `/workflows` can show a live row for each spec. But it changes how code gets built, so it is judged as its own change, not as part of a view feature.

---

## Design Decisions

### Decision 1: `/speclane:status <item>` is the primary surface
- **Why**: it reads git, so it covers every phase, including ones run in the main session. It works during a run and across sessions, and it already writes a self-contained HTML file.
- **Rejected alternatives**:
  - an Artifact: repo data would go to a hosted page, which goes stale unless republished;
  - the session task list: per-session only, with no history;
  - Claude Code's workflow journals: local to one machine, an undocumented format, and lost to cleanup;
  - agent-board: later, through the snapshot (Decision 6).
- **Read-only**: the status skill stays read-only (`Read`, `Bash`; `test_status_skill_is_read_only` unchanged).

### Decision 2: Timeline data comes from commit times plus a recorded `Started:` trailer
**`item_state.timeline(root, ref, item_rel, row, now)`** returns data only, with no glyphs. `item_state.py <item> --timeline` and `item_status.py <item>` call it for the **winning copy's branch**, with `git log <ref>` from the repo root.
- It never runs for `--all`, `--inbox` or a plain `<item>`, so `/speclane:next` and pre-flight cost the same as today.
- Any exception gives `timeline: {"error": "…"}`. It never changes `state` or the exit code (a test covers broken history).
- The phase **state** comes from reconcile's walk (`done`, `current`, `pending`, `waived`, `dropped`). **Times** are git author times (`%at`), which survive rebase.

**Phase ends.** The rules are simple and forward-looking; there is no replay of spec checks at past commits:
- **Record phases**: the latest commit that added `phases/<phase>.md`. Used only when that record exists at `ref`, so a redone phase is pending.
- **spec**: the first commit that adds the item's spec files.
- **approve**: the last commit before execute's first run that changes a spec's `status:` line to `approved`. When approvals land with execute's bookkeeping commit (hand approvals are often committed only there), approve ends at **execute's recorded `Started:`** time, which is exact.
- **execute**: the commit at which reconcile's `all-done` first holds for the specs as they stand at `ref`. In practice that is the last `chore(specs): <item> status` commit.
- **legacy finalize**: the commit that adds the validation report.
- **pre-item `Plan`** (types with no `review` phase): from the first commit of `plans/<slug>.md` (else `context/PLAN.md`) to spec's end.

Each phase's **start** is the previous phase's end. An end that comes before its start is clamped to the start and marked `≈`. The current phase ends at `now`, marked `≈`.

**`Started: <epoch>` trailer.** Skills record `date +%s` when they start a run and put it on the commit that closes that run:
- `item_records.py write`, `finalize` and `handoff-record` take `--started N`;
- execute adds it to its bookkeeping commit, once per run and once per wave in wave mode;
- finalize adds it to its record commit.

Each trailer gives one **run**: from `Started` to that commit's time.

**Who was waiting.** Each phase uses the **effective actor** from reconcile: type `actors`, then the lead override.
- **human**: the whole span is `you`.
- **agent or lead**: `agent` is the sum of the phase's runs, clamped to the span. The gaps before and between runs are `you`: the item was ready and waiting for someone to start it.
- **No trailers**: every item from before this change, and init's own spec writing, which no skill commits outside lead mode. These spans show as `≈`, with no split.

`Started:` is timing metadata only. No state is ever derived from it (ADR-0003).

**Execute detail**:
- `lanes {A: {done, total}}`;
- `specs {done, total}`;
- per spec, its trailer commit time;
- `converge_rounds_min`: reconcile's `out['specs']` gains `rounds`. Rounds reset when a spec is unblocked, so the sum is a lower bound.

### Decision 3: Live lane progress in the status view
`item_status.py <item>`'s lanes table gains one state per spec:
- **committed**, from its `Spec:` trailer commit: time, plus age ("12:05, 14m ago");
- **in progress**: the first approved spec of a running lane with `dirty` files (the lane worktree included in wave mode), else the first approved spec of that lane;
- **left**: everything else.

**Run marker.**
- Execute writes `${TMPDIR}/speclane-run/<item>.json` (`{started, lanes}`) just before its Workflow call, and removes it after bookkeeping.
- The status view shows "execute running 31m · lane A 1/3 · next SPEC-002" when the marker exists, and "a run may still be active (marker 4h old)" past a staleness limit.
- The marker never affects state.

### Decision 4: `/workflows` for execute: every lane up front, split into implement and converge
- **Planned order.** Before running anything, the serial scheduler works out its planned order: the same "first ready lane in input order" rule, assuming every lane finishes.
- **Sections.** It then calls `phase()` for each lane in that order, two sections per lane:
  - `Lane A · implement · <spec titles>`, cut as today by `lanePhase`;
  - `Lane A · converge`.
- **Which agents go where.** The worker goes in the first. Converge and fix agents go in the second. A running lane then reads as "implement running · converge not started", fix rounds appear as extra rows, and lanes still to come show as empty sections.
- **Wave mode**: the same for the wave's lanes.
- **Lanes that are skipped later stay empty.** Titles never say "queued" or "pending", because a title can't change.
- **Agent calls are unchanged**: prompts, labels, order and return values. Only `opts.phase` strings change. The existing assertions on section names (`execute.test.mjs` lines 20, 30, 38–42 and 185) are updated, and new scenarios assert the section creation order for serial, wave, skipped and resumed lanes.
- **Not touched**: finalize and review-plan.

### Decision 5: One pipeline header section in execute runs
- Execute takes an optional `args.pipelineHeader`. It is created as the **first** section, with no agents.
- `execute.js` has no `meta.phases`, so it does come first.
- The string is rendered by `item_status.py <item> --pipeline-header`. It uses fixed glyphs and phase short names, includes durations only while it fits in 80 characters, and contains no repo free text. Example: `✓ plan 1h15m · ✓ spec 25m · ✓ approve 14m (you) · ▶ execute · · finalize`.
- When the header can't be rendered (timeline error), execute passes no header, and the run looks exactly like Decision 4 alone.
- There is no config key: the header is one empty section, and you can opt out by reverting.

### Decision 6: Snapshot field (the bridge has merged, logdin/speclane#21)
- The `item.state` builder in `scripts/outbox.py` adds an optional `timeline` to `data`:
  - done phases carry `start` and `end`;
  - the current phase carries `start` only;
  - no totals that depend on `now`;
  - execute detail as counts only (lanes and specs done out of total), with no rows per spec.
- **Size guard:** agent-board rejects a whole snapshot whose pretty-printed (indent 2) feed body is over 10,000 characters (`too_large`, no retry; agent-board main 9ffecee, ingest.ts:85-86, events.ts:46). So when `json.dumps(data, indent=2)` with the timeline would be over 8,000 characters, the timeline is left out and the snapshot ships without it. A test covers this.
- That way the content changes only when git changes, and ADR-0005's id rule holds unchanged. The field is additive.
- **What agent-board's Items view would need**:
  1. pass `data.timeline` through;
  2. a strip per item with a minimum cell width;
  3. live elapsed time computed from `start`;
  4. `≈` for unknown values, never 0;
  5. optionally, a total for "waiting on you";
  6. ordering unchanged (`tip_time`, then `at`, then `id`).

  agent-board is not edited here.

### Not in this plan (follow-ups)
- **One worker per spec in execute.** On its merits (resume granularity, failure isolation, smaller contexts) against the loss of in-context carry-over. It belongs in its own item, since it changes how code gets built.
- A pipeline header in finalize runs. It would mean dropping finalize's `meta.phases`, which loses the `detail` and model text shown in `/workflows`.
- `next --draw` (a zero-agent workflow that only draws the pipeline).
- A Monitor in execute that posts one line per spec commit to the main session.

### Coordination (after the bridge merged, 2026-12-09)
- **The bridge is merged** (logdin/speclane#21, 1285a41). This branch includes it (merge 9541fdd). The status skill now also appends board snapshots, still with only `Read` and `Bash`, so Decision 1's read-only claim holds.
- **converge-parallel** ("Speed up execute's converge step", branch `claude/unruffled-turing-4267f4`) merges **first**. It agreed that:
  - every converge-side agent (`suite:<lane>:<n>`, `converge:<spec>`, `fix:<spec>:<n>`) takes its section from one helper, `convergePhase(l)`;
  - the worker keeps a single `lanePhase(l)` call site;
  - `lanePhase` and its 60-character cap stay as they are;
  - the runbook's progress-group paragraph stays one paragraph.

  SPEC-005 then makes two small helper changes: the worker's section becomes `Lane X · implement · <titles>`, and `convergePhase` returns `Lane X · converge`.
- **agent-board** accepts unknown `data` keys but doesn't store them (event-v1.ts:1-4). After spec approval, send it the final timeline shape. It plans the storage, the `/items` field and a text strip as its own item.

---

## Architecture

```
scripts/item_state.py    + timeline() (data), --timeline, rounds in specs
scripts/item_records.py  + --started on write / finalize / handoff-record
scripts/item_status.py   + timeline text + HTML strip, live lane progress, run marker, --pipeline-header
workflows/execute.js     + planned-order lane sections (implement / converge), optional pipelineHeader
skills/execute/SKILL.md  + Started: on bookkeeping commits, run marker, pass pipelineHeader
skills/finalize/SKILL.md + --started on the record
skills/init/SKILL.md     + --started on handoff-record (lead mode)
docs/runbook.md          Lanes section, status view
tests: scripts (timeline cases, status rendering), workflow (section order), static (unchanged dispatch names)
```

`highRisk` already covers `workflows/execute.js` and `skills/execute/SKILL.md`, so finalize runs the cross-model verify.

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | `item_state.timeline()` data: phase ends (record, spec, approve, execute, legacy finalize, pre-item Plan), runs from `Started:`, effective actor and wait split, execute detail plus `rounds`, `--timeline`, error isolation | P0 | — |
| SPEC-002 | `item_records.py --started` on write, finalize and handoff-record (the trailer on their commits) | P0 | — |
| SPEC-003 | `item_status.py <item>`: text timeline and HTML pipeline strip (fixed `TIMELINE_CLASS`, `≈` in LEGEND, "timeline unavailable" row) and `--pipeline-header` | P0 | SPEC-001 |
| SPEC-004 | `item_status.py <item>`: live lane progress (committed, in progress, left) and the run marker | P0 | SPEC-003 |
| SPEC-005 | `execute.js`: planned-order lane sections split into implement and converge, optional `pipelineHeader` first; agent calls unchanged. **Starts after converge-parallel merges.** | P0 | converge-parallel PR |
| SPEC-006 | Skills: execute (Started on bookkeeping commits, run marker, header), finalize and init (`--started`); runbook | P1 | SPEC-002, SPEC-004, SPEC-005 (and so converge-parallel) |
| SPEC-007 | Optional `timeline` in the v1 `item.state` snapshot (`outbox.py` builder), counts only, 8,000-character size guard | P1 | SPEC-001 |

### Lanes (advisory)

| Lane | Specs (in order) | Depends on lanes |
|------|------------------|------------------|
| A | SPEC-001, SPEC-003, SPEC-004, SPEC-007 | — |
| B | SPEC-002 | — |
| C | SPEC-005 | — |
| D | SPEC-006 | A, B, C |

Lane C (SPEC-005) waits for converge-parallel to merge. Lanes A and B can run before that.

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| A phase boundary lands in the wrong place | The rules are simple and exact wherever `Started:` exists. Every phase carries its `commit`, and unknown times show `≈`. Tests cover: redo, drafts and approvals in one commit, approvals committed with the bookkeeping commit, a rebased item, an item read on `main` after merge, waived, dropped, legacy, and an item with no trailers. A golden check runs over this repo's items and is recorded in the PR. |
| The timeline breaks `next` or pre-flight | It is only computed on request, behind try/except. A test checks that state is unchanged when history is broken. |
| A regression in the high-risk `execute.js` | Only `opts.phase` strings and `phase()` calls change. All other assertions on agent calls and return values stay byte-identical across the 41 scenarios. Finalize's cross-model verify covers the change. |
| A stale run marker after a crash | It is shown as "may still be active" past its age limit. It never affects state. |
| Repo text in titles | Titles use only spec titles, as today, plus fixed glyphs. The header contains no repo free text. |

**Rollback**: revert the merge commit (`git revert -m 1 <merge>`). Everything is additive: the timeline is computed only on request, `Started:` trailers are inert metadata, and execute's agent calls are unchanged.

---

## Success Criteria

- [ ] During an execute run, `/speclane:status <item>` shows, per lane, which specs are committed (with times), which one is in progress, which are left, and how long the run has been going.
- [ ] `/speclane:status <item>` shows the pipeline timeline (text and HTML) with time spent on you, using `≈` where it is unknown.
- [ ] An execute run in `/workflows` shows, in order from its start:
  - the pipeline header;
  - for every lane it will run, an `implement` section and a `converge` section.
- [ ] `tests/run.sh` and `claude plugin validate .` pass, CI is green, and an independent check against the specs is done.
