# Plan Review: .claude/work/plans/converge-parallel.md

**Date**: 2026-12-09 | **Agents**: architecture (general-purpose), code-quality (general-purpose) | **Reviewed**: revision 1

Reviewers read the plan from its path rather than a pasted copy (both are general-purpose agents with Read).

## Summary

| Reviewer (name / agent) | Verdict | Critical | Warnings |
|---|---|---|---|
| architecture / general-purpose | APPROVE_WITH_CHANGES | 0 | 5 |
| code-quality / general-purpose | APPROVE_WITH_CHANGES | 2 | 7 |

**Overall Verdict**: APPROVE_WITH_CHANGES

## architecture review (general-purpose)

- 🟡 **The collision-safety argument breaks when a grader falls back to running the full suite itself** (converge-parallel.md Decision 2 (rule for graders) and Decision 3)
  Decision 3 says concurrent graders are safe because they 'only run targeted commands'. Decision 2 still tells a grader to run the suite itself when its HEAD differs from the shared `head`, or when the criterion's command differs 'at all' (for example `./tests/run.sh` vs `tests/run.sh`, or `bash tests/run.sh`). That decision is fuzzy and made by the model inside each grader. One spelling mismatch or a stale/hallucinated `head` would make up to maxParallelGraders graders run the full suite at the same time in one tree. That is exactly the shared-state collision Decision 3 rules out. The workflow cannot see this happen, because the fallback to one-at-a-time grading only fires when the suite result is missing. Options: (a) on a HEAD mismatch the grader marks the criterion `untestable` with ref 'shared suite stale' instead of running it, and the workflow re-grades that chunk serially; or (b) let the matching be loose (normalise `./`, `bash `, surrounding whitespace) and state that a mismatch costs one serial re-grade. Add a test for a HEAD mismatch.

- 🟡 **Wave mode is not designed: suite workspace, nested parallel(), concurrency** (converge-parallel.md Architecture / Key interfaces; workflows/execute.js:522-540; convergePrompt wsRules)
  In wave mode each lane converges in its own worktree (`l.workspace`), and convergePrompt adds wsRules plus 'Grade at the workspace's HEAD'. The plan's `speclane:suite` dispatch says nothing about the workspace. Run in the main tree, it reports the main tree's HEAD. Every grader then sees a HEAD mismatch and runs the suite itself, which is the case in the finding above, concurrently, in every lane. The suite prompt must carry wsRules(l) (`cd <workspace> &&`, `git -C`). Also, convergeSpecs would now call parallel() inside runLane, which wave mode already runs inside parallel(). The plan doesn't say whether the Workflow runtime supports nested parallel(). The harness's Promise.all would hide a problem there. The test plan has no wave-mode scenario for graders or the suite (prompt contains the workspace; maxActive is about lanes × cap). Add one, and state the nested-parallel assumption.

- 🟡 **The decisive suite verdict moves from the opus grader to an unverified sonnet report** (converge-parallel.md 'Needs your decision' #2 and Decision 2 Fallback ('never weakens a check'); agents/converge.md generator/verifier split; docs/runbook.md Model routing)
  Today each `claude-opus-4-6` grader (or `graderModel`) runs `commands.test` itself and reads the real output. Under the plan, the exit code and tail come from a `sonnet` agent. A grader can only check that the sha matches. It can't verify the exit code or the tail. On a sonnet lane the suite now runs on the same model that wrote the code, which undercuts the cross-model split the runbook and converge.md describe. So 'never weakens a check' is not accurate. Either pin the suite agent to the grader model (honouring `graderModel`), since one opus dispatch per round is cheap next to 13 suite runs, or keep sonnet but say plainly in the plan, runbook and converge.md that the full-suite evidence is no longer cross-model.

- 🟡 **A failing shared suite leaves graders without enough output to attribute the failure or give the fix worker evidence** (converge-parallel.md Decision 2 ('last 80 lines', 'Graders never run the full suite when a shared result is given'); tests/run.sh)
  In this repo `tests/run.sh` pipes each part through `| tail -3`, so the tail of a failing run names no failing test. Graders need specifics to set `introducedBy` (git blame on the failing lines) and to cite usable evidence in fixPrompt. The plan should say explicitly that on a non-zero shared exit, graders may (and should) run narrower diagnostic commands (one test file or module), which are targeted and allowed. Add a test scenario where the shared suite fails: every grader in the chunk cites it, the first spec in lane order gets the fix, and introducedBy still routes.

- 🟡 **'maxParallelGraders: 1 = today's loop call for call' is false, and the shared suite has no off switch** (converge-parallel.md Decision 1 last paragraph, Test plan #1, Rollout and rollback)
  Decision 1 says cap 1 'is today's loop call for call', and test 1 asserts 'cap 1 → ... the call order equals today's'. The rollout section says 'the shared suite run stays'. With cap 1 there is still a `suite:*` call per round and graders still skip the suite, so the label order and the grading evidence both differ from today. That test as written can't pass. There's also no per-project way to turn the new suite agent off short of reverting the release. Either make cap 1 also skip the suite (a true kill switch, so the claims hold), or add a separate key and correct the claims and test #1.

- 🟢 **Behaviour for `{files}` and `when` commands in the shared run is unspecified, and the `{files}` run is probably wasted** (converge-parallel.md Decision 2 ('{files} runs with .'); workflows/execute.js cmdText (commands are string | {run, when}))
  A spec's acceptance criteria name concrete paths (`ruff check src/x.py`), never the literal `{files}` template. A whole-project `.` run therefore never matches a criterion 'exactly', costs a full analyze per round, and can surface pre-existing findings in files the lane never touched. The plan also doesn't say whether the suite agent honours a command's `when` condition. Specify both: for example, skip `{files}` commands in the suite run and let graders run them, and evaluate `when` the same way the post-merge check does.

- 🟢 **The scope list misses some places to update** (converge-parallel.md Decision 4; skills/execute/SKILL.md lines 77 and 599; docs/config.md line 13; workflows/execute.js lines 15-25 and 34-46; docs/runbook.md 'Lanes' paragraph)
  SKILL.md builds settings in two places, the state script (line 77) and the single-spec script (line 599). Both need `maxParallelGraders` added to the 'only when set' tuple. Other places to update: the key table in docs/config.md (line 13); the header of execute.js ('Converge = ... one spec at a time', and the args.settings comment block); the model-routing table and the 'Lanes' progress-group description in the runbook (new `suite:<lane>:<n>` agents); and `test_agents_pinned` / `test_dispatch_names` in static_test.py for the new agent.

- 🟢 **Dropped grader results aren't logged** (converge-parallel.md Decision 1 ('every later result in the chunk is dropped'))
  Grader results after the first failure in a chunk are discarded silently. Log one line per dropped result (for example 'A4 converge result dropped: graded before A2 fix') so the run log explains the extra opus dispatches. The workflow's identity-check comment also mentions 'a positional resume cache'. Say whether resuming a serial run with parallel graders keeps the cached results tied to the right spec. A mismatch now blocks the spec, which would be a regression on resume.

- 🟢 **Already true today: the HEAD check doesn't see uncommitted worker edits** (workflows/execute.js runLane step 3 (converges `fresh` even when `w.failedAt` is set); worker prompt 'Leave your partial edits in place')
  In serial mode, when the worker stops partway, its uncommitted edits stay in the tree that the suite and graders run in. Comparing `git rev-parse HEAD` doesn't detect them. This is true today too, but now one suite result is shared by every grader in the round. Consider having the suite agent also report `git status --porcelain` (or whether the tree is clean), so graders can tell when the shared result came from a dirty tree.

## code-quality review (general-purpose)

- 🔴 **Suite exit codes come from an unchecked self-report by a sonnet agent, which weakens the generator/verifier split** (converge-parallel.md Decision 2 / agents/converge.md lines 13, 24 / docs/runbook.md lines 3, 169)
  Today the opus grader runs `commands.test` itself and cites output it saw. Under Decision 2 the grader cites `suite@<sha7>: exit 0`, and both the exit code and the 'verbatim' tail are an LLM's report that the grader cannot check. On a `worker: sonnet` lane, the agent reporting the most important criterion runs on the same model as the author. That conflicts with runbook line 3 ("an independent grader on a different model checks each one") and with the converge.md rationale. Suggested fix: the suite agent pipes each command's full output to a log outside the repo with a shell-appended marker, e.g. `cmd > $TMPDIR/speclane-suite-<lane>-<sha>.log 2>&1; echo SPECLANE_EXIT=$? >> ...`, and returns the path. Graders Read/grep the log for the marker and the failing lines, so the evidence is mechanical. Also run the suite agent on `graderModel` or the opus pin rather than sonnet; one opus dispatch that mostly waits on a command costs little. At minimum, update the runbook model table and its line-3 claim to say what the suite agent is trusted for.

- 🔴 **maxParallelGraders: 1 is not 'today's loop call for call', and the shared suite has no off switch** (converge-parallel.md Decision 1 last para; Rollout and rollback)
  Decision 1 says cap 1 reproduces today's loop call for call, but the suite dispatch still happens and graders still use the shared result. Rollout even says "the shared suite run stays." The call list, the evidence source and the grading model for the suite criterion all differ at cap 1, so the plan offers no per-project rollback for the riskier half of the change. Fix: either make cap 1 also skip the suite agent (true legacy path), or add a separate key (e.g. `sharedSuite: false`). Then reword the claim and the test-plan item 1 ('cap 1 ... call order equals today's') to match.

- 🟡 **A red suite makes every grader in the chunk investigate the same failure in parallel, which threatens introducedBy attribution** (Decision 2; tests/run.sh; agents/converge.md Procedure step 2 'On fail')
  When the shared suite exits non-zero, all N graders in the chunk see the same failure and each must work out who introduced it. In this repo `tests/run.sh` prints only `tail -1`/`tail -3` per section, so the tail never names the failing scenario. A grader that may not re-run the full suite must run sub-suites itself. N graders then run the same diagnosis concurrently, and all but the first are discarded. If a grader can't find the culprit cheaply, the first one in lane order (A1) is likely to blame its own spec (introducedBy null), sending the fix to the wrong worker. Today the serial grader can re-run anything. Suggest: when any suite exit code is non-zero, grade that round with cap 1, and let graders re-run the failing part (targeted or full) to attribute it.

- 🟡 **Concurrent full-suite runs can still happen whenever a criterion's command differs from the configured one** (Decision 2 'If ... the criterion's command differs at all ... run it yourself'; Decision 3)
  Decision 3 argues that concurrent graders run only targeted commands. But exact-match fallback means a criterion written as `bash tests/run.sh`, `./tests/run.sh`, or `tests/run.sh 2>&1 | tail -5` makes every such grader run the whole suite, now up to 4 at once in one tree. That is slower than serial and is exactly the shared-state collision Decision 3 says is avoided. Either define equivalence (same executable and args, ignoring `bash`/`./` prefixes and output-only pipes) in converge.md, or cover this case in Decision 3 and docs/config.md. A static or spec-lint check that Acceptance uses the configured command verbatim would also help.

- 🟡 **Wave mode: the suite prompt and the grader's HEAD check must use the lane workspace** (execute.js wsRules (279-286), convergePrompt line 336; plan Decision 2, Architecture)
  In wave mode every agent must `cd <workspace> &&` and grade at the workspace HEAD. The plan does not say the `speclane:suite` prompt includes `wsRules(l)`. Its `head` must be `git -C <workspace> rev-parse HEAD`, and the converge.md rule must compare `git -C <workspace> rev-parse HEAD`, not the main tree's. Otherwise every wave-mode grader sees a HEAD mismatch and silently falls back to running the suite, or worse, the suite runs in the main tree. Add this to Decision 2 and add a wave scenario to the test plan: the suite prompt names the workspace, and lanes × graders concurrency is bounded as documented.

- 🟡 **Dropping `{files}` and `when` changes analyze semantics** (Decision 2 'A command using {files} runs with .'; execute.js cmdText (192-196))
  Today graders run analyze on the spec's changed files. Running `commands.analyze` on `.` surfaces pre-existing repo-wide debt as a non-zero exit in every grader prompt, which invites spurious fails. It is also useless as evidence, since a criterion containing concrete paths never matches the configured command exactly. The `{ run, when }` form is also ignored: should the suite agent evaluate `when`? Suggest sharing only commands without `{files}`, and stating how `when` is handled.

- 🟡 **No spec breakdown: the plan cannot be checked as one-commit specs with acceptance criteria** (converge-parallel.md (whole document); Test suite speed placeholder)
  The plan lists files in scope and a test plan but no specs or commits. A natural split: (1) `agents/suite.md`, the converge.md shared-result rule and the static_test agent checks; (2) execute.js SUITE schema, chunked convergeSpecs, prompt block and harness scenarios; (3) the config key in schema, the state script and the single-spec script, docs/config.md, the runbook model table, SKILL §8 and the CHANGELOG. Each needs backtick-checkable acceptance criteria (e.g. specific `node tests/workflow/execute.test.mjs` scenario names, greps for the converge.md rule). Also remove or clearly fence off the empty 'Test suite speed' section before approval.

- 🟡 **Settings pass-through exists in two embedded scripts, not only §4** (skills/execute/SKILL.md lines 74-77 (state script) and 596-599 (single-spec script); docs/config.md line 13)
  Decision 4 names only '§4 settings pass-through'. The `settings.update({k: cfg[k] for k in ('maxParallelLanes', 'worktreeDir') if k in cfg})` line is duplicated in the single-spec script. Both must gain `maxParallelGraders`, or single-spec runs silently use the default 4. The docs/config.md table row on line 13 also needs the key, and SKILL.md line 22 lists the passed keys too.

- 🟡 **Missing validation for bad cap values, and fallback is not user-visible** (Architecture 'Key interfaces'; execute.js line 533 (maxParallelLanes pattern))
  Specify `Number.isInteger(S.maxParallelGraders) && >= 1 ? value : 4`, mirroring maxParallelLanes, plus schema `minimum: 1`. Add a test for 0, '4' and 2.5. When the suite result is missing or mismatched and the round falls back to serial grading, log a line (e.g. `Lane A: shared suite unavailable (<why>); grading one at a time`) so a slow run is explainable in /workflows. Also define partial results: a test run present but analyze missing should fall back per command.

- 🟢 **Decision 1 semantics hold for fail, introducedBy, untestable and cap-hit; a few edge cases need explicit tests** (execute.js convergeSpecs 374-459; plan Test plan)
  Traced the cases. Prompts built at chunk start equal the serial prompts, because `r.commits` and `r.deviations` change only in a fix. Results processed in lane order, `return false` on block or cap hit, and the rebuild from `min(pos(s), pos(resp))` reproduce the serial outcomes, rounds and return shape. Remaining differences: (a) `parallel()` turns a thrown grader into null, which blocks, while serial `await agent()` would propagate the throw, so behaviour differs even at cap 1 if parallel() is used there; (b) changing the cap between a killed run and its resume changes the call sequence, so a positional resume cache will hit identity mismatches and block. Add tests: null or mismatched result mid-chunk before a later fail (block, no fix, later results not written to `r.converge`); untestable then fail in one chunk; cap hit on a chunk member with later results dropped; `introducedBy` pointing into an undispatched later chunk; `r.converge` never written for dropped results.

- 🟢 **Test-suite speed: tests/run.sh runs every section twice** (tests/run.sh lines 6-11)
  Relevant to the user's question about the 7-minute suite. Each section runs once piped to `tail` for display and again to `/dev/null` for the exit code: `python3 -m unittest tests/static_test.py` twice, each `node $f` twice, and `unittest discover -s tests/scripts` twice. Capturing output once (`out=$(cmd 2>&1); rc=$?; echo "$out" | tail -3`) should roughly halve wall-clock, and the scratch-repo script tests are likely the bulk. It also means the suite tail never shows failing test names, which matters for the shared-suite design above.

## Consolidated Action Items

Deduplicated across reviewers; each is addressed in revision 2 (see the plan's "Changes from review").

### 🔴 Critical (Must Address)
- Suite exit codes as an unchecked sonnet self-report (code-quality; architecture raised the same as a warning).
- `maxParallelGraders: 1` is not a true legacy path and the shared suite has no off switch (both reviewers).

### 🟡 Warnings (Should Address)
- Grader fallback to running the full suite can cause concurrent full runs (both).
- Wave mode: suite workspace, nested parallel(), concurrency (both).
- Red shared suite: attribution needs output and serial investigation (both).
- `{files}` / `when` handling in the shared run (both).
- Settings pass-through exists in two scripts; config table, runbook, static tests (both).
- Cap validation and visible fallback logging (code-quality).
- No spec/commit breakdown (code-quality).

### 🟢 Suggestions
- Log dropped grader results (architecture).
- Report a dirty tree from the suite agent (architecture).
- Edge-case tests: identity mid-chunk, cap hit mid-chunk, untestable then fail (code-quality).
- tests/run.sh runs every section twice (code-quality; feeds the separate test-speed PR).

## Open Questions

- (architecture) Does the Workflow runtime support parallel() nested inside parallel() (graders inside wave-mode lanes)? Is there a global agent concurrency cap that lanes × maxParallelGraders would hit?
- (architecture) Should `speclane:suite` follow `graderModel` (or converge's opus pin) rather than `sonnet`, to keep the full-suite evidence cross-model?
- (architecture) With maxParallelGraders: 1, should the shared suite run be skipped too, so the key works as a full kill switch?
- (code-quality) Should `speclane:suite` run on `graderModel`/the opus pin, with output logged to a file graders can read, instead of an uncheckable sonnet self-report?
- (code-quality) Should `maxParallelGraders: 1` also turn off the shared suite (a true legacy path), or should a separate key do that?
- (code-quality) When the shared suite is red, should the round drop to one grader at a time so only the first-in-lane-order grader investigates attribution?
- (code-quality) Should the `{files}`-based analyze command be left out of the shared run, given that running it on `.` changes what is graded?
