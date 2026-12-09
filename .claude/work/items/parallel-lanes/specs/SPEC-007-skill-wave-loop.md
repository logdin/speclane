---
id: SPEC-007
title: Skill wave loop, merge gating and stop questions
priority: P0
lane: C
depends_on: [SPEC-004, SPEC-006]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

This spec connects the pieces: the state script's `waves` (SPEC-004), the lane helper (SPEC-002), reconcile across lane branches (SPEC-003) and the workflow's wave mode (SPEC-006). It gates `done` on the merge (plan Decision 7). Today §8's converge script (`skills/execute/SKILL.md`, line ~489) marks a spec `done` on any `pass`. In wave mode a lane is finished only when converge passed, `lane merge` returned `ff` or `merge`, and the post-merge check passed or wasn't needed: a fast-forward needs no check, because the tree equals what converge graded. A stop (`conflict`, `dirty-overlap`, `wrong-branch`, a failed check, or an unattributed change found by `lane compare`) ends the run before the next wave. The stopped lane keeps its worktree and branch, its specs stay `committed` with `blocked_reason` set to the result, and a one-line question goes into the item's `questions.md`. Its `Q` number is the highest existing one plus one, as `scripts/item_records.py:239` numbers the finalize question. The open-entry reader (`scripts/item_state.py:227`) matches `^\s*- \[ \] (Q\d+)\b` on any line, indented ones included, so the entry is exactly one line. Serial mode (no `--merged` / `--stopped` arguments) behaves exactly as today.

**Related**: plan Decision 7 (exact question line), Decision 10 (pending unmerged lanes merge before the first wave); `tests/scripts/test_scripts.py` class `ConvergeScript`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | §4 wave loop; §8 script arguments; §7 summary (kept workspaces, recovery commands); description and "one lane at a time" lines |
| MODIFY | `tests/scripts/test_scripts.py` | §8 gating and stop-question cases |
| MODIFY | `tests/static_test.py` | Text checks for the wave loop |
| TEST   | `tests/scripts/test_item_state.py` | Existing — the question must read as an open entry |

## Interfaces

§8 script: `python3 -I - "{workDir}/items/{item}" "{returnFile}" [--merged A,B] [--stopped <lane>:<result>]...`

- With neither argument: unchanged (serial mode).
- With `--merged`: only specs of the listed lanes may become `done`; other lanes' `pass` specs stay `committed` and are listed in a new output key `unmerged`.
- `--stopped X:<result>` (result ∈ `conflict`, `dirty-overlap`, `wrong-branch`, `check-failed`, `ambiguous`): lane X's `committed` specs get `blocked_reason: "<result>"` (status unchanged); unless an open line already contains `Lane X stopped:` and `(execute,`, append to `questions.md` (created if missing):
  `- [ ] Q<n>: Lane X stopped: <result>. Resolve it (see the run summary), tick this entry, then run /speclane:next <item>. (execute, <YYYY-MM-DD>)`
  Every line terminator in the inserted text (whatever `str.splitlines()` splits on) becomes a space.

§4 wave loop, in order: pending unmerged lanes (state script `unmerged`, all pass) → merge, remove, check; then per wave: `lane create` each lane (skip a lane whose setup failed, as a stop) → `Workflow execute-lanes { mode: 'wave', … }` → `lane compare` → for each passing lane in input order: `lane merge`, `lane remove`, check (`commands.test` then `commands.analyze`, whole project) only for `merge` → §6 and §8 with `--merged` / `--stopped` → bookkeeping commit → stop or next wave.

## Acceptance

### Functional
- [ ] **Given** a return where lane A's and lane B's specs all passed and `--merged A --stopped B:conflict`, **Then** A's specs are `done`, B's stay `committed` with `blocked_reason: "conflict"`, and B's specs are in `unmerged`.
- [ ] **Given** the same run, **Then** `questions.md` gains exactly one new line matching `^- \[ \] Q\d+: Lane B stopped: conflict\.` ending `(execute, <today>)`, numbered one above the highest existing `Q`; running the script again with the same arguments adds no second line.
- [ ] **Given** `--stopped "B:conflict x"`, **Then** the inserted entry is still one line.
- [ ] **Given** the result of that run, **When** `scripts/item_state.py <item>` runs, **Then** it reports `waiting-on-human` with `why` naming that `Q` id.
- [ ] **Given** no `--merged` and no `--stopped`, **Then** every existing `ConvergeScript` case passes unchanged.
- [ ] **Given** `skills/execute/SKILL.md`, **Then** §4 says a stop keeps the lane's worktree and branch and starts no later wave, the check runs only after a real merge commit (not a fast-forward), and a failed check prints `git revert -m 1 <merge sha>` without running it; §7's summary lists kept workspaces with their recovery commands; and the skill never passes `resumeFromRunId`.

### Tests
- [ ] `python3 -m unittest discover -s tests/scripts` exits 0
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Quality
- [ ] `bash tests/run.sh` prints `ALL PASS`

### Converge Checklist
