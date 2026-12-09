# Plan Review: .claude/work/plans/parallel-lanes.md

**Date**: 2026-12-07 | **Agents**: architecture (general-purpose), code-quality (general-purpose)

Run by hand, following `skills/review-plan/SKILL.md` (no `.claude/speclane.json`, so the two built-in reviewers; synchronous fallback instead of the `review-plan-agents` workflow, because the plugin wasn't loaded in this session). Findings were merged across reviewers and spot-checked against the code; "Verified" marks the ones the consolidator re-checked.

## Summary

| Reviewer (name / agent) | Verdict | Critical | Warnings |
|-------|---------|----------|----------|
| architecture / general-purpose | REQUEST_CHANGES | 5 | 5 |
| code-quality / general-purpose | REQUEST_CHANGES | 4 | 7 |

**Overall Verdict**: REQUEST_CHANGES

## Consolidated Action Items

### 🔴 Critical (Must Address)

1. **`done` before merged: code can be lost or shipped unmerged** (both reviewers). §8 sets `committed → done` on any converge `pass` (`skills/execute/SKILL.md:480-482`, verified). In parallel mode converge runs in the lane worktree before the merge, so a lane that then hits `conflict`, `integration-failed`, or a kill before merge ends with `done` specs whose commits live only on `speclane/<item>/<lane>`. Reconcile never moves backward (`SKILL.md:211-212`), `done_lane` drops the lane from `dependsOn` (`SKILL.md:171-176`), dependents start from a HEAD without the code, and finalize ships it.
   **Fix**: one definition of "lane finished" used by §8, `done_lane`, and the scheduler: converge pass **and** merged **and** post-merge check pass. §8 keeps specs `committed` with a recorded reason otherwise. Reconcile treats a `done` spec whose trailer commits aren't ancestors of HEAD as unmerged and §4 sends that lane as merge-only work. Add §8 to SPEC-007's Files.

2. **Rollback by unsetting `maxParallelLanes` breaks once lane branches exist** (both). Reconcile (SPEC-002) records shas that exist only on lane branches. Back in serial mode, converge grades the main tree where those commits are absent, fails, and fix workers re-implement the specs. The printed "remove" command deletes a branch whose shas the frontmatter still lists, and nothing ever clears them.
   **Fix**: serial pre-flight fails while `speclane/<item>/*` branches carry trailer commits not in HEAD, and says merge or prune. `remove`/`prune` refuse a branch with commits not in HEAD without `--force`. Reconcile flags recorded shas unreachable from any ref. Rewrite the plan's Rollback line.

3. **Lane worktrees don't contain the work item** (architecture). A worktree holds tracked files only. The item folder is usually uncommitted until the §7 bookkeeping commit, `--write` leaves reconciled frontmatter uncommitted just before the run (`SKILL.md:227`), and `specPath` is passed relative to the repo root (`SKILL.md:177`, verified). Workers and graders in the worktree would find no spec, or a stale one; untracked `contextFiles` too.
   **Fix** (decide one): pass absolute main-tree paths for `specPath`, `contractFile` and `contextFiles` and say so in the prompts, or require the item folder committed before a parallel run.

4. **Default `worktreeDir` under `.claude/` is wrong** (architecture critical, code-quality warning). `docs/config.md:28` (verified): Write/Edit under `.claude/` asks for approval every time and headless runs refuse it, so every worker edit would prompt. Inside the repo, test runners and linters in the main tree (including the post-merge check) can discover N duplicate copies of the code, and recursive greps need `--exclude-dir=worktrees` (`skills/init/SKILL.md:86`). In a session that is itself a Claude worktree, lane worktrees nest inside it.
   **Fix**: default outside the working tree (a sibling `../<repo>.speclane/<item>/<lane>`, or under `$(git rev-parse --git-common-dir)`); state the permission and cwd trade-off. Answers open question 2.

5. **`merge` conflates "local changes would be overwritten" with a conflict** (code-quality). Verified in a scratch repo: with a dirty main-tree file the lane changes, `git merge` exits 1 with "would be overwritten by merge. Aborting", writes no MERGE_HEAD, and `git merge --abort` then fails with exit 128. Likely in practice: the §3 guard only checks `## Files`, while lanes also commit derived files.
   **Fix**: pre-merge check (dirty paths ∩ `git diff --name-only HEAD...<branch>`) returning a distinct `dirty-overlap` result; abort only when MERGE_HEAD exists; recovery text per result; both cases in `test_lanes.py`.

6. **"Main tree unchanged" has no baseline and can't be attributed** (both). The main tree is already dirty at start (`--write` frontmatter, user edits), changes legitimately on each merge, and the check agent's test/analyze may write coverage or build output. With two lanes running, a stray edit can't be pinned on one lane.
   **Fix**: snapshot a baseline (porcelain plus blob hashes) before the first lane; run `status` inside the serialized merge queue; exclude the item folder and known check outputs; attribute by lane file sets; when ambiguous, pause merges and block every lane that was running, saying the cause is ambiguous.

### 🟡 Warnings (Should Address)

7. **Worktree rules belong in §5 and `converge.md`, not only prompts** (both). Subagent Bash cwd resets and relative file-tool paths resolve to the session root, so prompts need `cd <abs> &&` / `git -C` on every call and absolute paths. §5 (`SKILL.md:235-263`) and `contractNote` (`execute.js:245-247`) hardcode bare `git add/commit`. `agents/converge.md:16-23` (verified) allows only `git show/log/blame/diff` plus Acceptance commands and grades "at the current HEAD", so graders would grade the main tree or refuse. §6 reports a failed spec's dirty paths from the main tree (`SKILL.md:307`). Add `agents/converge.md` to the plan's files.

8. **The git-ops shim is the weakest link** (both). An LLM can paraphrase or fabricate the JSON (a schema checks shape, not truth); `python3 <pluginRoot>/scripts/lanes.py` lives in the plugin cache outside the project and may raise permission prompts; `commands.setup` such as `pnpm install` can exceed the Bash tool's default timeout. Mitigations: return stdout verbatim in one string field and `JSON.parse` it in `execute.js`; `lanes.py` reads `.claude/speclane.json` itself (state-script pattern, `SKILL.md:73-75`); verify merges by checking the lane tip is an ancestor of the returned `head`. Both reviewers suggest reconsidering Decision 2 option 2 (skill-driven waves) as v1.

9. **Concurrent writers on shared `.git` state** (code-quality). N worktrees committing while the main tree merges and `worktree add` runs share `packed-refs`, `objects/` and auto-gc, which gives transient `*.lock` failures that a worker would report as a spec failure. Fix: `flock` on `<common-dir>/speclane.lock` in `lanes.py`, `-c gc.auto=0 -c maintenance.auto=false`, and a one-retry rule for lock errors in §5. Extend the stash warning (`SKILL.md:220`) to lane worktrees.

10. **Killed mid-merge or mid-setup has no recovery** (code-quality). Killed mid-merge leaves MERGE_HEAD or markers, and the bookkeeping `git commit --only` would commit inside a merge; killed after merge but before remove reuses a stale worktree; killed during setup returns `reused: true` and never re-runs setup. Fix: state script refuses with a merge/rebase/cherry-pick in progress; setup-complete marker in the worktree's git dir; `create` on a branch already in HEAD returns `merged: true`.

11. **Base and merge target are under-specified** (architecture). The workflow can't read refs, so `lanes.py` must resolve the base itself (session branch HEAD at create time, only after dependency merges) and record the merge target at first create, refusing if the main tree's branch changes mid-run. A reused lane branch on resume predates other lanes' merges; say the post-merge check covers that.

12. **Resume cache identity** (architecture, rated critical; consolidator downgraded). A positional cache hands call N the recorded result of whatever was call N before, so a resumed parallel run could give lane B lane A's WORKER result. Downgraded because the Workflow tool resumes only when `resumeFromRunId` is passed and the skill starts a fresh run each time, but cheap insurance is right: validate `lane` on WORKER results and `specId` on converge and fix results, and say in the runbook never to resume a parallel run by run id.

13. **SPEC-006 acceptance isn't testable with today's harness** (code-quality). `tests/workflow/harness.mjs` resolves every mocked agent after the same 1 ms timeout (verified), records no start/end order, and passes no `pipeline`. Add `harness.mjs` to SPEC-006's Files with deferred replies and recorded order. Missing scenarios: git-ops returns null or garbage; setup fails; `integration-failed` while an independent lane is mid-flight; cap counted over lanes not agents; resume of an unmerged lane runs merge only; deterministic `lanes` order in the result.

14. **SPEC-001's "byte-identical dry run" contradicts the plan** (both). The dry run prints `input.settings` and `input.lanes` (`SKILL.md:179, 198`), which gain new keys. Either emit new keys only when set, or restate the criterion. The single-spec script builds `settings` separately (`SKILL.md:403-405`). `tests/scripts/test_scripts.py:28` unpacks exactly four heredocs (verified), so any new heredoc in the execute skill breaks every script test.

15. **Spec breakdown** (both).
    - SPEC-006 bundles scheduler, git-ops, merge queue, post-merge check and main-tree check: split into scheduler plus workspace lifecycle, then merge queue plus checks.
    - Lanes table lacks the Worker column, so rule 5 can't be checked and pre-flight requires `default`/`sonnet`.
    - SPEC-005 → SPEC-003 is an unneeded edge; SPEC-004 has a hidden dependency on SPEC-001's config shape unless `lanes.py` takes values as arguments.
    - "Lanes A and D would be exclusive" contradicts SPEC-003's own acceptance (dependent lanes are never listed).
    - Missing Files: `agents/converge.md`, `tests/workflow/harness.mjs`, `tests/static_test.py`, §8 and the "one lane at a time" text in `skills/execute/SKILL.md:3, 233`.
    - Releases are a separate `release:` commit touching `plugin.json`, `marketplace.json`, `CHANGELOG.md` and the pin at `tests/static_test.py:87` (verified). SPEC-007 should add an `## Unreleased` entry only.

### 🟢 Suggestions

16. **Say why `scripts/lanes.py` breaks the heredoc convention** (both). Every helper today is a heredoc extracted by `tests/scripts/test_scripts.py`; a workflow agent needs a path, which justifies the exception. Add a static test that the skill passes `pluginRoot` correctly, update README and `plugin.json` text that says "serial lanes", and note in CHANGELOG that `additionalProperties: false` in the schema means new keys fail older pinned schema URLs.

17. **Skip the post-merge check after a fast-forward** (code-quality). The tree then equals the lane tip converge already graded; run the check only for real merge commits.

## Open Questions

1. When does a lane count as finished for its dependents: after converge pass, after merge, or after the post-merge check? (Item 1 recommends after the check.)
2. After `integration-failed`, does the merge stay on the session branch, or is it reverted with a non-rewriting `git revert -m1`? Do independent lanes still merge on top of it?
3. Parallel runs: absolute main-tree spec paths, or require the item folder committed first?
4. Single-spec mode with `maxParallelLanes > 1`: always serial in the main tree? How does it treat a spec whose commits exist only on an unmerged lane branch?
5. Is the main Claude session blocked while the Workflow runs? If the user can keep editing, merges and the main-tree check race with them.
6. Does the Workflow runtime run `agent()` calls concurrently outside `parallel()` (for example `Promise.race` over un-awaited calls)? The scheduler needs start-on-ready, not a barrier.
7. Are globs in `## Files` and `sharedFiles` matched with fnmatch or git pathspec semantics, and is it the same matcher the guard uses?
