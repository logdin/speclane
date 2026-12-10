---
id: SPEC-001
title: "item_state.timeline(): phase times, runs and wait split"
priority: P0
lane: A
depends_on: []
status: done
commits: [f7905749872709cda71c818d26ee3ea5417d457e, 0ced62e, d8d51c1ec2a651b978ea7305aa59c4b38c59cd96]
converge: pass
rounds: 2
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`scripts/item_state.py` works out an item's phase and state, but not when anything happened. This spec adds `timeline()`, a read-only function that returns data only (no glyphs, no wording; rendering is SPEC-003), and an opt-in `--timeline` flag. Times are git **author** times (`%at`, which survive rebase), read from a given ref. The rules are simple and look forward: no spec checks are re-run against old commits (plan Decision 2).

A `Started: <epoch>` commit trailer marks one **run**: from `Started` to that commit's author time. SPEC-002 and SPEC-006 write it; this spec only reads it.

**Related**: `scripts/item_state.py` `reconcile()` (row shape, `out['specs']` around line 826), `elsewhere()` (reads another branch with `git` from the repo root), and the `flows.json` `actors` and `leadable` keys.

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `timeline()`, `--timeline` flag, `rounds` in `out['specs']`, docstring usage |
| CREATE | `tests/scripts/test_item_timeline.py` | Scratch-repo tests for every rule below |
| TEST   | `tests/scripts/test_item_state.py` | Existing. Breaks if reconcile output or plain CLI output changes |

## Interfaces

```python
def timeline(root: str, ref: str, item_rel: str, row: dict, now: int | None) -> dict:
    """row = a reconcile() result for the copy at `ref`; item_rel = the item folder relative to root.
    Never raises: any exception returns {"error": "<one line>"}."""

# return value
{"phases": [Phase, ...], "now": now, "total": {"duration": int, "agent": int | None, "wait": int | None}}  # "total" only when now is not None
Phase = {"phase": str,                 # "plan" (pre-item, Decision 2) or a flows.json phase, in flow order
         "actor": "human" | "agent" | "lead",
         "state": "done" | "current" | "pending" | "waived" | "dropped",
         "start": int | None, "end": int | None,   # epoch seconds (author time); None where unknown
         "duration": int | None, "agent": int | None, "wait": int | None,
         "commit": str | None,         # short sha of the commit that set `end`
         "runs": int,                  # Started: trailers counted in this phase
         "estimate": bool,
         "execute": {"lanes": {"A": {"done": int, "total": int}}, "specs": {"done": int, "total": int},
                     "converge_rounds_min": int}}   # execute phase only
```

CLI: `python3 -I scripts/item_state.py <item> --timeline` prints the usual single-item JSON plus `"timeline": timeline(root, "HEAD", <item rel>, out, int(time.time()))`. Without the flag, and for `--all` / `--inbox`, nothing is computed and the output is unchanged. `out['specs'][id]` gains `rounds` (int, default 0).

## Acceptance

### Functional
- [ ] **Phase ends.**
  - **Given** a scratch repo whose legacy item went: plan file commit → drafts commit → approval commit → two `Spec:` trailer commits → a commit setting both specs `status: done` → a commit adding `reports/validation-*.md`,
  - **When** `timeline()` runs at `HEAD`,
  - **Then**:
    - the phases are `plan, spec, approve, execute, finalize`, all `done`;
    - each `end` equals the author time of, in order: the drafts commit; the approval commit; the last commit setting `status: done`; the validation-report commit;
    - `plan.start` is the plan file's first commit;
    - each later `start` equals the previous phase's `end`.
- [ ] **Record phases.**
  - **Given** a typed item whose `phases/intake.md` was committed,
  - **Then** intake's `end` is that commit's time.
  - **Given** that record was then deleted (`redo`),
  - **Then** intake is `pending`, with `end: null`.
- [ ] **Approve capped at the execute start.**
  - **Given** approvals that are first committed in the same commit as execute's bookkeeping, and that commit carries `Started: S`,
  - **Then** `approve.end == S` and `execute.start == S`.
  - **Given** no `Started:` but an earlier `Spec:` trailer commit,
  - **Then** approve ends at that commit's time, with `estimate: true`.
- [ ] **Runs and wait split.**
  - **Given** an agent phase spanning 3600 s that contains two `Started:` runs of 600 s and 900 s,
  - **Then** its `agent` is 1500, `wait` is 2100 and `runs` is 2.
  - **Given** a human phase,
  - **Then** its `wait == duration` and `agent == 0`.
  - **Given** an agent phase with no runs,
  - **Then** its `agent` and `wait` are `null`.
  - **Given** a lead phase (lead mode on, phase leadable),
  - **Then** its actor is `lead` and it splits like an agent phase.
- [ ] **Current, pending, waived and dropped phases.**
  - The current phase's `end` is `now`, or `null` when `now` is `None`, and it has `estimate: true`.
  - Later phases are `pending`, with `start`, `end` and `duration` all `null`.
  - Waived phases have `state: "waived"` and carry no times.
  - A dropped item's phases after the last done one are `dropped`.
  - An `end` earlier than its `start` is clamped to `start`, with `estimate: true`.
- [ ] **Execute detail and errors.**
  - The execute phase carries per-lane and total done/total counts, plus `converge_rounds_min` (the sum of spec `rounds`).
  - A broken history, simulated with an unknown ref, returns `{"error": …}`. Through `--timeline`, the exit code and every other output key are then unchanged.
- [ ] **No cost without the flag.** Plain `item_state.py <item>`, `--all` and `--inbox` print no `timeline` key. A test asserts this.

### Tests
- [ ] `python3 -m unittest tests/scripts/test_item_timeline.py tests/scripts/test_item_state.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
<!-- converge 2026-12-09, round 2 -->
- [x] PASS: Phase ends: legacy item phases are plan/spec/approve/execute/finalize all done; each end equals the author time of the right commit; plan.start is the plan file's first commit; each later start equals the previous phase's end (test_legacy_item_end_to_end (lines 74-99 of test_item_timeline.py) passes; code at item_state.py:1266-1331 (end_spec, end_approve, end_execute, end_record) and lines 1375-1425 (phase assembly) implement the rules; test asserts phases, ends, starts chain correctly)
- [x] PASS: Record phases: intake.end is commit time; after redo (delete), intake is pending with end null (test_record_phase_end_and_redo (lines 101-115 of test_item_timeline.py) passes; code at item_state.py:1356-1360 converts current record phase to pending when file was added then deleted; deviation notes pending (not current) which matches the spec text)
- [x] PASS: Approve capped at execute start: approvals in bookkeeping commit end at Started epoch; no Started but earlier Spec commit ends as estimate (test_approvals_in_the_bookkeeping_commit_end_at_started (line 126) and test_no_started_ends_at_the_first_spec_commit_as_an_estimate (line 134) both pass; code at item_state.py:1272-1293 (end_approve) implements the cap logic with Started runs and Spec commit fallback)
- [x] PASS: Runs and wait split: agent phase with 2 runs has agent=1500, wait=2100, runs=2; human phase has wait==duration, agent==0; agent phase with no runs has agent and wait null; lead phase splits like agent (test_agent_phase_runs_and_wait_split (line 142) verifies (1500, 2100, 2) and human (0, 600); test_legacy_item_end_to_end line 98 verifies no-runs (None, None, 0); test_lead_phase_splits_like_an_agent_phase (line 162) verifies lead actor and split; code at item_state.py:1401-1412)
- [x] PASS: Current/pending/waived/dropped phases: current end is now or null; pending has null start/end/duration; waived has no times; dropped items have dropped state; end before start is clamped (test_current_and_pending (line 183), test_waived (line 193), test_dropped (line 201), test_end_before_start_is_clamped (line 210) all pass; code at item_state.py:1333-1363 (state_of logic) and 1397-1399 (clamping))
- [x] PASS: Execute detail and errors: execute phase has per-lane and total counts plus converge_rounds_min; unknown ref returns {error}; through --timeline exit code and other keys unchanged (test_agent_phase_runs_and_wait_split line 153 verifies execute detail; test_unknown_ref_is_an_error_not_an_exception (line 218) and test_broken_history_through_the_cli_changes_nothing_else (line 234) both pass; code at item_state.py:1413-1420 and 1222-1225)
- [x] PASS: No cost without the flag: plain item_state.py, --all and --inbox print no timeline key; a test asserts this (test_timeline_only_with_the_flag (line 249) passes; CLI code at item_state.py:1437-1467 only computes timeline when --timeline flag is present)
- [x] PASS: python3 -m unittest tests/scripts/test_item_timeline.py tests/scripts/test_item_state.py (Ran 96 tests in 68s, all OK (run with and without PYTHONPATH, both pass thanks to sys.path.insert in d8d51c1))
- [x] PASS: tests/run.sh (370 tests OK; 75 workflow tests passed; examples all pass; ALL PASS)
- [x] PASS: claude plugin validate . (Validation passed with warnings (missing author and icon only, no errors))
