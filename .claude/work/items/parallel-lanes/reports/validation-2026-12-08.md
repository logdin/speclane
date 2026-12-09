# Validation Report: parallel-lanes

**Date**: 2026-12-08
**Specs**: 8 done (SPEC-001..SPEC-008)
**Verdict**: pass, advisory: 2 critical review findings (1 fixed, 1 needs a decision on SPEC-003)

> **Scoped finalize.** This gate covers SPEC-001..SPEC-008 only. SPEC-009 (lane events) is still a draft on purpose: it waits for the outbox writer (ADR-0005) to land on main. The finalize done gate requires every spec in the item to be done, so the lead chose to run steps 2–6 with SPEC-009 left out in memory. SPEC-009 was not moved or edited. This item has no `type` (legacy), so nothing is recorded in `phases/`.

## Summary

| Check | Status |
|-------|--------|
| Gate: `claude plugin validate .` | pass (exit 0; warnings: plugin.json has no author and no icon, both from before this item) |
| Gate: `tests/run.sh` | pass (exit 0): static 11 OK, execute.test.mjs 39/0, finalize.test.mjs 9/0, scripts 151 OK, examples 4 PASS |
| Reviews | 1 group (general-purpose), 2/2/5 critical/warning/suggestion, score 80 |
| Cross-model verify | APPROVE ([verify-2026-12-08.md](verify-2026-12-08.md)) |

The gate ran on 9d51294, after the in-scope review fixes.

## Specs

| Spec | Commits | Reviewer(s) |
|------|---------|-------------|
| SPEC-001 | 208864a | general-purpose |
| SPEC-002 | 12bc3d9 | general-purpose |
| SPEC-003 | ed8ee0f | general-purpose |
| SPEC-004 | 9efeb81 | general-purpose |
| SPEC-005 | 4a70094 | general-purpose |
| SPEC-006 | 1849dab | general-purpose |
| SPEC-007 | e9e5a2a | general-purpose |
| SPEC-008 | cb10247 | general-purpose |

## Agent Reviews

### general-purpose (SPEC-001..SPEC-008)

All 41 acceptance criteria in SPEC-001 to SPEC-008 pass. I checked them by running the suites, the git grep and JSON checks, and by reading the code. `bash tests/run.sh` prints ALL PASS; the scripts suite ran 151 tests, test_lanes.py 18, execute.test.mjs 39 passed and 0 failed, finalize.test.mjs 9 passed and 0 failed, and `claude plugin validate .` passed with warnings.

Per criterion:
- SPEC-001 (4 functional, 3 test/quality): pass. The schema integer with minimum 1 rejects 0, 1.5 and true. The settings keys are added only when the config sets them. docs/config.md has all three sections, the .gitignore / `--exclude-dir=.speclane` warning, and the runbook links.
- SPEC-002 (6 functional, 3 test/quality): pass. create reuses a worktree, re-runs setup when its marker is missing, and reports merged. merge covers conflict with the merge aborted, dirty-overlap, wrong-branch, ff and a merge commit with no trailer. remove refuses without --force and reports cleared with it. compare attributes paths and leaves out the item folder. state_script() still returns the state script.
- SPEC-003 (6 functional, 2 test/quality): pass. unmerged is reported, and serial mode refuses with `lane prune`. MERGE_HEAD is refused. unreachable shas are listed and cleared. The inbox skips `speclane/` branches and refuses inside a lane worktree. Single-spec mode refuses a spec of an unmerged lane. approved_by is kept.
- SPEC-004 (5 functional, 2 test/quality): pass. Paths are normalised before the overlap check, dependencies go to later waves, the cap is respected, there is no waves key at 1, the dry run prints the waves, and init names rule 6.
- SPEC-005 (5 functional, 2 test/quality): pass. The workspace rules appear in the worker, converge and fix prompts. Only the worker and fix prompts get gc.auto=0, maintenance.auto=false and the lock retry. converge.md allows `git -C`. The §5 commit line is still present.
- SPEC-006 (5 functional, 3 test/quality): pass. Lanes overlap and maxActive counts both. At most two run at once and results come back in input order. A worker reply for another lane is treated as a mismatch. A converge or fix reply for another spec is not counted. Serial mode is unchanged.
- SPEC-007 (6 functional, 3 test/quality): pass. A stopped lane's specs stay committed with blocked_reason set. One Q line is written per stopped lane without duplicates, and it stays one line. waiting-on-human is reported. Serial mode is unchanged. The §4 and §7 text is present and resumeFromRunId is never passed.
- SPEC-008 (6 functional, 2 test/quality): pass. The README grep is empty and the README mentions maxParallelLanes. The two plugin descriptions are identical and still at 0.2.0, and the marketplace root description is unchanged. The runbook has `## Parallel runs` with the required terms and the rollback text. CHANGELOG has Unreleased above 0.2.0.

Beyond the spec text there are two problems: one I confirmed with a test and one found by reading the skill. First, a new reconcile step applies to every run, including the default serial mode. It moves a `done` spec back to `approved` whenever one of its recorded shas is no longer on any branch. This happens even when the rebased commit carrying the same trailer is found again. I reproduced this with a rebase in a scratch repo. Second, the wave loop has no rule to stop re-planning a lane that ran but neither finished nor stopped. A lane left untestable or whose worker died can be re-run in every pass of one /speclane:execute run, with no end.

The smaller items are listed below as warnings and suggestions.

| # | Severity | Finding | Ref | Outcome |
|---|----------|---------|-----|---------|
| 1 | critical | Unreachable-sha reconcile moves done specs back to approved after a rebase or squash (all modes, including serial) | skills/execute/SKILL.md:170-182 (state script, 'Recorded shas no ref contains') | not fixed: the fix changes SPEC-003 behaviour, so it goes to the user |
| 2 | critical | Wave loop can re-run an unfinished lane indefinitely within one run | skills/execute/SKILL.md:§4 Wave loop steps 3, 6 and 9 (~lines 300-325) | fixed in 9d51294 |
| 3 | warning | Step 2 (pending merges plus post-merge check) runs after the step 1 baseline and is never re-baselined | skills/execute/SKILL.md:§4 Wave loop steps 1-2 | fixed in 9d51294 |
| 4 | warning | `lane compare` results that are attributed to a lane are ignored | skills/execute/SKILL.md:§4 step 6 first bullet | not fixed: changes the stop rules, a follow-up |
| 5 | suggestion | `setup-failed` is missing from the §8 list of stop results | skills/execute/SKILL.md:§8 '--stopped X:<result>' bullet | fixed in 9d51294 |
| 6 | suggestion | Any `speclane/` branch is treated as a lane branch | scripts/item_state.py:403-412; skills/execute/SKILL.md §9 (branch_now check) | not fixed: suggestion, a follow-up |
| 7 | suggestion | worktreeDir is not validated as a relative path inside the repo | skills/execute/SKILL.md §9 (`wt_dir = os.path.normpath(...).strip('/')`); schema/speclane.schema.json worktreeDir | not fixed: suggestion, a follow-up |
| 8 | suggestion | Wave mode runs lanes in chunks, not as a pool | workflows/execute.js:509-540 | not fixed: suggestion, a follow-up |
| 9 | suggestion | commands.setup runs under zsh when installed, otherwise sh | skills/execute/SKILL.md §9 create (`shutil.which('zsh') or 'sh'`) | not fixed: suggestion, a follow-up |

### Finding details

1. **Unreachable-sha reconcile moves done specs back to approved after a rebase or squash (all modes, including serial)**: For each spec, the step drops recorded shas that no ref contains, then runs `if st not in ('draft','blocked'): s['status'] = 'approved'`. It does this whether or not the spec still has commits, and whatever its status was, `done` included. It is also not gated on maxParallelLanes, so it affects every serial user. Reproduced in a scratch repo: a `done` spec, then a rebase that rewrites its commit, then `--write`. The changes were ['SPEC-001: commits +1', 'SPEC-001: 1 recorded commit(s) on no branch, cleared, done -> approved'], leaving status `approved` with the new trailer commit present. After a squash-merged PR whose branch was deleted, the trailers may not be found at all. Then commits become [] and the next execute re-implements done specs. item_state.py runs the same script, so the inbox and status views would also show the item as back at execute. Fix: only move a spec backward when no trailer commits remain (and then to `approved`). Leave `done` alone, or move only `committed` specs, and never touch a spec whose `found` commits are still in HEAD. Add a test for a rebased `done` spec.
2. **Wave loop can re-run an unfinished lane indefinitely within one run**: Step 6 says a lane that didn't finish (converge failed, untestable, or worker died) 'isn't a stop … its worktree stays for the next run'. But step 9 then goes back to step 3, which re-plans from real state. The state script still sends that lane's `committed` or `approved` specs, so the lane lands in waves[0] again. An `untestable` spec stays committed with converge untestable and is graded again on every loop. A lane whose worker keeps dying is likewise rescheduled each time. Nothing ends the loop. Fix: track the lanes already attempted in this invocation and leave them out of later waves, or end the run after a wave in which any lane didn't finish, as serial mode does by running once.
3. **Step 2 (pending merges plus post-merge check) runs after the step 1 baseline and is never re-baselined**: The baseline is taken in step 1. Step 2 then merges pending lanes and runs commands.test and commands.analyze in the main tree, and the first wave's `lane compare` is measured against the step 1 baseline. Any untracked, non-ignored file the check writes (coverage, caches, reports) is attributed to no lane. That stops every lane of the first wave as `ambiguous`. Take the baseline after step 2, or run `lane baseline` again at the end of step 2.
4. **`lane compare` results that are attributed to a lane are ignored**: Only `lane: null` changes stop the wave. A main-tree change to a path that a lane lists in its ## Files means that lane's worker edited the main tree instead of its workspace, the very failure the workspace rules guard against. If the lane's branch didn't also touch that path, the merge succeeds without dirty-overlap and the stray edit stays uncommitted with no report. At least print attributed changes, or treat them as a stop for that lane.
5. **`setup-failed` is missing from the §8 list of stop results**: §4 step 4, the §7 recovery list and the runbook table all name `setup-failed`. The §8 bullet still lists only conflict, dirty-overlap, wrong-branch, check-failed and ambiguous. The lead accepted the result in deviations.md, so the list just needs it added. Also note that a setup-failed lane's specs are usually `approved`, so blocked_reason is not set for them.
6. **Any `speclane/` branch is treated as a lane branch**: scan() hides every refs/heads/speclane/* branch and refuses when the current branch starts with `speclane/`. The lane helper also refuses with a 'lane worktree' message. A user branch such as `speclane/feature` would vanish from the inbox or be refused with a misleading error. The runbook calls the namespace reserved, but matching `speclane/<item>/<A-Z>` would be safer.
7. **worktreeDir is not validated as a relative path inside the repo**: `/tmp/wt` is silently turned into `<root>/tmp/wt`. `../wt` puts the worktrees outside the repo while still writing `/../wt/` to info/exclude. Add a schema pattern (not absolute, no `..` segments) or refuse such values in the helper.
8. **Wave mode runs lanes in chunks, not as a pool**: Lanes are split into fixed chunks of size cap, and each chunk waits for its slowest lane. The skill passes at most maxParallelLanes lanes per wave, so this rarely matters, but a worker pool would keep slots full. Also, the result made up for a lane that threw has `completed: []` even when the lane had commits, which disagrees with the contract ('specIds with commits').
9. **commands.setup runs under zsh when installed, otherwise sh**: The same setup command can behave differently across machines. config.md asks for POSIX commands, so always using `sh` would be more predictable, as would running it the same way the agent's Bash runs the other commands.

## Files Changed

- `.claude-plugin/marketplace.json`
- `.claude-plugin/plugin.json`
- `CHANGELOG.md`
- `README.md`
- `agents/converge.md`
- `docs/config.md`
- `docs/runbook.md`
- `schema/speclane.schema.json`
- `scripts/item_state.py`
- `skills/execute/SKILL.md`
- `skills/init/SKILL.md`
- `tests/check_examples.py`
- `tests/scripts/test_item_records.py`
- `tests/scripts/test_lanes.py`
- `tests/scripts/test_scripts.py`
- `tests/static_test.py`
- `tests/workflow/execute.test.mjs`
- `tests/workflow/harness.mjs`
- `workflows/execute.js`

## Auto-fix Edits

None: no `commands.fix` or `commands.format` is configured.
