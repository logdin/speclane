# Plan Review: .claude/work/plans/item-pipeline-view.md (revision 1)

**Date**: 2026-12-09 | **Agents**: architecture (general-purpose), code-quality (general-purpose)
Run `wf_4acfb983-ef0`. Reviewers were given the plan's path and read the file. They checked its claims against the worktree.

## Summary

| Reviewer (name / agent) | Verdict | Critical | Warnings |
|-------|---------|----------|----------|
| architecture / general-purpose | REQUEST_CHANGES | 3 | 9 |
| code-quality / general-purpose | REQUEST_CHANGES | 5 | 13 |

**Overall Verdict**: REQUEST_CHANGES. Every item below is taken in revision 2, which drops the per-type generator: spikes 2 and 3 showed that dynamic `phase()` sections render in creation order. The "Rev 2" note on each item says how it was taken.

## Consolidated Action Items

### 🔴 Critical (Must Address)
1. **Spike doesn't justify six generated per-type workflows**, about 5,100 lines of copies of the highRisk execute body. Simpler options are missing: log lines only, or one library-wide `meta.phases`. *(arch)*
   - Rev 2: no generator and no new workflows. The three existing workflows take an optional `args.pipeline`. They create one section per phase, in order, with status in the title, and run their agents in the live one. Spikes 2 and 3 confirmed creation order. Log lines aren't shown in the desktop panel (screenshot), so they're out.
2. **`/speclane:status <item>` reads through `scan()`/`pick()`, not the single-item `main()` path**, and the winning copy may be on another branch, read through a temporary worktree. *(both)*
   - Rev 2: `timeline(root, ref, item_rel, row)` is a function in item_state. It reads `git log <winning branch>` from the repo root. item_status calls it for the winning row.
3. **`status --workflow` breaks the read-only status skill and `test_status_skill_is_read_only`.** *(both)*
   - Rev 2: the status skill stays read-only. The explicit draw goes in `/speclane:next {item} --draw`.
4. **The execute boundary used `done or skipped`, but `all-done` is done-or-deferred with at least one done. The "first passing commit" rule also breaks on regressions** (undefer, re-approval, lead revocation, specs added later). *(code-quality)*
   - Rev 2: `derived_pass()` is re-run on spec frontmatter at each commit in the phase window. The boundary is the last fail→pass transition.
5. **Non-lead init never commits drafts**, so there is no skill-owned drafts commit for a trailer, and drafts and approvals sometimes land in one commit. *(code-quality)*
   - Rev 2: the spec end comes from file content (the first commit holding the spec files where spec-shape passes). A drafts-and-approvals-in-one-commit case gives approve a length of 0 and `estimate`. `handoff-record` gets `--agent-time`.
6. **The review step had no listed section for refactor.** *(code-quality)*
   - Rev 2: no listed sections any more. The pre-item `Plan` section is shown for every type that has no `review` phase.

### 🟡 Warnings (Should Address)
- **Rebase and amend reset committer time.** Rev 2 uses author time (`%at`) for boundaries, clamps non-monotonic ends and marks them `estimate`. Tests cover a rebased item and an item read on `main` after a `--no-ff` merge (walked with `--first-parent` off, then sorted by author time).
- **`Agent-Time` only on the closing commit undercounts multi-run phases.** Rev 2 sums every trailer in (start, end] and clamps to the span. For agent-actor phases the remainder is labelled "not measured", not "you".
- **The effective actor decides what counts as wait** (type `actors`, lead mode). Rev 2 uses reconcile's actor resolution and shows the current lead state only, as documented.
- **Uncommitted approvals or work.** Rev 2 takes state from reconcile's walk and only times from git. A phase that passed with no pass commit gets `end: now`, `estimate` and `uncommitted`.
- **The closing "Waiting on you" line can't be known inside a step run, and there were two renderers.** Rev 2: Python renders `pipeline` (sections and lines) once, and the workflow uses it verbatim. Step runs end without a gate line. Only the draw run made after recording shows it.
- **A snapshot id that excludes live fields contradicts ADR-0005.** Rev 2 leaves moving fields (the live phase's end and duration, totals that depend on now) out of snapshot `data`, so the id rule is unchanged.
- **Timeline cost and failure on `next`'s hot path.** Rev 2 computes it only on request (`--timeline`), inside try/except, as `timeline: {error}`. It never changes state or exit code. A test covers broken history.
- **Fallback must be static, never a retry.** With `pipelineView: false`, or when the timeline errored, the skill passes no `pipeline`, and the workflow behaves exactly as today. A failed run is reported, never re-run under another name.
- **Label changes break harness parity.** Rev 2 keeps every label and changes only `opts.phase` when `pipeline` is set.
- **Generated copies outside highRisk.** These are gone in rev 2.
- **Slash commands and unknown `step`.** Rev 2 adds no new workflows, so there are no new commands.
- **Missing timeline.** Rev 2 shows an explicit "timeline unavailable: reason" row in text and HTML. A run without `pipeline` looks as it does today.
- **SPEC-005 and SPEC-006 too big.** Rev 2 has a new breakdown of smaller specs, with acceptance per boundary type.
- **The handoff-check contract** (free-text JSON, observed model). Rev 2 takes it out of scope: handoff stays an `Agent()` call in init and appears in the timeline only.
- **Per-call `now` and `timeline` args break resume caches.** Rev 2 puts `pipeline` only in section titles (`opts.phase`), not in prompts. Resume keys depend on the prompt and opts, so a re-run after state changed may miss the cache. That is acceptable, because execute's skill reconciles from git on resume anyway.

### 🟢 Suggestions
- Runbook "Lanes" text and the execute.js header comment: updated in rev 2.
- `~` is both waived and estimate. Rev 2 uses `≈` for estimates and adds it to LEGEND.
- The HTML strip gets its own fixed `TIMELINE_CLASS` table and integer widths, with tests for zero, null and all-estimate.
- `converge_rounds` needs `rounds` in `out['specs']`. It is a lower bound (rounds reset on unblock) and is labelled as one.
- Lead mode shows `lead` as the actor.
- A golden check runs the timeline over this repo's own items, recorded in the PR.
- SPEC-007 (snapshot) is drafted `deferred` until the bridge merges, not held in a lane.

## Open Questions (answered)
- *Does the Workflow tool block?* No. It runs in the background and notifies on completion, so the skill measures `Agent-Time` from launch to notification (`date +%s` on both sides).
- *Does a run with no agents work?* Spike 2 created sections with no agents, and the run was accepted. A draw run with zero agents is checked by the parity tests and by a final demo.
- *Empty `phase()` vs never-touched meta section?* Both show "No agents ran in this phase" (screenshot). Status therefore has to go in the title.
- *Can scripts import modules?* No. They have no filesystem or Node API, which is why the shared pipeline prelude is a small block duplicated in three files, with a static test that the copies match.
- *Winning branch vs HEAD?* The winning branch, as the status view uses.

---

# Review of revision 2 → revision 3

**Date**: 2026-12-09 | **Agents**: architecture, code-quality (general-purpose) | Run `wf_edd3a71a-585` | **Verdict**: REQUEST_CHANGES (both)

### 🔴 Critical, all taken in revision 3
1. **The approve (and spec) end lands after the first execute run.** Hand approvals are committed only by execute's bookkeeping commit, so `you` time absorbs the whole run. Rev 3 caps spec and approve at the execute start: the first `Spec:` trailer commit, or the bookkeeping commit minus its Agent-Time. The capped phase gets `estimate` and a test.
2. **Titles are fixed at launch, so counts and ▶ go stale in multi-lane runs.** Rev 3 puts status only in the titles of sections the run doesn't touch. Lane sections are titled `Execute · Lane A · SPEC-001..003`, and their progress shows in the agent rows. Full status only appears in the zero-agent draw.
3. **Per-spec mode interleaved converge** and so lost `introducedBy` and lane-stop semantics. Rev 3 runs ordered per-spec workers, then converge unchanged. New scenarios include `introducedBy`.
4. **"Byte-identical" was false for review-plan and finalize, and the harness has no `phase`.** Rev 3 leaves review-plan untouched and adds a recorded `phase` global to the harness. Finalize's display change (meta detail and model text) is stated, and the model pin is asserted in the call opts.

### 🟡 Warnings, taken
- **`workerPerSpec` tied to the view.** It is now an independent key, default false and on in this repo, passed through the state script and listed in the schema and docs (SPEC-008).
- **`pipeline` contract undefined.** A JSON shape, routing, and a rule for malformed input are now in Decision 1.
- **Draw underspecified.** It is now a dedicated zero-agent `item-pipeline.js`. The prelude sits above the empty-lanes guard, `next` gets `Workflow`, and the gate section is rendered by `item_status --pipeline --step draw`.
- **review-plan has no Bash and no item link.** review-plan is out of scope, and plan time shows from git.
- **Replaying derived_pass needs README and lanes at each commit.** There is now a historical loader through `git show`, a 500-commit cap, and the lead-revocation claim is dropped.
- **Agent-Time is lost when the bookkeeping commit is skipped, and wave runs need summing.** A start/accumulator file under `${TMPDIR}` now carries the time to the next commit. It is named Workflow wall time, and a missing start means no trailer.
- **The snapshot still depends on `now` for uncommitted phases.** Those phases now carry `start` only.

### 🟢 Suggestions, taken
- Rendering moved to `item_status.py`, so `item_state` returns data only.
- Specs split: 10 specs, and SPEC-005's prelude test grows to three files in SPEC-006.
- The execute.js header and the runbook are updated for per-spec mode.
- `test_v5_invariants_kept` and `test_execute_wave_loop` are named in SPEC-008's acceptance.

---

# Final design review of revision 3 → revision 4

**Date**: 2026-12-09 | **Agents**: blind design (Plan agent, never saw the plan) and alternatives challenge (general-purpose) | **Verdict**: TRIM. The user chose the trimmed shape.

Both agents found the same three things:
- **"What's left" data already exists.** Every spec commits with a `Spec:` trailer, and execute's state script reports uncommitted `## Files` as `dirty`. The status view only needs to show it during a run.
- **Rebuilding phase times from history** was the main source of review churn. Recording `Started:` on the commits that skills already make is exact and small.
- **Per-phase status titles in `/workflows`** freeze at launch. A single header line plus every lane created up front, split into implement and converge, covers the awareness need.

Changes in revision 4:
- **Removed**:
  - the shared prelude and routing contract;
  - the `item-pipeline` draw workflow and `next --draw`;
  - `pipelineView`;
  - the finalize `meta.phases` change;
  - the `Agent-Time` trailer;
  - the historical spec-check replay with its approve cap and commit cap.
- **Moved to follow-ups**: per-spec workers (now its own item, judged on resume and isolation merits), a finalize header, and the spec-commit Monitor.
- **Added**: live lane progress and a run marker in `/speclane:status`, `Started:` trailers, and planned-order implement and converge lane sections.
