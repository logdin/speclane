# Validation Report: adr-0006-followups

**Date**: 2026-12-09
**Specs**: 3 done
**Verdict**: pass (advisory: 4 review suggestions, no critical or warning findings)

## Summary

| Check | Status |
|-------|--------|
| Gate: `claude plugin validate .` | pass (exit 0; validation passed with warnings, missing icon only) |
| Gate: `tests/run.sh` | pass (exit 0; static OK, workflow harness 41 + 9 passed, embedded scripts 249 OK, examples 4 PASS) |
| Reviews | 1 group, 0/0/4 findings (critical/warning/suggestion), score 92 |
| Cross-model verify | skipped: no high-risk files |

## Specs

| Spec | Commits | Reviewer(s) |
|------|---------|-------------|
| SPEC-001 Hand-approval baseline is the approval's first commit | 4cb082e | general-purpose |
| SPEC-002 Lead path to a Proposed ADR for ask-tier decisions | e770e6b | general-purpose |
| SPEC-003 Accepted ask-tier ADRs don't stop until-finalize | 104ed4a | general-purpose |

Each spec converged with `pass` in round 0, with no deviations and nothing out of scope.

## Agent Reviews

**general-purpose** (SPEC-001, SPEC-002, SPEC-003), score 92. All acceptance criteria pass against the diff `b54a2a5..104ed4a`, and the reviewer re-ran `tests/run.sh` and `claude plugin validate .` (both exit 0). No critical issues; four minor edge cases, none of which breaks a criterion:

- 🟢 **Duplicate names in `ask_tier_open`** (`scripts/item_state.py:813-817`). Entries are deduplicated by their spelling, not by resolved path. So an ADR accepted by path, cited as `ADR-0009` and edited after acceptance can be listed twice in stop 4. Cosmetic: `ask_tier` already behaves this way.
- 🟢 **Text after the checklist heading is skipped** (`scripts/item_state.py:637-641`). `_compared_text` cuts the body at the first `### Converge Checklist` line, so an edit below that heading isn't compared. The spec asks for this behaviour. Stripping only the checklist block would close the gap.
- 🟢 **`ask_tier_open` is empty after a failure part-way through `lead_status`** (`scripts/item_state.py:478-483`). A failure after `ask_tier` is filled leaves `ask_tier_open` at `[]`. `git()` returns codes rather than raising, so this is unlikely. Starting `ask_tier_open` from `ask_tier` would make it fail safe.
- 🟢 **`settled_adr` compares only the working tree** (`scripts/item_state.py:451-462`). The plan asked for HEAD and the working tree; SPEC-003 narrowed it to `git diff --quiet <sha> -- <rel>`. An ADR committed with an edit and then reverted only in the working tree reads as settled until the next commit.

The planner's own diff read added one more advisory: `lead_status` now runs `decide_sha()` (one `git log -1`) for every item it reconciles, even with no ask-tier ADR. It could be skipped when the accepted set has no ask-tier ADR.

## Files Changed

```
CHANGELOG.md
docs/runbook.md
scripts/item_records.py
scripts/item_state.py
skills/init/SKILL.md
skills/init/adr-template.md
skills/next/SKILL.md
tests/scripts/test_item_records.py
tests/scripts/test_item_state.py
tests/static_test.py
```

## Auto-fix Edits

None: no `commands.fix` or `commands.format` configured.
