---
id: SPEC-006
title: Hand-off record command
priority: P0
lane: A
depends_on: [SPEC-005]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

In lead mode the lead may edit its drafts and re-run the hand-off check, so the report must bind to content (plan Decision 9): `handoff-record` is the only writer of `reports/handoff-check.md` in lead mode. It writes init's step 5 format plus `**Round**` and a `**Checked**` hash for every draft, and commits the report with the drafts. SPEC-004's `handoff()` reads this format. `reopen --lead` was dropped (plan revision 6): no `reopen` command exists.

**Related**: the report format in `skills/init/SKILL.md` step 5; `scripts/item_records.py` `commit_writes()`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | `handoff-record`, docstring |
| MODIFY | `tests/scripts/test_item_records.py` | Command cases |

## Interfaces

```
item_records.py handoff-record <item> --json FILE    # FILE: the handoff-check agent's JSON {summary, findings[], clean[]}
```

Report: init step 5 layout (`# Hand-off check: <slug>`, Date/Agent, Summary, Blockers/Warnings/Notes tables by finding severity, `**Clean**:`), plus `**Round**: N` and `**Checked**: SPEC-001=<hash>, SPEC-002=<hash>` covering every `status: draft` spec (`git hash-object --no-filters <file>`). Unparsable JSON: the raw text under `## Unparsed output`, still with Round and Checked. Round = number of `handoff-record` commits since the item's last `approve --lead` commit (or since the first), plus one. One commit: the report and every draft, `chore(items): <slug> handoff-check round N`. Refused (exit 1, nothing written): lead off, `elsewhere` set, branch under `speclane/`.

## Acceptance

### Functional
- [ ] **Given** a lead-on item with drafts and a valid JSON file, **When** `handoff-record` runs, **Then** `reports/handoff-check.md` has the step 5 sections, `**Round**: 1`, and `**Checked**` with each draft's `git hash-object --no-filters`; the report and drafts are in one commit.
- [ ] **Given** unparsable JSON, the report has `## Unparsed output` and no spec is approvable.
- [ ] Running it again gives `**Round**: 2`; after an `approve --lead` commit, the next run gives `**Round**: 1`.
- [ ] **Given** a draft edited after `handoff-record`, `approve --lead` refuses it (hash differs) until `handoff-record` runs again.
- [ ] Refused with exit 1 and nothing written when lead is off, `elsewhere` is set, or on a `speclane/` branch.
- [ ] `git grep -n reopen -- scripts skills` finds no `reopen` command.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
