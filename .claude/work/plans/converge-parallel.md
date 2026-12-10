# Implementation Plan: Faster converge for long serial lanes (one shared suite run per round, parallel graders)

> **Goal**: `/speclane:execute`'s converge step takes minutes, not hours, on a long lane, with the same grading, fix-round semantics, failure attribution and return shape.
> **Status**: Revision 2, approved by you on 2026-12-09 with the three points under "Needs your decision". Revision 1 went through `/speclane:review-plan` (architecture and code-quality, both APPROVE_WITH_CHANGES; code-quality raised 2 critical findings; report in `.claude/work/reviews/converge-parallel-review.md`). Revision 2 takes in both criticals and every warning; see "Changes from review".
> **Created**: 2026-12-09
> **Type**: `chore` (performance; the workflow's input gains one optional setting, its return contract is unchanged)
> **Base**: `origin/main` at b04d310 (merge of logdin/speclane#20)
> **Source**: the adr-0005-bridge run of 2026-12-09 (one lane, 13 specs)
> **Delivery**: implemented directly in this branch as three commits (see "Commit breakdown") and one PR, not through `/speclane:init`, because the brief asks for a PR with tests, a CHANGELOG entry and a wall-clock estimate.

---

## Needs your decision when you approve

1. **Default grader concurrency is 4** (`maxParallelGraders`, a new optional config key). `1` is a full kill switch: today's loop, call for call, with no suite agent. A higher default is faster on a 13-spec lane (see the estimate) but runs more opus graders at once. The Workflow runtime caps any run at 12 concurrent agents, which also bounds wave mode (lanes × graders).
2. **The suite runs on the grader model, and its evidence is a log file, not a report.** A new read-only agent, `speclane:suite`, pinned to `claude-opus-4-6` like converge (`graderModel` overrides both), runs each shared command once per round with its output sent to a log outside the repo. The **shell** appends the exit marker (`SPECLANE_EXIT=<n>`), not the model. Graders `Read`/`Grep` that log themselves and cite it. Full-suite evidence stays cross-model and machine-written.
3. **Test-suite speed is a separate PR** (findings below). This PR only changes converge.

---

## Problem Statement

### Current State

`convergeSpecs` in `workflows/execute.js` (lines 374-459) grades a lane's specs one at a time: `queue.shift()`, one `speclane:converge` agent, then the next. Each grader runs the project's full test and analyze commands itself, because `agents/converge.md` tells it to run every backtick command in `## Acceptance`, and nearly every spec lists `commands.test`.

In the adr-0005-bridge run, the lane worker wrote 13 specs in about 45 minutes (16:13-16:58). Converge then took 16:58-19:02: 13 graders at 7-16 minutes each, about 2 hours and roughly 70% of the run. In this repo `tests/run.sh` takes 6-8 minutes (see "Test suite speed"), so most of each grader's time was the same suite at the same HEAD, run 13 times.

### Desired State

- The full test and analyze commands run **once per converge round** per lane, at that round's HEAD, and every grader in the round reads the same log.
- Graders in a green round run **in parallel**, at most `maxParallelGraders` at a time, and run only targeted commands themselves.
- Every observable outcome matches the serial loop: the same fix worker gets the same findings, rounds count the same, `introducedBy` routes the same, a spec blocks at the same round, and `{ converge, blocked, notRun, untestable, ... }` has the same shape.

## Design Decisions

### Decision 1: Grade in ordered chunks, act on the first failure in lane order

When a round is **shared** (Decision 3), the queue is cut into chunks of `maxParallelGraders` in lane order. A chunk's graders run through `parallel()` at the same HEAD. Results are processed **in lane order with today's per-result code**:

- `pass` / `untestable`: recorded, as now.
- no result (dead or thrown grader: `parallel()` gives `null`) or a wrong `specId`: block, `return false`, as now. Later results in the chunk are dropped and not written to `r.converge`.
- `fail` or out-of-scope: fix round exactly as now (responsible spec from `introducedBy`, round count, cap 3, fix worker). After the fix, the queue is rebuilt from `min(pos(graded), pos(responsible))` as now. **Every later result in the chunk is dropped** (graded at a HEAD the fix has moved), with one log line each: `A4 converge result dropped: graded before the A2 fix`. Later chunks are never dispatched.

Prompts built at chunk start are the prompts the serial loop would build, because `r.commits` and `r.deviations` change only in a fix. The only extra work is graders for specs after the first failure in a chunk, whose results the serial loop would never have produced at that HEAD.

Rejected: a sliding pool (start the next grader as soon as one finishes). A failure can then arrive out of lane order, and keeping serial semantics needs a reorder buffer for a small gain.

### Decision 2: The shared suite run

Before the first chunk of a round (the first chunk of a `convergeSpecs` call, and the first after each fix), the workflow dispatches `speclane:suite` once (label `suite:<lane>:<n>`, the lane's progress group, effort `low`, `graderModel` when set). It runs:

- **Shared commands**: `commands.test` and `commands.analyze`, **each only if its `run` has no `{files}`**. A `{files}` command depends on which files a spec changed, so graders keep running it themselves, as today. A `{ run, when }` command is passed with its condition; the agent reports `skipped: true` when the condition doesn't hold, and graders treat a skipped command as not shared.
- For each one: `cd <workspace or root> && <cmd> > <log> 2>&1; echo "SPECLANE_EXIT=$?" >> <log>`, with `<log>` = `${TMPDIR:-/tmp}/speclane-suite/<item>/<lane>-<head12>-<kind>.log` (outside the repo, so the run writes nothing to the tree).
- First, `git -C <ws> rev-parse HEAD` and `git -C <ws> status --porcelain --untracked-files=no`.

It returns:

```json
{ "head": "<full sha>", "dirty": false,
  "runs": [ { "kind": "test", "command": "tests/run.sh", "log": "/abs/path.log", "exitCode": 0, "skipped": false } ] }
```

The workflow only reads `head`, `dirty`, `exitCode`, `skipped` and `log` to choose the round's mode (Decision 3). Graders never trust `exitCode`: they read the log's last line themselves.

In wave mode the suite prompt carries `wsRules(l)`, like every other lane prompt, and `head`/`dirty` come from the workspace.

### Decision 3: Three round modes

| Suite result | Round mode | Graders |
|---|---|---|
| `maxParallelGraders` is 1, or no shared command is configured | **legacy** (no suite agent) | One at a time, prompt unchanged from today. The serial loop, call for call. |
| Missing, invalid, `head` empty, or `dirty: true` | **legacy**, plus one log line: `Lane A: shared suite unavailable (<why>); grading one at a time` | As above. A worker that stopped mid-lane leaves its edits in the tree; a dirty tree is never shared. |
| Every shared command is `exitCode: 0` or `skipped` | **shared** | Chunks of `maxParallelGraders`. Never run a shared command themselves. |
| Any shared command is non-zero | **shared-red** | One at a time, given the logs. May run anything narrower to attribute the failure (one test file or module), and the full command too if the log doesn't name the failing test. The first in lane order finds the culprit, as the serial loop does today. |

A missing suite result costs speed, never a check.

### Decision 4: The grader rule (`agents/converge.md`)

When the prompt gives a shared-suite block:

1. Check `git rev-parse HEAD` (workspace form in wave mode) equals the given `head`. If it doesn't, mark each criterion that needs a shared command `untestable` with `ref` `shared suite at <head7>, HEAD is <x7>`, and say so. This can't happen in a normal run (graders are read-only, nothing else writes during converge), so it signals an outside change for the user.
2. A criterion's command **matches** a shared command when they're equal after stripping a leading `./`, a leading `bash `/`sh `, trailing redirections (`2>&1`, `>/dev/null`) and trailing output-only pipes (`| tail …`, `| head …`, `| grep -c …` only when the criterion checks the count). A match is graded from the log: `Read` the log, the last line `SPECLANE_EXIT=<n>` decides the exit code, and the output decides the rest. `ref`: `suite log <basename>: SPECLANE_EXIT=0`.
3. In a **shared** (green, parallel) round, never run a shared command yourself. Anything that doesn't match (different arguments, a subset, a single test file) is a targeted command: run it as today.
4. In a **shared-red** round, follow the table above.

Without the block, the rules are exactly today's.

### Decision 5: Can concurrent graders collide?

Graders are read-only (`agents/converge.md` Rules). In a shared round they only run targeted commands. In this repo those are safe: `tests/workflow` is in-memory, `tests/static_test.py` only reads, `tests/scripts` builds each scratch repo in its own `tempfile` directory. A project whose targeted tests share on-disk state (a build dir, a dev database) sets `maxParallelGraders: 1`; `docs/config.md` says so, and says wave mode multiplies concurrency up to the runtime cap of 12.

### Decision 6: Settings and validation

`maxParallelGraders` (integer ≥ 1). The state script **and** the single-spec script pass it only when set (both `settings.update` tuples). The workflow uses `Number.isInteger(v) && v >= 1 ? v : 4`, as `maxParallelLanes` does. The schema has `minimum: 1`.

### Decision 7: Scope

In:
- `workflows/execute.js`: header and args comment, `SUITE` schema, suite prompt, round modes, chunked `convergeSpecs`, grader prompt block.
- `agents/converge.md`: the shared-suite rule. New `agents/suite.md`.
- `skills/execute/SKILL.md`: line 22 key list, both settings tuples, §8 description.
- `schema/speclane.schema.json`, `docs/config.md` (key table and section), `docs/runbook.md` (model table, progress-group paragraph).
- `tests/workflow/execute.test.mjs`, `tests/static_test.py` (agent pin and dispatch-name checks), `tests/scripts` (settings pass-through for both scripts).
- `CHANGELOG.md`.

Out: fix-round semantics, batching several fixes in one round, the return shape, `tests/run.sh` (separate PR).

**Coordination with item-pipeline-view** (branch `claude/item-pipeline-view`, which lands after this one and edits the same files): every converge-side agent (suite, graders, fix workers) takes `opts.phase` from one helper, `convergePhase(l)` (for now `lanePhase(l)`). `lanePhase` and its 60-character cut stay unchanged. The runbook's progress-group paragraph stays a single paragraph.

## Commit breakdown

1. **`feat(agents): speclane:suite agent and the converge shared-suite rule`**: `agents/suite.md`, `agents/converge.md`, `tests/static_test.py`. Acceptance: `python3 -m unittest tests/static_test.py` passes. `grep -n 'SPECLANE_EXIT' agents/suite.md agents/converge.md` hits both. `agents/suite.md` frontmatter has `model: claude-opus-4-6` and `tools: Bash`.
2. **`feat(execute): one shared suite run per converge round, parallel graders`**: `workflows/execute.js`, `tests/workflow/execute.test.mjs`. Acceptance: `node tests/workflow/execute.test.mjs` passes, with the scenarios below by name.
3. **`feat(config): maxParallelGraders`**: schema, both SKILL.md settings tuples, line 22, §8, `docs/config.md`, `docs/runbook.md`, `tests/scripts`, `CHANGELOG.md`. Acceptance: `tests/run.sh` prints `ALL PASS`; `claude plugin validate .` passes; `python3 tests/check_examples.py` passes.

## Test plan (`tests/workflow/execute.test.mjs`)

1. **legacy/1**: cap 1 → no `suite:*` call; labels and prompts equal the current serial run's (pinned by an existing scenario's label list).
2. **legacy/2**: no test or analyze command, or only `{files}` ones → no suite call, serial.
3. **shared/1 concurrency**: 6 committed specs, cap unset → graders overlap and `maxActive` is 4; cap 2 → 2.
4. **shared/2 ordering**: exactly one suite call per round; it ends before any grader of that round starts.
5. **shared/3 prompt**: each grader prompt has `head`, each log path and the never-run rule. In wave mode the suite prompt carries the workspace `cd` and `git -C`.
6. **shared/4 first failure wins**: A2 and A4 fail in one chunk → one fix, for A2. A4's result is dropped and logged and not in `r.converge`. A new suite run happens, then re-grading from A2.
7. **shared/5 introducedBy**: A1's failure introduced by A3 in the same chunk → fix to A3, round on A3, re-grade from A1.
8. **shared/6 no later chunk**: 6 specs, cap 2, A1 fails → A3-A6 never graded before the fix.
9. **shared/7 cap hit mid-chunk**: blocked as serial; later results dropped; `notRun` as serial.
10. **shared/8 identity**: a null or mismatched result mid-chunk before a later fail → blocked, no fix.
11. **shared/9 untestable then fail** in one chunk → untestable recorded, fix for the failing spec.
12. **fallback/1**: suite null / `dirty: true` / empty `head` → serial, no shared block in prompts, one log line with the reason.
13. **red/1**: a shared exit code is non-zero → graders one at a time with the shared block and the red-round rule.
14. **cap validation**: 0, `'4'`, 2.5 → default 4.
15. Every existing scenario passes. Label-list assertions that now include `suite:*` calls are updated, not weakened.

`tests/scripts`: both the state script's and the single-spec script's `settings` carry `maxParallelGraders` only when the config sets it.

## Wall-clock estimate (13-spec lane, adr-0005-bridge numbers)

Per grader in the old run: 7-16 min, of which ~7 min was this repo's suite. A grader that reads a log instead takes ~1-9 min.

| | Before | After, cap 4 (default) | After, cap 12 |
|---|---|---|---|
| Suite runs per clean round | 13 × ~7 min, inside graders | 1 × ~7 min | 1 × ~7 min |
| Grading | 13 graders in series | ⌈13/4⌉ = 4 chunks × slowest (~6-9 min) | 2 chunks × slowest (~9 min) |
| **Converge, no fix rounds** | **~124 min** | **~30-45 min** | **~25 min** |
| Whole run (worker ~45 min) | ~170 min | ~75-90 min | ~70 min |

A fix round adds one suite run plus a chunked re-grade from the failing spec on. Before, it was a serial re-grade with a suite run per spec. A red round grades serially, as today, but without repeating the suite. The test-suite PR would cut the ~7 minutes per suite run further.

## Test suite speed (separate PR; findings only)

Profiled on 2026-12-09 at b04d310 (14-core Mac):

| Section | Tests | Time |
|---|---|---|
| `tests/static_test.py` | 18 | 0.1 s |
| `tests/workflow/*.test.mjs` | 50 | < 1 s |
| `tests/scripts` (scratch git repos) | 267 | 203 s quiet, 374 s under load |
| `tests/check_examples.py` | 4 | < 1 s |
| **`tests/run.sh`, whole** | | **703 s (11.7 min)**; user 298 s + **sys 224 s** |

Findings:

1. **`run.sh` runs every section twice**: once piped to `tail` for display, again to `/dev/null` for the exit code. The script suite is ~99% of the time, so this alone doubles the run. Capturing once (`out=$(… 2>&1); rc=$?; printf '%s\n' "$out" | tail -3`) halves it, and also lets the tail show failing test names on a red run.
2. **Everything runs on one core.** The 6 script-test modules (and their classes) are independent: each test builds its own `tempfile` repo. Sharding by module or class across processes (a ~20-line runner, stdlib only) should bring 203 s down to roughly the slowest shard (`test_item_records.Finalize` 30 s, or a module, ~60-80 s).
3. **Process spawning dominates.** sys time is 43% of CPU: each test spawns many `git` processes plus a `python3 -I` per embedded script. The slowest classes (`Finalize`, `LeadApprove`, `HandApprovalRun`, `LeadCommands`, `HandoffRecord`) build a full typed item repo in `setUp` for each test (2.5-6 s per test). Building it once per class in `setUpClass` and copying the directory per test (`shutil.copytree`, no git calls) would cut those classes several-fold.
4. Cheap extras: `GIT_CONFIG_NOSYSTEM=1`, `-c gc.auto=0 -c maintenance.auto=false` in the test `sh()` helper.

Expected: 11.7 min → about 3.5 min with (1), about 1-1.5 min with (1)+(2), under a minute with (3). With a ~1-minute suite, the shared suite run in this plan stops mattering much in this repo, but it still matters for projects with slow suites, so both changes stand.

## Changes from review (revision 1 → 2)

- **Critical, sonnet self-report**: the suite agent is pinned to the grader model, and the evidence is a log with a shell-written exit marker that graders read themselves (Decision 2, Decision 4).
- **Critical, cap 1 isn't legacy**: cap 1 is now a full kill switch with no suite agent (Decision 3); test legacy/1 pins it.
- **Red suite and attribution**: shared-red rounds grade one at a time and may diagnose (Decision 3).
- **Command spelling causes concurrent full runs**: an explicit match rule, and no shared command is ever run in a green round (Decision 4).
- **Wave mode**: suite prompt carries `wsRules`, `head` from the workspace; nested `parallel()` is plain promise nesting, and the runtime's 12-agent cap bounds lanes × graders (Decisions 2, 5).
- **`{files}` / `when`**: `{files}` commands aren't shared; `when` is evaluated by the agent and reported as `skipped` (Decision 2).
- **Dirty tree**: `dirty: true` means legacy for that round (Decision 3).
- **Scope**: both settings tuples, line 22, config table, runbook, static tests (Decision 7).
- **Validation and visibility**: cap validation; log lines for fallback and dropped results (Decisions 1, 3, 6).
- **Spec breakdown**: three commits with checkable acceptance.
- **Edge-case tests**: identity mid-chunk, cap hit mid-chunk, untestable then fail (tests 9-11).

## Rollout and rollback

Ships under Unreleased. `maxParallelGraders: 1` in `.claude/speclane.json` restores today's converge exactly for one project, with no downgrade. Full rollback: revert the merge commit.

## Success Criteria

- `tests/run.sh` passes; the scenarios above pass by name.
- The PR description carries the before/after estimate and the rollback path.
