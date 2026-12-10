# Implementation Plan: Rewritten spec SHAs and main-tree commits during a wave (bug)

> **Goal**: A done spec stays done when its recorded commits are rewritten (a rebase of the lane branch or of the item branch). A commit on the main tree's branch that touches a path a lane of the running wave owns stops the wave, naming the path and the lane.
> **Status**: Revision 2, approved by you on 2026-12-09, together with both points under "Needs your decision". Revision 1 went through `/speclane:review-plan` (architecture and code-quality, both APPROVE_WITH_CHANGES, no critical findings; report in `.claude/work/reviews/lane-rewrite-reconcile-review.md`). Revision 2 takes in every warning. See "Changes from review".
> **Created**: 2026-12-09
> **Type**: `bug` (ADR-0004: SPEC-001 commits the failing tests, SPEC-002 makes them pass)
> **Base**: `origin/main` at f359159 (merge of logdin/speclane#18)
> **Source**: the critical finding of the parallel-lanes review, deferred by you to this follow-up

---

## Needs your decision when you approve

1. **Recovery from a `main-moved` stop accepts the lane as graded.** After you look at the outside commit and tick the question, the next run merges the lane first (wave loop step 2) as a real merge commit. Only the post-merge check (`commands.test`, then `commands.analyze`) runs on it. Converge doesn't grade the lane again. The alternative, a re-grade path, needs a new way to clear `converge` that execute doesn't have today. If you don't accept the lane as graded, revert the outside commit or fix the lane in its worktree before you re-run. Approving this plan accepts that recovery.
2. **A `main-moved` hit stops every lane of the wave,** as `ambiguous` does, even when only one lane's path was touched. That is what the brief asked for ("stop that wave"). The other lanes stay unmerged with their worktrees, and the next run merges them first.

---

## Problem Statement

### Current State

Both gaps are reproduced by `.claude/work/plans/lane-rewrite-reconcile-repro.py` (copied into the item as `context/repro_test_lane_rewrites.py` at init; it runs from `tests/scripts/`). Against f359159 it runs 18 tests: 11 regression tests fail and 7 control tests pass.

**Gap 1: rewritten SHAs send `done` specs back to `approved`.** Execute's state script (`skills/execute/SKILL.md` §2, the first `<<'PYEOF'` heredoc, lines 146-187) records each spec's trailer commits by SHA in `commits:`. Its one backward move treats a recorded SHA as gone when it is in no trailer commit found, not an ancestor of HEAD, and on no ref (`for-each-ref --contains`). A gone SHA is cleared, and the spec goes back to `approved` unless it is `draft`, `blocked` or `deferred`.

Any rewrite removes the old SHAs from every ref: a rebase of a lane branch, an amend, or (most often) a rebase of the item branch onto a newer main before the PR. The forward pass first adds the rewritten commits, which carry the same `Spec:` trailer, so a `done` spec keeps `done` for a moment. Then the backward move sees the old SHA as gone and sets the spec to `approved`. The next run moves it to `committed` (it has commits) and grades it again, but no worker rebuilds it. `scripts/item_state.py` runs the same script read-only, so `/speclane:next` and the inbox show the item one phase back.

**Gap 2: a commit on the main tree's branch during a wave goes unnoticed.** The §9 lane helper's `baseline` snapshots only the main tree's *dirty* paths, and `compare` diffs that snapshot. A change *committed* on the target branch while the wave runs leaves the dirty set unchanged, so `compare` returns `changed: []`. Then `merge` folds the lane in on top of a commit its converge round never saw, or fails with a `conflict` that doesn't name the cause.

### Desired State

1. Reconcile replaces a recorded SHA that left every ref with the spec's reachable trailer commit it was rewritten into, matched by patch-id or else by subject. The spec keeps its status, and the output says so. Only a SHA with no match is cleared, with today's move back to `approved`.
2. `lane baseline` also records the branch and HEAD. `lane compare <lanes>` reports, and `lane merge X` refuses on, outside commits since then that touch a path one of those lanes owns. The report names the commit, the path and the lane. Execute's wave loop stops the whole wave with a new stop result, `main-moved`, and nothing merges.

---

## Design Decisions

### Decision 1: How a rewritten SHA is matched

**Context**: Only the old SHA is recorded. Its commit object usually still exists after a rewrite: unreachable objects survive until the reflog entries expire and `git gc` prunes them.
**Options Considered**:
1. **Match by `Spec:` trailer alone**: any unrecorded trailer commit of the spec replaces a gone SHA. Simple, but a spec whose branch was pruned and whose work was redone differently would keep `done` for code nobody graded.
2. **Trailer, then patch-id (`git patch-id --stable`), then subject**: exact for a clean rebase or a reworded commit; the subject covers a rebase that resolved a conflict inside the commit.
3. **Record patch-ids in frontmatter**: survives gc, but adds a frontmatter key every reader must learn.
**Decision**: Option 2. The steps:
- **Which SHAs**: only a gone SHA whose commit object still exists (`git cat-file -e <sha>^{commit}`). If the object was pruned, nothing can be matched and today's behaviour applies.
- **Which specs**: specs that aren't `draft` or `deferred`. Those two keep today's behaviour: the gone SHA is cleared and the status kept. The forward pass never records new commits for them.
- **Candidates**: the spec's own trailer commits reachable from HEAD or the item's lane branches (`found[sid]`).
- **Patch-id, first**: tried for every gone SHA before any subject match, against any candidate, including one already recorded. This covers a backup branch that kept the old SHA reachable for one run.
- **Subject, second**: only against candidates that weren't in `commits:` before this run.
- **One to one**: each candidate is matched at most once. Gone SHAs are taken in recorded order, candidates oldest first.
- **Prefixes**: SHAs compare by prefix, as `known` does today, because `commits:` may hold short SHAs.
**Rationale**: It fixes every rewrite that keeps the same work, without a format change. It can't keep `done` for a commit that isn't the same patch or the same message.

### Decision 2: What reconcile writes and reports

**Decision**:
- **`commits:`**: the replacement is written explicitly. The old SHA's place in the list takes the new SHA, and duplicates are removed. Nothing relies on the forward pass having added it.
- **`rewritten`**: a matched SHA is not listed in `unreachable`. It goes in a new key `rewritten` (`{specId: {oldSha: newSha}}`), present only when non-empty, like `unmerged` and `unreachable`.
- **`changes`**: one line per matched SHA, `SPEC-NNN: recorded commit <old7> rewritten as <new7> (patch-id|subject), <status> kept`.
- **Unmatched SHAs**: as today. If a spec has one matched and one unmatched gone SHA, the unmatched one still sends it back to `approved`.
**Rationale**: Runs without rewritten SHAs print exactly what they print today. `item_state.py` reads only `specs` and `laneTable` (`scripts/item_state.py:681-697`), so it needs no change.

### Decision 3: What "a path a lane owns" is

**Decision**: For each lane it checks, the helper counts:
- every `## Files` path of the lane's specs (exact, or a directory entry ending in `/` as a prefix);
- every path its branch changed since its recorded base (`git diff --name-only --no-renames <base>...speclane/<item>/<lane>`).
Paths under the item folder and the worktree folder are ignored, as `baseline` already ignores them.
- `compare` checks the lanes it is given (`compare A,B`, the wave's lanes; every lane with a branch when none are given).
- `merge X` checks lane X.
Lanes outside the wave, such as a stopped lane from an earlier run, aren't checked by `compare`. They're checked when they merge.
**Rationale**: `## Files` is the lane's declared scope, the same owner map `compare` uses today. The branch diff adds a worker's recorded deviations. Scoping to the wave keeps an unrelated old lane from stopping it.

### Decision 4: How an outside commit is found

**Context**: Between `baseline` and the wave's merges, nothing in the wave loop commits on the target branch. Workers commit on lane branches; the bookkeeping commit comes after the merges; step 2's bookkeeping is followed by a fresh `baseline`. During the merges, the helper's own merges move HEAD.
**Decision**:
- **`baseline`** stores `state['head']` (HEAD) and `state['head_branch']` (the main tree's branch), and resets `state['own'] = []`.
- **`merge X`**, on success, appends the lane's tip and, for a real merge, the merge commit to `state['own']`. `head` never moves during a wave.
- **Outside commits** are the commits in `git rev-list --reverse <head>..HEAD --not <each tip in own>`, minus the merge commits in `own`. Each commit's paths are `git diff --name-only --no-renames <commit>^1 <commit>`. For a merge commit you made (a `git pull`), that first-parent diff includes the edits made in the merge itself.
- **A rewound branch**: if `head` is not an ancestor of HEAD (a `reset`, an amend, a rebase of the target), the paths of `git diff --name-only --no-renames <head> HEAD` count, each with `commit: null`, and the message says the branch was rewound or rewritten.
- **The check is skipped** when the state has no `head` (a run started by an older helper) or `head_branch` isn't the current branch (`merge` reports `wrong-branch` for that anyway).
- **`compare`** keeps `ok: true` (it reports, the skill decides). It adds `moved: [{commit, path, lane}]`, sorted by commit order then path with duplicates removed, and a one-line `message` naming each path, its lane and its commit. Both keys appear only when non-empty.
- **`merge X`** checks in this order: `wrong-branch`, then `main-moved`, then `dirty-overlap`. `main-moved` returns `ok: false`, `paths` and an `error` naming the paths, lane X and the commits, and merges nothing.
- **`save()`** writes to a temp file and `os.replace`s it, since the state is now written after every merge.
- **Execute §4 step 6**: `lane compare <the wave's lanes>`. When it returns `moved`, every lane of the wave stops with `main-moved`, and nothing merges. `moved` wins over `ambiguous`, and both are printed. A `main-moved` result from `merge X` stops that lane, and no more lanes of the wave merge.
**Rationale**: `compare` runs before every merge of a wave, so the wave stops before anything lands. The check in `merge` covers a commit that lands after `compare`. Keeping `head` fixed and leaving out the helper's own merges means a commit that lands between two merges is still seen by the later lane.

### Decision 5: Recovery from `main-moved`

**Decision**: The §7 summary and the runbook's Stops table say:
- Look at the printed commit.
- If the lane's work still holds, tick the question and re-run. That accepts the lane as graded: the next run takes a fresh baseline, merges the lane first as a real merge commit, and runs the post-merge check, but converge doesn't grade it again.
- Otherwise, revert the outside commit, or fix the lane in its worktree, before re-running.

The runbook also says that commits made between runs, before the next baseline, aren't checked. §8's `--stopped` list names `main-moved`. Its script takes any result string, so it needs no change.

### Decision 6: Scope

**Decision**: These files change:
- `skills/execute/SKILL.md`: §2 of the state script, the text of §4 step 6, §7's recovery list, §8's result list, and the §9 helper and its table.
- the new test file.
- `docs/runbook.md`: "Parallel runs", the Stops table, and the `prune --force` note at line 139, which now applies only without a rewritten copy.
- `CHANGELOG.md`, under Unreleased.

Nothing changes in `scripts/` (a separate session may be building the ADR-0005 outbox there), in `workflows/execute.js`, or in the finalize gate, which reads trailers from HEAD and not recorded SHAs. Squash merges stay unsupported: they remove the `Spec:` trailers, which are the record.

---

## Architecture

### Files

```
skills/execute/SKILL.md                 state script §2; §4 step 6; §7 recovery; §8 result list; §9 helper + table
tests/scripts/test_lane_rewrites.py     new: the regression tests (SPEC-001)
docs/runbook.md                         Parallel runs: outside commits; Stops table gains main-moved; prune note
CHANGELOG.md                            Unreleased entry
```

### Key interfaces

```text
state script output (new key, only when non-empty):
  rewritten: {"SPEC-001": {"<old sha>": "<new sha>"}}
lane helper state (.git/speclane/<item>.json): + head, head_branch, own
  baseline         -> also stores head, head_branch; resets own
  compare [A,B]    -> ok:true, + moved:[{commit|null, path, lane}], message   (only when non-empty)
  merge X          -> ok:false, result:"main-moved", paths, error; on success appends to own
execute wave loop: new stop result `main-moved`
```

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | Regression tests: rewritten spec SHAs and main commits during a wave | P0 | — |
| SPEC-002 | Fix: match rewritten SHAs in reconcile; stop the wave on outside main commits | P0 | SPEC-001 |

**SPEC-001** creates `tests/scripts/test_lane_rewrites.py` from `context/repro_test_lane_rewrites.py`, unchanged. Acceptance:
- `python3 -m unittest discover -s tests/scripts -p test_lane_rewrites.py` exits non-zero. Exactly these 11 tests fail or error, each with the assertion shown:
  - `test_rebased_lane_keeps_done_spec_done`: `SPEC-001` found in `unreachable`.
  - `test_reworded_commit_matches_by_patch_id`, `test_changed_patch_matches_by_subject`, `test_several_commits_with_one_subject_pair_one_to_one`: `KeyError: 'rewritten'`.
  - `test_rebased_item_branch_keeps_done_spec_done`: `('approved', …) != ('done', …)`.
  - `test_rewritten_copy_recorded_earlier_still_matches`: one recorded SHA where two are expected.
  - `test_compare_reports_a_main_commit_to_a_lane_path`, `test_compare_sees_a_rewound_branch`: `KeyError: 'moved'`.
  - `test_compare_sees_a_change_made_by_a_merge_on_main`: `'src/b.txt' not found`.
  - `test_merge_refuses_after_a_main_commit_to_the_lane_path`, `test_merge_sees_a_commit_that_lands_between_two_merges`: `'conflict' != 'main-moved'`.
- The 7 control tests pass.
- The files of SPEC-001's trailer commits are exactly `tests/scripts/test_lane_rewrites.py`. Check: `git log --format= --name-only --grep='^Spec: lane-rewrite-reconcile/SPEC-001$' HEAD`.

**SPEC-002** changes the other files listed under "Files". Acceptance:
- The same unittest command exits 0.
- `tests/run.sh` exits 0, and `claude plugin validate .` passes.
- The existing `test_unreachable_sha_is_cleared_and_spec_goes_back_to_approved` passes unchanged.
- `tests/scripts/test_lane_rewrites.py` is unchanged since SPEC-001's commit.
- The state script is still the first `<<'PYEOF'` heredoc in `skills/execute/SKILL.md`.
- `main-moved` appears in §4 step 6, §7's recovery list, §8's result list, the §9 table, and the runbook's Stops table.
- `CHANGELOG.md` has an entry under `## Unreleased`.
- The files of SPEC-002's trailer commits include nothing under `scripts/` or `workflows/`. Check: `git log --format= --name-only --grep='^Spec: lane-rewrite-reconcile/SPEC-002$' HEAD`.

### Lanes (advisory)

| Lane | Specs (in order) | Depends on lanes |
|------|------------------|------------------|
| A | SPEC-001 | — |
| B | SPEC-002 | A |

---

## Execution Order

```
Lane A: SPEC-001 (failing tests)
       │
       ▼
Lane B: SPEC-002 (fix)
```

The repo runs lanes serially (`maxParallelLanes` unset), as ADR-0004 needs: lane A converges while HEAD has the failing tests and no fix.

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| A subject match pairs a gone SHA with the wrong commit of the same spec (fix rounds share a subject) | Patch-id goes first; subject candidates are only commits not recorded before; one-to-one, in order (test with two same-subject commits). A wrong pair keeps `done` only for a spec whose same-message commit exists, which finalize's gate and the PR review see. |
| The old commit object was pruned | Nothing to match, so today's move back to `approved` applies (control test). The runbook says so. |
| A run started by the old helper has no `head` | `compare` and `merge` skip the check, as before (control test). The next `baseline` records it. |
| False stop from an unrelated commit on the target branch | Only paths of the wave's lanes count (control tests). The wave's own merges are left out (control test). |
| A stale `head` when someone runs `lane merge X` by hand after a run | `merge` then reports `main-moved` for commits since that run's last baseline. The §9 text says the helper's `merge` belongs to the wave loop; `baseline` resets it. |
| Two sessions run the same item from different branches | `head_branch` must match the current branch, or the check is skipped (and `merge` reports `wrong-branch`). |
| The ADR-0005 outbox session edits `scripts/` or `CHANGELOG.md` | No change in `scripts/`. A CHANGELOG conflict is resolved at merge by keeping both entries. |

---

## Rollout and rollback

- Merged with `--no-ff` like every item. The change goes in the next release's notes (Unreleased); no release is cut here.
- Rollback: `git revert -m 1 <merge sha>` on `main`. The old helper ignores the new state keys (`head`, `head_branch`, `own`), and every reader ignores the `rewritten` output key, so a revert needs no clean-up.

---

## Changes from review (revision 1 → 2)

- **`head` stays fixed during a wave, and the helper's own merges are left out** (`state['own']`), so a commit landing between two merges is still seen (architecture W1; test added).
- **Paths come from each commit's first-parent diff, `--no-renames`.** This covers edits made inside a merge commit and renames away from a lane path (both reviewers; test added).
- **A rewound or rewritten target branch counts** (`commit: null`) (both reviewers; test added).
- **`compare` is scoped to the wave's lanes** (`compare A,B`) (both reviewers; control test added). A `## Files` entry ending in `/` matches as a prefix.
- **`draft` and `deferred` specs keep today's behaviour.** The replacement is written explicitly (both reviewers).
- **Patch-id matches any reachable trailer commit, including recorded ones** (backup-branch case); the subject fallback only matches unrecorded ones (both reviewers; test added).
- **`compare` keeps `ok: true`.** The order of checks in `merge` is stated. `moved` wins over `ambiguous`. `moved` is ordered deterministically (code-quality).
- **New tests:** item-branch rebase, patch-id only, unmatched candidate, pruned object, same-subject pairing, the wave's own merges, a lane with real work in the merge refusal, and old state without `head` (code-quality).
- **Acceptance checks scoped by trailer**, not by a merge base, since lanes run serially here. The test file must be unchanged since SPEC-001. Each failing test's expected assertion is stated (code-quality).
- **Recovery semantics stated as a decision for you**; atomic `save()`; `head_branch`; the runbook's prune note and the §7, §8 and §9 lists (both reviewers).

---

## Success Criteria

- [ ] SPEC-001's tests fail on the item branch before SPEC-002, and pass after it
- [ ] `tests/run.sh` exits 0; `claude plugin validate .` passes
- [ ] Finalize passes (execute is high-risk, so with cross-model verify)
- [ ] PR CI green; independent subagent check against both specs
