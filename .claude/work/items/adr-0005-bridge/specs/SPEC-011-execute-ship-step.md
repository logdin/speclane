---
id: SPEC-011
title: /speclane:execute: one non-fatal ship step at the end
priority: P1
lane: A
depends_on: [SPEC-007]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 4 runs the shipper at the end of `/speclane:execute`. `skills/execute/SKILL.md` is in `highRisk` (`.claude/speclane.json`), so this spec is only that one paragraph. It sits at the very end of the run, after the run summary has been printed:

```bash
python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/board_ship.py"
```

**Wording.** The paragraph says the step is non-fatal, prints nothing unless the output has a `warning`, never changes the run's result, and is skipped on `--dry-run`. It must not touch the state script, the lane helper (`LANEEOF`) or any `PYEOF` heredoc. `scripts/item_state.py` runs the **first** `PYEOF` heredoc in this file, so no new heredoc is added.

**Related**: `skills/execute/SKILL.md` (summary section); `tests/static_test.py`; `tests/scripts/test_scripts.py` (loads the embedded scripts by name)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | One paragraph at the end of the run |
| MODIFY | `tests/static_test.py` | Assertion below |
| TEST   | `tests/workflow/execute.test.mjs` | Workflow harness unchanged |

## Acceptance

### Functional
- [ ] `git diff origin/main -- skills/execute/SKILL.md` adds lines only, and none is inside a heredoc. Every added line is in one contiguous block that contains `board_ship.py`, `non-fatal` and `--dry-run`.
- [ ] The count of `<<'PYEOF'` and `<<'LANEEOF'` in `skills/execute/SKILL.md` is the same as on `origin/main`.
- [ ] A static test asserts that `board_ship.py` appears exactly once in `skills/execute/SKILL.md`, after the last `<<'PYEOF'` heredoc.
- [ ] `node tests/workflow/execute.test.mjs` passes.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
