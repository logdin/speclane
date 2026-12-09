# Validation Report: adr-0006-lead-ownership

**Date**: 2026-12-09
**Specs**: 16 done
**Verdict**: pass, advisory: 2 review warnings (hand-approval guard misses committed edits; `--tier ask` needs a Proposed ADR that nothing tells the lead to write)

## Summary

| Check | Status |
|-------|--------|
| Gate: `claude plugin validate .` | pass (exit 0, warnings only: author/icon) |
| Gate: `tests/run.sh` | pass (exit 0: static 17 OK, workflow harness 41 + 9 passed, embedded scripts 237 OK, examples ALL PASS) |
| Reviews | 1 group (general-purpose, score 84), 0 critical / 2 warning / 3 suggestion |
| Cross-model verify | APPROVE_WITH_CHANGES, see [verify-2026-12-09.md](verify-2026-12-09.md) |

## Specs

| Spec | Commits | Reviewer(s) |
|------|---------|-------------|
| SPEC-001 | 49385f5 | general-purpose |
| SPEC-002 | c5b1456 | general-purpose |
| SPEC-003 | 45e16a2 | general-purpose |
| SPEC-004 | 8f80144 | general-purpose |
| SPEC-005 | 833d254 | general-purpose |
| SPEC-006 | 9ce253c | general-purpose |
| SPEC-007 | 9e81451 | general-purpose |
| SPEC-008 | c2ab802 | general-purpose |
| SPEC-009 | f69bc43 | general-purpose |
| SPEC-010 | e295091 | general-purpose |
| SPEC-011 | 3a09d82 | general-purpose |
| SPEC-012 | e9e6b93 | general-purpose |
| SPEC-013 | 0972ca9 | general-purpose |
| SPEC-014 | b4ce168 | general-purpose |
| SPEC-015 | 4ccebc2 | general-purpose |
| SPEC-016 | 4e00ba5 | general-purpose |

## Agent Reviews

### general-purpose (SPEC-001 to SPEC-016), score 84

Every acceptance criterion of all 16 specs passes. The reviewer re-ran the cheap checks: flows.json is unchanged against main; `Only waive and run` is absent; `approved_by: lead` is written only by item_records.py; there is no `reopen` command; static tests pass.

| Severity | Finding | Ref | Outcome |
|----------|---------|-----|---------|
| warning | A committed edit to a hand-approved spec gets past the "changed after you approved it" guard. The check compares against the latest committed version with `status: approved`, which is the literal wording of SPEC-004 (recorded as a SPEC-004 deviation). Comparing against the commit that first set `approved` would close it. | scripts/item_state.py:601-616 | Not fixed: it would change SPEC-004's specified behaviour. Left for the user. |
| warning | The lead's `decision --tier ask` route requires a Proposed ADR, but neither init's nor next's lead text says the lead may draft one, or where. | skills/init/SKILL.md:62, skills/next/SKILL.md:104, scripts/item_records.py:566-570 | Not fixed: it changes the lead's write rules or the `decision` contract (SPEC-007/008/009). Left for the user. |
| suggestion | An ask-tier ADR inside the accepted doc set makes `--until finalize` stop at stop 4 on every pass. | scripts/item_state.py:449-451 | Not fixed: behaviour of SPEC-003/SPEC-010. Left for the user. |
| suggestion | Lead-mode reconcile runs one full-history `git log -p --branches --remotes` per spec. | scripts/item_state.py:546-552 | Not fixed: performance follow-up. |
| suggestion | `approve --lead` added a second `approved_by: lead` line when a draft still carried one. | scripts/item_records.py:432 | Fixed in 583be22, with a test. |

## Files Changed

CHANGELOG.md, README.md, docs/config.md, docs/runbook.md, docs/work-item-flows/design.md, schema/speclane.schema.json, scripts/item_records.py, scripts/item_state.py, scripts/item_status.py, skills/execute/SKILL.md, skills/finalize/SKILL.md, skills/init/SKILL.md, skills/init/spec-template.md, skills/next/SKILL.md, tests/scripts/test_item_records.py, tests/scripts/test_item_state.py, tests/scripts/test_item_status.py, tests/scripts/test_scripts.py, tests/static_test.py

## Auto-fix Edits

None: no `commands.fix` or `commands.format` configured.
