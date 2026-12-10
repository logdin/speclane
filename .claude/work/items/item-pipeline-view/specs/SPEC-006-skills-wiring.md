---
id: SPEC-006
title: "Skills: Started trailers, run marker, header; runbook"
priority: P1
lane: D
depends_on: [SPEC-002, SPEC-004, SPEC-005]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

SPEC-001 through SPEC-005 add the pieces: the timeline reader, `--started` on records, the status view with its run marker, and execute's header and lane sections. This spec wires the skills to use them.

- Execute measures each run, writes the marker the status view reads, passes the header, and adds `Started:` to its bookkeeping commit.
- Finalize and lead-mode init pass `--started` to `item_records.py`.

`skills/execute/SKILL.md` is in `highRisk`. Change only what is listed here, and keep every step's order.

**Related**: `skills/execute/SKILL.md` §4 (the `Workflow({ name: 'speclane:execute-lanes' … })` calls, serial and wave) and §7 (`git diff --cached --quiet … || git commit --only -m "chore(specs): {item} status"`); `skills/finalize/SKILL.md` (the `item_records.py … finalize` call); `skills/init/SKILL.md` (lead-mode `handoff-record`).

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | Start time, run marker, `pipelineHeader`, `Started:` on the bookkeeping commit |
| MODIFY | `skills/finalize/SKILL.md` | `--started` on the finalize record |
| MODIFY | `skills/init/SKILL.md` | `--started` on lead-mode `handoff-record` (the time just before the Agent dispatch) |
| MODIFY | `docs/runbook.md` | Status view section: timeline, live progress, `≈`, `Started:` |
| MODIFY | `tests/static_test.py` | Static checks for the wiring |

## Interfaces

```text
execute §4, before each Workflow call (serial run, or each wave):
  START=$(date +%s); written to ${TMPDIR}/speclane-run/{item}.json as {"started": START, "lanes": [<lane letters of this run or wave>]}
  HEADER=$(python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/item_status.py" "{item}" --pipeline-header)
  args.pipelineHeader = HEADER   (left out when empty)
execute §7: the bookkeeping commit adds a second -m "Started: <START of the first run this commit closes>"
            The marker is removed after §7. A skipped commit (nothing staged) keeps the marker's START for the next commit.
finalize:   … item_records.py finalize … --started <epoch taken just before its Workflow call>
init lead:  … item_records.py handoff-record … --started <epoch taken just before the handoff-check Agent call>
```

## Acceptance

### Functional
- [ ] **Execute §4.** `skills/execute/SKILL.md` §4 says, for the serial call and for each wave call, to:
  - record the start time;
  - write the run marker at `${TMPDIR}/speclane-run/{item}.json` with `started` and `lanes`;
  - pass `pipelineHeader` from `item_status.py … --pipeline-header` (left out when empty).

  `git grep -n 'speclane-run/' skills/execute/SKILL.md` and `git grep -n 'pipelineHeader' skills/execute/SKILL.md` both match.
- [ ] **Execute §7.**
  - The bookkeeping commit command carries `-m "Started: …"`.
  - The marker is removed after §7.
  - The text says what happens when no commit is made.

  `git grep -n 'Started:' skills/execute/SKILL.md` matches in §7.
- [ ] **Finalize and init.** Finalize's `item_records.py … finalize` call and init's lead-mode `handoff-record` call both pass `--started`.
- [ ] **Runbook.** `docs/runbook.md` describes, in its status bullet or a short subsection:
  - the timeline and live lane progress;
  - what `≈` means;
  - the `Started:` trailer.
- [ ] **Static tests.** `tests/static_test.py` has a test asserting the four wiring points above. `test_dispatch_names`, `test_status_skill_is_read_only`, `test_v5_invariants_kept` and the execute wave-loop static tests pass without being changed.

### Tests
- [ ] `python3 -m unittest tests/static_test.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
