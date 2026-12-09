---
id: SPEC-009
title: Next lead path
priority: P0
lane: B
depends_on: [SPEC-008]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`/speclane:next` hands every human phase back and has no `Write`, `Edit` or `Agent` tool; its rules at `skills/next/SKILL.md:19` and `:98` forbid writing item files. Following init `--lead` needs those tools and a narrow exception (plan Decision 12). With lead on, `item_state.py` reports `spec` and `approve` as `active`, `actor: lead` (SPEC-003/004), so §3c gains rows for them. When next follows init it reads the raw file, so it maps `${CLAUDE_SKILL_DIR}` and `$ARGUMENTS` itself.

**Related**: `skills/next/SKILL.md` §3c dispatch table (`:85-94`); `tests/static_test.py`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/next/SKILL.md` | `allowed-tools`, lead exception at `:19`/`:98`, §3c lead rows and update note, decisions text |
| MODIFY | `tests/static_test.py` | Static assertions below |

## Interfaces

- `allowed-tools` gains `Write`, `Edit`, `Agent`.
- Exception text on both rules: on the lead path (init `--lead`, or a lead spec update), only draft spec files under `specs/`, the README `## Specifications` and lanes tables, and `context/PLAN.md` of that item; never `reports/handoff-check.md` (only `handoff-record` writes it) and never README frontmatter.
- §3c row `active` / `spec` / `actor: lead`: run `item_records.py lead-check {item}`, stop on exit 1; then `Read` `${CLAUDE_PLUGIN_ROOT}/skills/init/SKILL.md` and follow it with `${CLAUDE_SKILL_DIR}` = `${CLAUDE_PLUGIN_ROOT}/skills/init` and `$ARGUMENTS` = `{item} --lead`.
- §3c row `active` / `approve` / `actor: lead`: `item_records.py approve --lead {item} <approvable drafts>`; print refusals.
- Update note: edit only drafts the lead owns, end each round with `handoff-record`; never edit a draft waiting on you or an approved spec.
- Text forbids writing `accepted_by`; names `item_records.py decision` (with `--tier ask` for a change that is yours) and `item_records.py decisions` for PR bodies.
- The "not built yet" row still names `decide` and `review` (plan phase 6).

## Acceptance

### Functional
- [ ] Static test: `allowed-tools` includes `Write`, `Edit` and `Agent`.
- [ ] Static tests: both write rules carry the exception naming draft spec files under `specs/`, the `## Specifications` and lanes tables, and `context/PLAN.md`, and excluding `reports/handoff-check.md` and README frontmatter.
- [ ] Static test: in the `spec`/`actor: lead` row, `lead-check` appears before `skills/init/SKILL.md`, and the row maps `${CLAUDE_SKILL_DIR}` and `$ARGUMENTS` as above.
- [ ] Static tests: the `approve`/`actor: lead` row names `approve --lead`; the update note names `handoff-record`; the text forbids `accepted_by` and names `decision`, `--tier ask` and `decisions`.
- [ ] Static test: the "not built yet" row still names `decide` and `review`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
