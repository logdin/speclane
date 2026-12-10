---
id: SPEC-001
title: "item_state.timeline(): phase times, runs and wait split"
priority: P0
lane: A
depends_on: []
status: approved
commits: []
converge: null
rounds: 0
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
