# Implementation Plan: Parallel Lanes (waves)

> **Goal**: Let `/speclane:execute` run independent lanes at the same time, each in its own local git worktree, in skill-driven waves, merging and checking every lane before anything builds on it, with today's serial behaviour unchanged unless a project opts in.
> **Status**: Approved 2026-12-07, revision 2 (after review: `.claude/work/reviews/parallel-lanes-review.md`); amended twice on 2026-12-08 (see Amendments); re-checked against origin/main `6f03f1a`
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
- Lane events in the outbox (ADR-0005). v1 ships without them. ADR-0005 was accepted on 2026-12-08, but its outbox writer isn't on main yet; SPEC-009 adds the events once it is.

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
- **A wave stop asks a question.** A stop (`conflict`, `dirty-overlap`, `wrong-branch`, failed post-merge check) also appends an entry to the item's `questions.md`, in design §4.4's format:
  - **Line:** `- [ ] Q<n>: Lane <X> stopped: <result>. Resolve it (see the run summary), tick this entry, then run /speclane:next <item>. (execute, <YYYY-MM-DD>)`. `<n>` is the highest existing `Q` number plus one, the rule `item_records.py finalize` uses.
  - **One line only.** The open-entry reader matches `^\s*- \[ \] (Q\d+)\b` (`scripts/item_state.py:227`), indented lines included. Every line terminator in the text (whatever `str.splitlines()` splits on) becomes a space, and the entry has no continuation lines. The recovery commands go in the run summary and the specs' `blocked_reason`, not in `questions.md`.
  - **One open entry per lane.** If an open line already contains both `Lane X stopped:` and `(execute,`, no second entry is appended.
  - **Writer:** the execute skill, in the §7 bookkeeping commit. It stays the only writer of the item folder during the run. `item_records.py` writes the finalize question at other times. When ADR-0005's question-append script ships (flows plan phase 4), the skill uses that script instead.
  - **Closing:** you act on the stop, then tick the entry (`- [x]`, any answer). v1 doesn't parse the answer. The next run retries the merge through Decision 10. If the stop recurs, a new entry is appended.
- **Resulting state:** the specs stay `committed`, not `blocked`, so `item_state.py`'s `finish()` reports `waiting-on-human`, with "answer Q<n> in questions.md" as `why`. `why` lists every open id, so it can name several. One exception: if another spec is `blocked`, for example after a converge failure in the same wave, `finish()` reports `blocked` first (`:328-332`). This matches the open-question ids an ADR-0005 `item.state` snapshot carries.
- **Under `/speclane:next`:** a wave stop isn't a failure. `/speclane:next` invokes execute through the Skill tool (§3c), and execute ends with its normal summary. Step d re-reads the state, gets `waiting-on-human`, and stops. The §4 report shows `why` as the next action. ADR-0006's proposed `--until finalize` stops there too, because the gate is yours.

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
- **Refusal exit code.** The merge-in-progress refusal and the serial pre-flight error (Decision 11) print JSON with `errors[]` and exit 1, like the existing pre-flight exits. Not exit 2: that is the normal "dirty" exit (`skills/execute/SKILL.md:206`).
- **Read-only callers see refusals as errors.** `item_state.py` runs the state script without `--write`, and turns exit 1 into `state: error`, "spec pre-flight failed" (`scripts/item_state.py:282-283`). So the merge-in-progress refusal and the serial pre-flight error (Decision 11) show in the inbox and `/speclane:status` as errors. Each carries the state script's message, which names the fix. This is accepted for v1.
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
**Constraint from main:** `item_state.py`'s `state_script()` (`scripts/item_state.py:191-196`) runs the first `<<'PYEOF'` heredoc in the skill. Either the lane helper comes after the state script, or it uses another delimiter (for example `LANEEOF`). SPEC-002 adds a test that `state_script()` still returns the state script.
**Rationale**: The helper is run only by the execute skill, like the other four heredocs, so it ships inside that skill. Main now also has a standalone `scripts/item_state.py` (work-item flows, phase 2), but that is a separate reader run by other skills; nothing outside execute needs the lane helper.

### Decision 14: Stay compatible with work-item flows
**Context** (origin/main `6f03f1a`, after logdin/speclane#5, #7 and #9, and ADR-0005 and ADR-0006 accepted):
- `scripts/item_state.py` runs execute's state script read-only (`spec_state`, `:199-206`) and reads its `specs` and `laneTable` output (`:285-286`) to derive the `execute` phase.
- Its inbox scan (`scan`, `:398-428`) lists branches by full ref name (`for-each-ref --format=%(refname) refs/heads`). It reads each branch in one of two ways:
  - **A branch checked out in a worktree** (`git worktree list --porcelain`) is read in that worktree, so uncommitted approvals count.
  - **Any other branch that holds items** is read through a temporary detached `--no-checkout` worktree. Only `.claude/` and `{workDir}/` are written (`checkout_for_reading`). The copy is tagged `worktree=None`, and the worktree is removed afterwards.
- `pick` keeps the furthest copy of each item by `rank`, preferring the current branch on a tie, and lists every copy.
- `elsewhere` makes `/speclane:next` stop when a copy on another branch has got further.
- `scripts/item_status.py` (`/speclane:status`) reads the same `scan` and `pick`.

**Decision**:
- New state-script output (`waves`, `unmerged`) is added alongside existing keys; `specs` and `laneTable` keep their shape. A spec that is `committed` on an unmerged lane branch reports `committed`, so `item_state.py` keeps the item in `execute` until the merge, which matches Decision 7.
- **The inbox ignores lane branches.** At the top of `scan()`'s ref loop, before the worktree lookup, skip every ref under `refs/heads/speclane/`.
  - One check covers both read paths: lane worktrees under `.speclane/worktrees` (which `git worktree list` reports), and lane branches with no worktree (which would otherwise get a temporary checkout).
  - `pick`, `elsewhere` and `item_status.py` all read through `scan`, so none of them sees a lane copy. The item appears once, on the session branch, with no lane branch in `copies`, and `/speclane:next` never stops in favour of a lane branch.
  - **Why it matters:** a lane branch holds the item folder as committed at `lane create`, plus the lane's `Spec:` commits. Its copy would show in `copies` and could outrank or tie the session branch's copy.
- **`speclane/` is a reserved branch namespace.** `lane create` refuses when the main tree's branch is itself under `speclane/`.
- **Scanning from inside a lane worktree.** The ref-loop skip leaves `seen_root` false there (`scripts/item_state.py:413`). The fallback at `:426-427` then scans the root as the current branch, which is the lane branch. `pick` prefers the current branch on a tie (`:468`), and `elsewhere` would treat the lane branch as current. So `item_state.py` (inbox, single item and `elsewhere` paths) refuses when `current_branch(root)` starts with `speclane/`, with "run this from the session worktree, not a lane worktree". `item_status.py` gets the same refusal through `scan`.
- **Frontmatter edits keep foreign keys.** Execute edits spec frontmatter line by line (`skills/execute/SKILL.md:201`, `:334-336`), so ADR-0006's `approved_by` survives reconcile and the results step. SPEC-003 keeps it that way.
- **ADR-0006 doesn't change this plan's flow.** Lead ownership of `spec` and `approve` is opt-in per type (`flows.<type>.lead`) and needs a typed item with a human `decide` record. This plan becomes an item through `/speclane:init <plan file>`, which writes no `type`, so it follows the `legacy` flow: you run `/speclane:init`, which stays user-invocable, and you approve the specs.
- This plan does not claim a version. It ships under `## Unreleased` in the first minor release after flows' 0.2.0. 0.2.0 isn't cut yet: `## Unreleased` on main holds the flows entries.
- The plan branch merged origin/main `6f03f1a` with a merge commit (`e462fde`), not a rebase.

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
| SPEC-003 | Reconcile across lane branches (unmerged, unreachable shas), in-progress-operation refusal, worktree guard, serial and single-spec refusals; `item_state.py` `scan()` skips `refs/heads/speclane/`; `item_state.py` tests still pass | P0 | SPEC-002 |
| SPEC-004 | Rule 6 and wave planning in the state script; dry-run prints waves; init guidance | P0 | SPEC-003 |
| SPEC-005 | Workspace-aware prompts in `execute.js` and `agents/converge.md`; §5 worktree rules (cd/absolute paths, gc flags, lock retry) | P0 | — |
| SPEC-006 | `execute.js` wave mode: `parallel()` over a wave up to the cap, `lane`/`specId` identity checks; harness call-order recording | P0 | SPEC-005 |
| SPEC-007 | Skill §4 wave loop, Decision 7 merge/check/stop, §6/§8 merge gating, §7 summary with kept workspaces and recovery commands | P0 | SPEC-004, SPEC-006 |
| SPEC-008 | Docs: runbook, README, `plugin.json` description, config page warnings, CHANGELOG `## Unreleased` | P1 | SPEC-007 |
| SPEC-009 | Emit lane events to the outbox (ADR-0005): `lane.started`, `lane.merged`, `lane.conflict`. **Blocked on: ADR-0005's outbox writer merged** (the ADR was accepted 2026-12-08) | P2 | SPEC-007 |

Line references in Decisions 7, 10, 13 and 14 and in SPEC-009 were checked against origin/main `6f03f1a`. Those in Decisions 1–6, 8, 9, 11 and 12 were taken at `ed64974` and may have shifted. `/speclane:init` should re-read the files from main.

Acceptance highlights (detailed per spec at `/speclane:init`):
- SPEC-001: `maxParallelLanes: 0` or `1.5` fails schema validation; with none of the new keys set, `--dry-run` output is byte-identical to today's (new keys are omitted, not defaulted).
- SPEC-002: `create` twice → `reused: true`; a killed setup (no marker) re-runs; a conflicting branch → `conflict` and `git status` shows no merge in progress; a dirty overlapping main-tree file → `dirty-overlap` with no merge attempted; `remove` without `--force` refuses a branch with commits not in HEAD; `compare` attributes a changed path to the lane whose `## Files` lists it and returns `lane: null` otherwise; `item_state.state_script()` still returns the state script.
- SPEC-003: a spec whose only trailer commit is on `speclane/<item>/B` reports lane B unmerged; with `maxParallelLanes` 1 that fails pre-flight with the merge-or-prune message; with MERGE_HEAD present the state script prints `errors[]` and exits 1; a recorded sha unreachable from any ref is reported and, with `--write`, cleared with the spec back to `approved`; with a lane branch `speclane/<item>/B` present (both with a lane worktree and without one), `item_state.py --inbox` lists the item once, on the session branch, with no lane branch in `copies`; `elsewhere` is null, so `/speclane:next <item>` does not refuse; `item_status.py` shows no lane copy; run from inside a lane worktree, `item_state.py --inbox` refuses with the "run this from the session worktree" message; a spec carrying `approved_by: lead` keeps the key through `--write`.
- SPEC-004: two independent lanes sharing a `## Files` path land in different waves; a lane is never in a wave with a lane it depends on; cap 2 with three independent lanes gives waves of 2 and 1.
- SPEC-005: with no `workspace`, every existing `tests/workflow/execute.test.mjs` case passes unchanged; with one, the worker, converge and fix prompts contain the absolute workspace and main-tree spec paths.
- SPEC-006: harness records two lanes active at once under cap 2 and never more than the cap; a WORKER result with the wrong `lane` is treated as a failed worker, not accepted.
- SPEC-007: a lane whose merge returns `conflict` keeps its specs `committed` with `blocked_reason: conflict`, keeps its worktree, and no later wave starts; a failed post-merge check leaves the merge on the branch and prints the `git revert -m 1` command; a fast-forward skips the check; every wave stop appends exactly one single-line `- [ ] Q<n>: … (execute, <date>)` entry to `questions.md`, in the bookkeeping commit; a second stop of the same lane while its entry is open appends nothing; a lane name or result containing a line terminator still yields one line; `item_state.py` then reports `waiting-on-human` with "answer Q<n> in questions.md"; under `/speclane:next` the stop surfaces as that question, not as a failure.
- SPEC-008: `tests/run.sh` passes; README and `plugin.json` no longer say lanes are always serial.
- SPEC-009, per ADR-0005 decisions 2–3:
  - **Writer and transport:** the lane helper appends events, because it does the create and merge. It goes through the ADR-0005 outbox writer: `$(git rev-parse --git-common-dir)/speclane/outbox.jsonl`, an exclusive `flock` per append, and best effort (one warning, never a failed run). It writes only when `board` is set in `.claude/speclane.json`.
  - **Events:**
    - `lane.started` at `lane create`, before the wave's workflow call;
    - `lane.merged` on `ff` or `merge`, with `data.result`;
    - `lane.conflict` on `conflict` only. `dirty-overlap`, `wrong-branch` and failed checks get no lane event in v1. They reach the board through the `item.state` snapshot's open questions (Decision 7).
  - **Envelope:** `branch` is the run's merge target, never the lane branch, consistent with the inbox (Decision 14). `data` carries `lane`, `lane_branch` and the sha.
  - **`id`:** SHA-256 of `repo`, `branch`, `item`, `type` and `lane`, plus the lane branch's tip sha (`lane.started`, `lane.conflict`) or the merge sha (`lane.merged`; on a fast-forward, the new HEAD). A reused lane at the same tip re-emits the same id, so consumers deduplicate it.
  - **Out of scope:**
    - Execute writes no `item.state` snapshots: ADR-0005 gives those to `/speclane:next` and `/speclane:status`.
    - Running `board_ship.py` at the end of execute belongs to the outbox work.
    - The wave-stop question emits `question.asked` only once the question-append script exists.
    - Backfill can't rebuild `lane.*`, and ADR-0005 accepts that.
  - **Acceptance:** with `board` unset, no outbox file is created. With `board` set, a two-lane wave where one lane conflicts writes two `lane.started`, one `lane.merged` and one `lane.conflict`, A re-run at the same lane tip re-emits `lane.started` and `lane.conflict` with the same ids. A lane that already merged returns `merged: true` (Decision 10) and emits no second `lane.merged`. An unwritable outbox warns once and the run continues. With `maxParallelLanes` 1, no lane events are written.

### Lanes (advisory)

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004 | default | — |
| B | SPEC-005, SPEC-006 | default | — |
| C | SPEC-007 | default | A, B |
| D | SPEC-008 | default | C |
| E | SPEC-009 | default | C |

Lane E depends only on lane C, whose last spec is SPEC-007, so rule 3 holds. Lanes D and E are independent of each other. Until ADR-0005's outbox writer is on main, SPEC-009 stays `draft` (init writes every spec as a draft) and nobody approves it, so execute skips it.

Lane A keeps every state-script and helper change in one worker (they all edit `skills/execute/SKILL.md`). Lane B touches `workflows/execute.js`, `agents/converge.md` and the workflow tests, and doesn't depend on A. SPEC-005's §5 text is the one shared file with lane A, so under rule 6 lanes A and B would run in different waves.

---

## Execution Order

```
Lane A: 001 → 002 → 003 → 004 ─┐
Lane B: 005 → 006 ─────────────┼─▶ Lane C: 007 ─┬─▶ Lane D: 008
                                                 └─▶ Lane E: 009 (blocked on the outbox writer)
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

- [ ] SPEC-001 to SPEC-008 complete (SPEC-009 waits on ADR-0005's outbox writer)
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

Second pass, after #5, #7, #9 and ADR-0005/0006 merged (origin/main `6f03f1a`, merged into this branch as `e462fde`):

| Change | Where |
|---|---|
| Context rewritten for main's scan: full-ref branch listing, `--no-checkout` temporary worktrees with `worktree=None`, `pick`, `elsewhere`, `item_status.py` | Decision 14 |
| Lane exclusion placed at the top of `scan()`'s ref loop, which covers worktree and temporary reads; `speclane/` reserved; acceptance covers `elsewhere` and `/speclane:status` | Decision 14; SPEC-003 |
| Wave-stop question: exact line, one line only (the open-entry regex counts indented lines), one open entry per lane, single writer, how it closes, resulting `waiting-on-human` state | Decision 7; SPEC-007 |
| New refusals exit 1 with `errors[]`; read-only callers show them as `state: error` | Decision 10; SPEC-003 |
| `item_state.py` refuses to scan from inside a lane worktree | Decision 14; SPEC-003 |
| `item_state.py` runs the first `PYEOF` heredoc, so the lane helper must come after it or use another delimiter | Decision 13; SPEC-002 |
| SPEC-009 checked against the accepted ADR-0005 (writer, `flock`, best effort, `board` gate, `id` rules, envelope `branch`, no snapshots from execute); blocker narrowed to the outbox writer | SPEC-009; Non-goals; lanes |
| ADR-0006 doesn't apply (legacy item: you run init and approve); `approved_by` must survive `--write` | Decision 14; SPEC-003 |

## Open questions

1. Do Claude Code's file tools ask for permission when a worker edits a sibling folder outside the project? (Decides whether a later `worktreeDir` outside the repo is viable; SPEC-002 checks it.)
2. Should a failed post-merge check later trigger the existing fix rounds automatically, once v1 has run on real items?
