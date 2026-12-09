---
id: SPEC-016
title: Deferred status docs and skill text
priority: P1
lane: D
depends_on: [SPEC-015]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

The last spec documents `deferred` and fences it off from the lead: init's lead section and `/speclane:next` each carry an exact sentence forbidding `defer`/`undefer` (plan Decision 18). A docs-and-text sweep over 6 files, which exceeds the usual file count on purpose (plan "Size" note). `CHANGELOG.md` `## Unreleased` gains the status and both commands (no version bump).

**Related**: `docs/runbook.md` "State"; SPEC-011's runbook "Lead mode" section

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/next/SKILL.md` | Exact sentence; §4 report names deferred specs |
| MODIFY | `skills/init/SKILL.md` | Exact sentence in the lead-mode section |
| MODIFY | `skills/init/spec-template.md` | `status:` comment lists `deferred` |
| MODIFY | `docs/runbook.md` | State table and "Deferring a spec" section |
| MODIFY | `CHANGELOG.md` | `## Unreleased` entries |
| MODIFY | `tests/static_test.py` | Exact-sentence tests |

## Acceptance

### Functional
- [ ] `skills/init/spec-template.md`'s `status:` comment lists `deferred` as yours, via `item_records.py defer`.
- [ ] `docs/runbook.md` lists `deferred` in its State statuses and has a `## Deferring a spec` (or `### Deferring a spec`) section covering: the `defer`/`undefer` commands with `--by human`; which specs can be deferred (draft or approved, no trailer commit, no lane branch, no `specShape` type); don't defer while execute runs on that tree; undefer refused after finalize passed; what execute, `item_state` and finalize do with a deferred spec; the migration (`item_records.py defer .claude/work/items/parallel-lanes SPEC-009 --by human --reason "outbox writer not built (ADR-0005)"`); the rollback (undefer first).
- [ ] Static tests: `skills/next/SKILL.md` and the lead-mode section of `skills/init/SKILL.md` each contain the exact sentence "Never run `item_records.py defer` or `undefer`: deferring a spec is yours."
- [ ] `/speclane:next`'s §4 report text names deferred specs.
- [ ] `CHANGELOG.md` `## Unreleased` lists the `deferred` status, `defer` and `undefer`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
