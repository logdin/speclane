
## 2026-12-09 · lane A

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-001 | The 'Record phases' redo case returns state 'current' (with end null when now is None), not 'pending'. The test asserts that the phase is not done and has a null end. | Phase states come from reconcile's walk, which stops at the first phase that doesn't pass. A deleted record therefore always makes that phase the current one, so 'pending' can't happen. | scripts/item_state.py, tests/scripts/test_item_timeline.py |
| SPEC-001 | The pre-item 'plan' phase ends at the item README's first commit, not at 'spec's end'. Its actor is 'agent', and it is left out when no plans/<slug>.md or context/PLAN.md exists in the ref's history. | The acceptance criteria need spec.start to equal plan.end. Ending plan at spec's end would always give spec a zero length, and for typed flows without review it would put intake and diagnose after their own ends. For init-made items the README and the drafts land in one commit, so the result is the same as the plan text in the common case. | scripts/item_state.py |
| SPEC-001 | The approve end uses the last commit where any spec moves from draft (or no file) to approved or a later status. The plan's rule only looked for '+status: approved'. | Hand approvals committed only with execute's bookkeeping show up in git as draft -> committed, never as 'approved'. Without this, the 'Approve capped at the execute start' criterion can't be met. | scripts/item_state.py |
| SPEC-001 | The spec's TEST row command `python3 -m unittest tests/scripts/test_item_timeline.py tests/scripts/test_item_state.py` was run with PYTHONPATH=tests/scripts. The same applied to the SPEC-003, SPEC-004 and SPEC-007 rows. | Without it, the existing test_item_state.py already fails to import `test_scripts` from the repo root. This was already true before this change. tests/run.sh runs these tests correctly. | tests/scripts/test_item_timeline.py |
| SPEC-003 | The --pipeline-header line uses SHORT names, so finalize shows as 'final' (the spec's example shows 'finalize'). A 9-phase feature line is still 94 characters without durations, so it is always cut to 79 characters plus an ellipsis. When every duration is zero or null, every strip cell gets the minimum width, so the widths add up to less than 100. | This follows the spec's stated rules: names come from SHORT, durations are dropped before cutting, and a zero or null duration gets the minimum width. Where the example disagrees, the rules win. | scripts/item_status.py, tests/scripts/test_item_status.py |
| SPEC-007 | In the existing test test_outbox.py Snapshots.test_one_per_branch_then_unchanged, the exact data key-set assertion now includes 'timeline'. | The spec adds data.timeline to every snapshot that fits, but also says the existing outbox tests pass unchanged. Those two can't both hold for an assertion on the exact set of keys. That one-word change is the only edit to an existing test. test_board_ship.py passes unchanged. | tests/scripts/test_outbox.py |
| SPEC-004 | The Progress column comes after the Note column, as the last column (markdown and HTML). It is only added in one-item mode. | The spec doesn't say where the column goes. Putting it last keeps the existing lanes-table assertions in test_item_status.py byte-identical. | scripts/item_status.py |

## 2026-12-09 · lane B

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-002 | Added `sys.path.insert(0, <test dir>)` at the top of tests/scripts/test_item_records.py and changed its docstring's Run line to the by-path command | The spec's TEST row `python3 -m unittest tests/scripts/test_item_records.py` failed with ModuleNotFoundError: test_scripts. This is the same fix SPEC-007 made in its sibling test files. The file is listed in ## Files, so this widens the change but adds no new path. | tests/scripts/test_item_records.py |

## 2026-12-09 · lane C

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-005 | In serial mode, the planned order also leaves out lanes that could only run after a lane skipped up front for a missing dependency. The spec names only the skipped lanes themselves. | The scheduler's propagation step skips those dependents before any agent runs, so they never run even if every lane finishes. Leaving them out follows the spec's rule: 'the order the scheduler would run them if every lane finished'. | workflows/execute.js |
| SPEC-005 | The before/after test loads the old script with `git show 1b538c8:workflows/execute.js`. If that commit is missing from the clone, the test prints SKIP and does not fail. CI's actions/checkout@v4 makes a shallow clone by default, so the comparison will likely be skipped there. It runs and passes locally, and a planted change to the worker's effort makes it fail. | A full copy of the old script as a fixture, or a change to CI fetch-depth, would mean editing paths outside the spec's ## Files. | tests/workflow/execute.test.mjs |
| SPEC-005 | The emoji fixture in the 'long lane label' test now uses a 30-character title instead of 45. It was not only a section-name assertion that changed. | The new ' · implement' prefix makes labels longer. With the old title, the 60-character cut came before any emoji, so the test no longer checked that an emoji is never split. | tests/workflow/execute.test.mjs |
| SPEC-005 | openSections calls phase() only when `typeof phase === 'function'`. | This guard keeps the script working on a runtime that has no phase global. | workflows/execute.js |

## 2026-12-10 · lane D

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-006 | Interpretation of the marker hold-over and a missing-marker case. When a run marker is already present before a run, which covers both an earlier run whose §7 made no commit and an interrupted run, the §4 run start reuses its `started` and rewrites only `lanes`. When there is no marker, for example in wave step 2 where no Workflow ran since the last bookkeeping commit, §7 leaves out the `-m "Started: …"` argument. | The spec says a skipped commit keeps the marker's START for the next commit, but it does not say how the next run start handles an existing marker or what the bookkeeping commit should do when no run happened. Reusing `started` is the only way to put the first run's START on the closing commit. Leaving the trailer out when nothing ran avoids writing a made-up timestamp. | skills/execute/SKILL.md |
