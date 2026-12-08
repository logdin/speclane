# Implementation Plan: Parallel Lanes (waves)

> **Goal**: Let `/speclane:execute` run independent lanes at the same time, each in its own local git worktree, in skill-driven waves, merging and checking every lane before anything builds on it, with today's serial behaviour unchanged unless a project opts in.
> **Status**: Approved 2026-12-07, revision 2 (after review: `.claude/work/reviews/parallel-lanes-review.md`); amended 2026-12-08 (see Amendments)
> **Created**: 2026-12-07

---

## Problem Statement

### Current State
- `workflows/execute.js` runs one lane at a time. Every worker, grader and fix worker edits the session's working tree directly (`workflows/execute.js:8-13`).
- The Workflow script has no shell or filesystem access. The skill's Python heredocs (state, results, single-spec, converge) do every state write and git read.
- Reconcile (`skills/execute/SKILL.md` §2) reads `Spec:` trailers from HEAD only. §8 marks a spec `done` on any converge `pass` (`SKILL.md:480-482`).
- The item folder and the reconciled frontmatter are usually uncommitted while a run is in progress (`SKILL.md:227`; the §7 bookkeeping commit comes last).

### Desired State
- The skill groups runnable lanes into **waves**: lanes with every dependency finished and no shared `## Files`. Each wave's lanes run in parallel, each in its own worktree.
- Between waves the skill, and only the skill, merges each lane, runs the project's checks, and records state. A lane is **finished** only when converge passed, its branch is merged, and the post-merge check passed.
- A killed run resumes through reconcile, including work on unmerged lane branches. Merges never rewrite commits.
- With `maxParallelLanes` unset or `1`, a run behaves exactly as today: one workflow call, serial lanes, main tree, same prompts, same dry-run output.

### Non-goals (v1)
- An in-workflow scheduler that starts a lane as soon as its dependencies merge (possible later step; see Decision 2).
- Remote execution (Cloudflare Sandbox, Artifacts forks, cloud sessions).
- Automatic merge-conflict resolution, or automatic fix rounds after a failed post-merge check.
- Agent-board integration (separate plan, separate repo).
- Lane events in the outbox (ADR-0005). v1 ships without them; SPEC-009 adds them once ADR-0005 is accepted and its outbox writer is merged.

---

## Design Decisions

### Decision 1: Opt-in, default serial
**Decision**: New config key `maxParallelLanes` (integer ≥ 1, default `1`). At `1`, the skill takes today's path unchanged: one `execute-lanes` call, no worktrees, no new keys in the dry-run output.
**Rationale**: This is the feature flag. Rollback is covered in Decision 11, because lane branches left by a parallel run need handling first.

### Decision 2: Skill-driven waves, not an in-workflow scheduler
**Options Considered**:
1. **Waves** — the skill computes a wave, prepares worktrees, calls the workflow once per wave, then merges, checks and records between waves. Costs one wait per wave on its slowest lane.
2. **In-workflow scheduler** — starts a lane as soon as its dependencies merge. Needs a git-ops agent inside the workflow (shape-only validation, permission prompts on the plugin-cache script, Bash timeouts on setup), shared-`.git` locking, and a harness rewrite.
**Decision**: Waves.
**Rationale**: Every git write stays in the skill's scripts, which already write all other state. That removes review items 5, 6, 8, 10 and 11 or makes them simpler, keeps the repo's heredoc-script convention, and turns a conflict into a question for the user between waves rather than a skipped lane at the end. Token cost is about the same either way (workers and graders dominate). **Switch to option 2** if real runs show waves idling on uneven chains: the run log already records each lane's start and finish, so the gap can be measured.

### Decision 3: Where worktrees live
**Context**: Under `.claude/`, every worker Write/Edit asks for approval and headless runs refuse it (`docs/config.md:28`). Outside the project folder, Claude Code's file tools also need permission for each directory (unverified, to be checked in SPEC-002).
**Decision**: Default `worktreeDir` = `.speclane/worktrees` at the repo root, as `<worktreeDir>/<item>/<lane>` on branch `speclane/<item>/<lane>`. The helper adds `/.speclane/` to `$(git rev-parse --git-common-dir)/info/exclude` so git never shows it. `docs/config.md` warns that test runners and linters which don't honour `.gitignore` must exclude it, and recursive greps need `--exclude-dir=.speclane`.
**Rationale**: Inside the project (no per-directory permission), outside `.claude/` (no per-edit approval). The duplicate-discovery risk is limited because worktrees are removed right after their merge, before the post-merge check runs (Decision 7).

### Decision 4: Workers read the item from the main tree, edit code in the worktree
**Context**: A new worktree holds committed files only; the item folder and reconciled frontmatter usually aren't committed.
**Decision**: In wave mode the workflow receives absolute main-tree paths for `specPath`, `contractFile` and `contextFiles`, plus the lane's absolute `workspace`. Prompts say: read specs and context from those paths; edit, run commands and commit only inside the workspace, with `cd <workspace> &&` on every Bash call and absolute paths in every file tool.
**Rationale**: No commit requirement before a run, and the single-writer rule for the item folder holds.

### Decision 5: Which lanes share a wave (lane rule 6)
**Decision**: A wave is built greedily in lane input order from lanes whose dependencies are all **finished**. A lane joins the wave unless its specs' `## Files` paths intersect a lane already in it, in which case it waits for the next wave. Paths are compared literally after normalising (`os.path.normpath`), the same strings the guard passes to git. The wave is capped at `maxParallelLanes`. `--dry-run` prints the planned waves.
**Changed from revision 1**: `sharedFiles` is dropped. Making lockfiles count as touched by every lane would make every pair exclusive and remove all parallelism. Collisions in derived files (lockfiles, snapshots, codegen output) surface as merge conflicts between waves instead, where the user decides.

### Decision 6: Commits, merges and the merge target
**Decision**:
- `lane create` resolves its base itself: HEAD of the branch checked out in the main tree, after the previous wave's merges. It records that branch as the run's merge target in `<common-dir>/speclane/<item>.json`, and `lane merge` refuses if the main tree has switched branch.
- Merge, never rebase: fast-forward when possible, otherwise a merge commit `speclane: merge lane <X> of <item>` with no `Spec:` trailer. Shas and trailers stay valid (verified on git 2.54).
- `lane merge` results: `ff`, `merge`, `conflict` (MERGE_HEAD exists; aborted with `git merge --abort`), `dirty-overlap` (dirty main-tree paths ∩ `git diff --name-only HEAD...<branch>`; no merge attempted), `wrong-branch`. Abort runs only when MERGE_HEAD exists (verified: a "would be overwritten" refusal leaves none, and `--abort` then fails with exit 128).
- Workers commit with `git -c gc.auto=0 -c maintenance.auto=false commit …` and retry once on an `index.lock` / `packed-refs.lock` error before reporting failure (§5).

### Decision 7: A lane is finished only when merged and checked
**Decision**: After a wave returns, the skill handles its lanes in input order:
1. Main-tree check against the baseline (Decision 8). An unattributable change stops before any merge.
2. For each lane whose converge results are all `pass`: `lane merge`. On `ff` or `merge`: `lane remove`. Then, for a real merge commit only (a fast-forward equals the tree converge already graded), run the project's `test` and `analyze` once in the main tree.
3. On `conflict`, `dirty-overlap`, `wrong-branch` or a failed check: stop before the next wave. Keep the lane's worktree and branch. The specs stay `committed` with `blocked_reason` set to the result. On a failed check the merge stays on the branch; the summary offers `git revert -m 1 <merge sha>` (non-rewriting) and the user decides.
- §8 sets `done` only for lanes whose merge succeeded and whose check passed or wasn't needed. `done_lane` and wave planning use the same definition.
- A wave that stops (`conflict`, `dirty-overlap`, `wrong-branch`, failed post-merge check) also appends an entry to the item's `questions.md` in the format of logdin/speclane#5 (`- [ ] Qn: …`), naming the lane, the result and the recovery commands. The stop then shows in the inbox as waiting on the user.
- When `/speclane:next` runs execute through the Skill tool, a wave stop surfaces as that question, not as a failure.

### Decision 8: Main-tree baseline
**Decision**: Right after `--write`, the helper snapshots the main tree (`git status --porcelain -z` plus blob hashes of dirty files, excluding `{workDir}/items/<item>/`). After each wave, before any merge, it compares again. New changes are attributed to a lane whose `## Files` include them; anything unattributed blocks every lane of the wave from merging, with the reason "edited outside its worktree (ambiguous)". Paths are reported, never discarded.
**Note**: The Workflow runs in the background, so the main session isn't blocked. The runbook says not to edit the main tree during a parallel run; the baseline check catches it if you do.

### Decision 9: Per-worktree setup
**Decision**: Optional `commands.setup` (string or `{ run, when }`), run by `lane create` in each new worktree, through the skill's own Bash call with an explicit long timeout. A marker in the worktree's git dir records completion; a reused worktree without it re-runs setup. A failed setup blocks the lane before its agents start.

### Decision 10: Resume and guard
**Decision**:
- Reconcile reads trailers from HEAD and from `speclane/<item>/*` (`git log --branches=…`; verified). A spec whose commits are not ancestors of HEAD is **unmerged**, whatever its frontmatter status, and its lane is reported as such.
- At the start of a run, unmerged lanes whose converge results are all pass go straight to step 2 of Decision 7 (merge, remove, check) before the first wave.
- The state script refuses to run while a merge, rebase or cherry-pick is in progress in the main tree.
- The §3 guard also checks each existing lane worktree for uncommitted changes in its specs' `## Files`.
- `lane create` on a branch already merged into HEAD returns `merged: true`, so the skill just removes it.
- Each wave is a fresh Workflow run; the skill never passes `resumeFromRunId`. The workflow still rejects a result whose `lane` or `specId` doesn't match the call (cheap insurance against a positional cache).

### Decision 11: Rollback and cleanup
**Decision**:
- With `maxParallelLanes: 1`, pre-flight fails while any `speclane/<item>/*` branch holds trailer commits not in HEAD, and says to merge (re-run with parallel on) or run `lane prune <item> --force`.
- `lane remove` / `lane prune` refuse a branch with commits not in HEAD unless given `--force`, and then print which specs' recorded shas will be cleared.
- Reconcile reports recorded shas unreachable from any ref; `--write` clears them and moves the spec back to `approved` with a note in `changes`. This is the only backward move reconcile makes, and only for commits that no longer exist.

### Decision 12: Single-spec mode stays serial
**Decision**: `/speclane:execute {item} SPEC-NNN` always runs in the main tree. It refuses a spec whose lane is unmerged, pointing to a full run.

### Decision 13: Where the helper lives
**Decision**: A fifth heredoc in `skills/execute/SKILL.md` (`lane create | merge | status | remove | prune | baseline | compare`, JSON out), run by the skill through Bash like the other four. `tests/scripts/test_scripts.py` loads heredocs by name instead of by position, so adding one doesn't break the loader.
**Rationale**: The helper is run only by the execute skill, like the other four heredocs, so it ships inside that skill. Main now also has a standalone `scripts/item_state.py` (work-item flows, phase 2), but that is a separate reader run by other skills; nothing outside execute needs the lane helper.

### Decision 14: Stay compatible with work-item flows
**Context** (origin/main, `8a1e242`..`d4ce8cb`): `scripts/item_state.py` extracts execute's state script at runtime and reads its `specs` and `laneTable` output to derive each item's `execute` phase. Flows phases 2–3 ship together as 0.2.0.
**Decision**:
- New state-script output (`waves`, `unmerged`) is added alongside existing keys; `specs` and `laneTable` keep their shape. A spec that is `committed` on an unmerged lane branch reports `committed`, so `item_state.py` keeps the item in `execute` until the merge, which matches Decision 7.
- `scripts/item_state.py`'s inbox ignores `speclane/<item>/*` lane branches and the lane worktrees that hold them. An item never appears once per lane, and `/speclane:next` never refuses in favour of a lane branch.
- logdin/speclane#5 (head `16114da`) changes `item_state.py`'s `rank`, `scan`, `scan_tree_safe` and `elsewhere`. SPEC-003 must be written against main after #5 merges.
- This plan does not claim a version. It ships under `## Unreleased` in the first minor release after flows' 0.2.0.
- Build from origin/main, not from the branch this plan was written on.

---

## Architecture

```
/speclane:execute (skill)
  state script: pre-flight (+ rule 6 waves), reconcile (+ lane branches, unmerged), guard (+ worktrees)
  --write → lane baseline
  pending unmerged lanes → merge / remove / check                        (Decision 10)
  loop per wave:
    lane create ×N (worktree + setup)  ── skill Bash
    Workflow execute-lanes { mode: 'wave', lanes[] with workspace }   ── lanes in parallel()
    lane compare (baseline) → lane merge → lane remove → check (test, analyze)
    §6 / §8 results for this wave (done only if merged + checked)
    stop and ask on conflict / dirty-overlap / failed check
  §7 bookkeeping commit + summary (kept workspaces and recovery commands)
```

### File Structure
```
skills/execute/SKILL.md        # lane heredoc; state script (settings, rule 6, waves, reconcile, guard);
                               # §4 wave loop; §5 worktree rules; §6/§8 merge gating; §7 summary
workflows/execute.js           # wave mode: workspace-aware prompts, parallel() over a wave, identity checks
agents/converge.md             # grade at the workspace's HEAD when one is given; allow `git -C <workspace>`
schema/speclane.schema.json    # maxParallelLanes, worktreeDir, commands.setup
skills/init/SKILL.md           # rule 6 guidance when forming lanes
docs/config.md, docs/runbook.md, README.md, .claude-plugin/plugin.json (description)
tests/scripts/test_scripts.py  # load heredocs by name; reconcile/rule-6 cases
tests/scripts/test_lanes.py    # NEW: temp-repo tests for the lane helper
scripts/item_state.py          # inbox ignores lane branches and worktrees (after logdin/speclane#5)
tests/scripts/test_item_state.py  # lane-branch inbox case
tests/workflow/harness.mjs     # record call order; per-label delays
tests/workflow/execute.test.mjs
tests/static_test.py           # text checks for the new keys and wording
CHANGELOG.md                   # ## Unreleased entry (release is a separate commit, as in 8ccbf40)
```

### Key Interfaces
```js
// execute.js args in wave mode (serial mode args unchanged)
{
  workItem, mode: 'wave', settings,          // settings adds maxParallelLanes only when set
  lanes: [{ lane, worker, dependsOn: [],     // a wave's lanes never depend on each other
            workspace: '/abs/.speclane/worktrees/<item>/<lane>',
            specs: [{ specId, specPath: '/abs/main/tree/...', files, status, commits, rounds }] }],
}
// return: unchanged shape; the workflow does no merging. finished = every spec converge pass.
```
```
# lane helper (skills/execute/SKILL.md heredoc), JSON on stdout
lane create  <item> <lane>          -> { ok, path, branch, base, target, reused, merged, setup: { ran, ok, tail } }
lane merge   <item> <lane>          -> { ok, result: ff|merge|conflict|dirty-overlap|wrong-branch, head, paths }
lane remove  <item> <lane> [--force]-> { ok, removed, cleared: [specId] }
lane prune   <item> [--force]       -> { ok, removed: [lane], cleared: [specId] }
lane baseline <item>                -> { ok, entries }
lane compare  <item>                -> { ok, changed: [{ path, lane | null }] }
```

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | Config keys `maxParallelLanes`, `worktreeDir`, `commands.setup`: schema, docs, both settings builders; emitted only when set | P0 | — |
| SPEC-002 | Lane helper heredoc (create, merge, remove, prune, baseline, compare) + name-based heredoc loader + `test_lanes.py` | P0 | SPEC-001 |
| SPEC-003 | Reconcile across lane branches (unmerged, unreachable shas), in-progress-operation refusal, worktree guard, serial and single-spec refusals; `item_state.py` inbox ignores lane branches and worktrees; `item_state.py` tests still pass (written against main after logdin/speclane#5) | P0 | SPEC-002 |
| SPEC-004 | Rule 6 and wave planning in the state script; dry-run prints waves; init guidance | P0 | SPEC-003 |
| SPEC-005 | Workspace-aware prompts in `execute.js` and `agents/converge.md`; §5 worktree rules (cd/absolute paths, gc flags, lock retry) | P0 | — |
| SPEC-006 | `execute.js` wave mode: `parallel()` over a wave up to the cap, `lane`/`specId` identity checks; harness call-order recording | P0 | SPEC-005 |
| SPEC-007 | Skill §4 wave loop, Decision 7 merge/check/stop, §6/§8 merge gating, §7 summary with kept workspaces and recovery commands | P0 | SPEC-004, SPEC-006 |
| SPEC-008 | Docs: runbook, README, `plugin.json` description, config page warnings, CHANGELOG `## Unreleased` | P1 | SPEC-007 |
| SPEC-009 | Emit lane events to the outbox (ADR-0005): `lane.started`, `lane.merged`, `lane.conflict`. **Blocked on: ADR-0005 accepted and its outbox writer merged** | P2 | SPEC-007 |

Line references in this plan were taken from the branch at `ed64974`. origin/main adds `specs`/`laneTable` output to the state script (`skills/execute/SKILL.md` around §2) and `flows` to the schema; `/speclane:init` should re-read those files from main.

Acceptance highlights (detailed per spec at `/speclane:init`):
- SPEC-001: `maxParallelLanes: 0` or `1.5` fails schema validation; with none of the new keys set, `--dry-run` output is byte-identical to today's (new keys are omitted, not defaulted).
- SPEC-002: `create` twice → `reused: true`; a killed setup (no marker) re-runs; a conflicting branch → `conflict` and `git status` shows no merge in progress; a dirty overlapping main-tree file → `dirty-overlap` with no merge attempted; `remove` without `--force` refuses a branch with commits not in HEAD; `compare` attributes a changed path to the lane whose `## Files` lists it and returns `lane: null` otherwise.
- SPEC-003: a spec whose only trailer commit is on `speclane/<item>/B` reports lane B unmerged; with `maxParallelLanes` 1 that fails pre-flight with the merge-or-prune message; with MERGE_HEAD present the state script exits non-zero; a recorded sha unreachable from any ref is reported and, with `--write`, cleared with the spec back to `approved`; with a lane branch present, the inbox lists the item once, on the session branch, and `/speclane:next <item>` does not refuse.
- SPEC-004: two independent lanes sharing a `## Files` path land in different waves; a lane is never in a wave with a lane it depends on; cap 2 with three independent lanes gives waves of 2 and 1.
- SPEC-005: with no `workspace`, every existing `tests/workflow/execute.test.mjs` case passes unchanged; with one, the worker, converge and fix prompts contain the absolute workspace and main-tree spec paths.
- SPEC-006: harness records two lanes active at once under cap 2 and never more than the cap; a WORKER result with the wrong `lane` is treated as a failed worker, not accepted.
- SPEC-007: a lane whose merge returns `conflict` keeps its specs `committed` with `blocked_reason: conflict`, keeps its worktree, and no later wave starts; a failed post-merge check leaves the merge on the branch and prints the `git revert -m 1` command; a fast-forward skips the check; every wave stop appends one `- [ ] Qn: …` entry to the item's `questions.md`, the inbox shows the item as waiting on the user, and under `/speclane:next` the stop surfaces as that question, not as a failure.
- SPEC-008: `tests/run.sh` passes; README and `plugin.json` no longer say lanes are always serial.
- SPEC-009: each event type in ADR-0005 decision 3 (`lane.started`, `lane.merged`, `lane.conflict`) is written once per occurrence through the ADR-0005 outbox writer; with `maxParallelLanes` 1, no lane events are written. Detailed acceptance waits on ADR-0005.

### Lanes (advisory)

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004 | default | — |
| B | SPEC-005, SPEC-006 | default | — |
| C | SPEC-007 | default | A, B |
| D | SPEC-008 | default | C |
| E | SPEC-009 | default | C |

Lane E depends only on lane C, whose last spec is SPEC-007, so rule 3 holds. Lanes D and E are independent of each other. Until ADR-0005 is accepted, `/speclane:init` writes SPEC-009 as `draft` and nobody approves it, so execute skips it.

Lane A keeps every state-script and helper change in one worker (they all edit `skills/execute/SKILL.md`). Lane B touches `workflows/execute.js`, `agents/converge.md` and the workflow tests, and doesn't depend on A. SPEC-005's §5 text is the one shared file with lane A, so under rule 6 lanes A and B would run in different waves.

---

## Execution Order

```
Lane A: 001 → 002 → 003 → 004 ─┐
Lane B: 005 → 006 ─────────────┼─▶ Lane C: 007 ─┬─▶ Lane D: 008
                                                 └─▶ Lane E: 009 (blocked on ADR-0005)
```

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| An agent edits the main tree instead of its worktree | Prompts require `cd <workspace> &&` and absolute paths; the baseline compare after each wave blocks merges and reports paths, never discards |
| Merge conflicts in derived files rule 6 can't see (lockfiles, snapshots) | Abort, keep the workspace, stop before the next wave, ask the user |
| Two lanes each pass converge but break each other | Post-merge `test` + `analyze` after every real merge; stop and ask; `git revert -m 1` offered, never run automatically |
| Parallel tests collide on ports, databases or caches | Opt-in only; documented next to `maxParallelLanes`; lower the cap |
| Test runners or greps discover worktree copies | Worktrees removed right after merge, before the check; config docs tell projects to exclude `.speclane/` |
| Shared `.git` lock contention between worktrees | `gc.auto=0` / `maintenance.auto=false` on worker commits; one retry on lock errors |
| Setup (`pnpm install`) is slow per worktree | Only lanes in the current wave get one; removed after merge; marker avoids re-running |
| Waves idle on uneven chains | Measure from run-log timestamps; build the in-workflow scheduler only if the gap is real |

**Rollback**: set `maxParallelLanes` to `1` once no lane branch holds unmerged work. If one does, pre-flight says so and names the merge-or-prune commands (Decision 11). For a bad release, revert the PR: no commit was ever rewritten, so recorded shas and trailers stay valid.

---

## Success Criteria

- [ ] SPEC-001 to SPEC-008 complete (SPEC-009 waits on ADR-0005)
- [ ] `tests/run.sh` passes (scripts, workflow harness, static checks)
- [ ] With no new config, a dry run and a real run on an example item match today's output
- [ ] A real run with `maxParallelLanes: 2` on an item with two independent lanes and one dependent lane: two waves, every recorded sha kept, no worktree left behind, all specs `done`
- [ ] A forced conflict stops before the next wave with the workspace kept and the specs `committed`
- [ ] Code review passed; CHANGELOG `## Unreleased` entry (released as its own commit, in the first minor after flows' 0.2.0)
- [ ] `tests/scripts/test_item_state.py` existing cases pass unchanged, plus the new lane-branch inbox case (Decision 14)

---

## Review resolution (revision 1 → 2)

| Review item | Resolution |
|---|---|
| 1 done before merged | Decision 7: finished = converge pass + merged + check; §8 gated |
| 2 rollback with lane branches | Decision 11 |
| 3 worktrees lack the item | Decision 4: absolute main-tree paths |
| 4 worktrees under `.claude/` | Decision 3: `.speclane/worktrees` |
| 5 dirty-overlap vs conflict | Decision 6 result types |
| 6 main-tree baseline | Decision 8 (checked only between waves, so no concurrency) |
| 7 converge.md / §5 / cwd | SPEC-005 |
| 8 git-ops shim | Removed by waves (Decision 2) |
| 9 shared `.git` locks | Decision 6 commit flags and retry; merges run only between waves |
| 10 killed mid-merge or setup | Decisions 9 and 10 |
| 11 base and merge target | Decision 6 |
| 12 resume cache | Decision 10: fresh run per wave + identity checks |
| 13 harness | SPEC-006 (call-order recording; waves use `parallel()`, so no completion-order control needed) |
| 14 dry-run and loader | SPEC-001 (omit unset keys), Decision 13 (name-based loader), Decision 12 (single-spec) |
| 15 spec breakdown | Split execute.js work into 005/006; Worker column added; release separate; missing files added |
| 16 scripts/ convention | Decision 13: heredoc, no `scripts/` |
| 17 skip check on fast-forward | Decision 7 |

## Amendments (2026-12-08)

Not review items. Added after logdin/speclane#5 (flows inbox) and ADR-0005 (outbox).

| Change | Where |
|---|---|
| Inbox ignores lane branches and worktrees; SPEC-003 written against main after #5 | Decision 14; SPEC-003 title and acceptance |
| Wave stops append a `questions.md` entry and surface as a question under `/speclane:next` | Decision 7; SPEC-007 acceptance |
| SPEC-009 lane events to the outbox, lane E, blocked on ADR-0005 | Non-goals; spec breakdown; lanes; execution order |

## Open questions

1. Do Claude Code's file tools ask for permission when a worker edits a sibling folder outside the project? (Decides whether a later `worktreeDir` outside the repo is viable; SPEC-002 checks it.)
2. Should a failed post-merge check later trigger the existing fix rounds automatically, once v1 has run on real items?
