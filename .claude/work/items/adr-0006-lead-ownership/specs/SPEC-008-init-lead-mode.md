---
id: SPEC-008
title: Init lead mode
priority: P0
lane: B
depends_on: [SPEC-007]
status: done
commits: [c2ab802dbfb5781d613ed9cf9f18612ea70d26cc]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`/speclane:init` is user-only (`disable-model-invocation: true`) and drafts from `docs/design.md` for an existing item. Lead mode needs a guarded `{item} --lead` mode that `/speclane:next` follows (plan Decisions 8, 9, 13, 17): it checks `lead-check` first, drafts from the accepted plan keeping its ids and titles, lets the lead update its drafts in rounds recorded by `handoff-record`, and approves through `approve --lead` only when `approve` is leadable. The frontmatter doesn't change. The scripts this text calls exist after lane A (SPEC-005, SPEC-006, SPEC-007).

**Related**: `skills/init/SKILL.md` "Existing item" and step 5; `tests/static_test.py` (skill text assertions)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/init/SKILL.md` | "Lead mode (`--lead`)" section |
| MODIFY | `skills/init/spec-template.md` | `status:` comment names `approved_by: lead`, "no key = you" |
| MODIFY | `tests/static_test.py` | Static assertions below |

## Interfaces

The section must state, in this order where noted:
- Entry: only `{item} --lead` on an existing item folder. First command `item_records.py lead-check {item}`; on exit 1 print `why` and stop with nothing written (before any `Write`/`Edit`).
- Source: the accepted plan (lead-check's single accepted plan), plan-file mode, keeping its spec ids and titles.
- Rounds: the lead may update drafts; each round ends with one `speclane:handoff-check` dispatch over all drafts, its JSON saved to a temp file and recorded with `item_records.py handoff-record {item} --json <file>` (which rewrites the `**Checked**:` line); never write `reports/handoff-check.md` with `Write` or `Edit`; after three rounds with blockers, stop, waiting on you. This overrides step 5's "don't fix the specs yourself" in lead mode only.
- The lead never changes a spec it approved, or a draft waiting on you; a needed change is `item_records.py decision {item} --tier ask …`.
- Step 6: when `approve` is in lead-check's `leadable`, run `item_records.py approve --lead {item} <approvable drafts>` and print refusals; otherwise stop at drafts. No type name appears in the section.
- Exact sentence: "Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself."

## Acceptance

### Functional
- [ ] A static test asserts init's frontmatter still has `disable-model-invocation: true` and `user-invocable: true`.
- [ ] A static test asserts that in the lead-mode section `item_records.py lead-check` appears before any mention of `Write` or `Edit`.
- [ ] Static tests grep the section for: accepted plan as source; `handoff-record`; `**Checked**`; three rounds; a prohibition on writing `reports/handoff-check.md` with `Write`/`Edit`; `--tier ask` for a change to an approved spec; `approve --lead` gated on `leadable`; stopping at drafts otherwise; and that none of `feature`, `refactor`, `bug`, `chore`, `spike` appears in it.
- [ ] A static test asserts the exact sentence "Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself." is in the section.
- [ ] `skills/init/spec-template.md`'s `status:` comment contains `approved_by: lead` and `no key = you`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: A static test asserts init's frontmatter still has `disable-model-invocation: true` and `user-invocable: true`. (tests/static_test.py:162-164 (test_init_lead_mode asserts both); skills/init/SKILL.md:5-6 has both keys)
- [x] PASS: A static test asserts that in the lead-mode section `item_records.py lead-check` appears before any mention of `Write` or `Edit`. (tests/static_test.py:167-169 (assertLess + assertNotRegex); skills/init/SKILL.md:59 has lead-check before any Write/Edit at line 61+)
- [x] PASS: Static tests grep the section for: accepted plan as source; handoff-record; **Checked**; three rounds; prohibition on writing reports/handoff-check.md with Write/Edit; --tier ask for a change to an approved spec; approve --lead gated on leadable; stopping at drafts otherwise; and that none of feature, refactor, bug, chore, spike appears in it. (tests/static_test.py:170-179 asserts all items; skills/init/SKILL.md:55-65 lead-mode section contains each)
- [x] PASS: A static test asserts the exact sentence 'Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself.' is in the section. (tests/static_test.py:180; skills/init/SKILL.md:65)
- [x] PASS: skills/init/spec-template.md's status: comment contains approved_by: lead and no key = you. (skills/init/spec-template.md:7 contains both; tests/static_test.py:181-183 verifies)
- [x] PASS: tests/run.sh exits 0 (Background task completed with exit code 0; ALL PASS (16 static, 41+9 workflow, 212 embedded scripts, 4 examples))
- [x] PASS: claude plugin validate . exits 0 (Validation passed with warnings (author and icon only); exit 0)
