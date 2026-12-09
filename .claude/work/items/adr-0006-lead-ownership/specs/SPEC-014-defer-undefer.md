---
id: SPEC-014
title: Defer and undefer commands
priority: P0
lane: D
depends_on: [SPEC-013]
status: done
commits: [b4ce168cb0e772831aeb5722c6d4688a5ca17b02]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Only you set `deferred` (plan Decision 18), through a script whose commit subject execute's pre-flight checks (SPEC-012). `defer` refuses a spec whose code landed (an exact `Spec:` trailer on any branch), a lane branch in flight, and types with a fixed spec shape (any `flows.json` type with `specShape`: `bug`, `chore`). `undefer` returns a spec to `draft` and refuses once finalize passed. `defer` removes `approved_by`, so a returning draft needs approval again.

**Related**: `scripts/item_records.py` `commit_writes()`, `approve --lead` (SPEC-005, frontmatter editing pattern)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | `defer`, `undefer`, docstring |
| MODIFY | `tests/scripts/test_item_records.py` | Command cases |

## Interfaces

```
item_records.py defer <item> <SPEC-NNN> --by human --reason TEXT
item_records.py undefer <item> <SPEC-NNN> --by human
```

- `defer`: `status:` → `deferred`, `deferred_reason: "<one-line text>"` inserted after it, any `approved_by` line removed, all other lines byte for byte; README `## Specifications` row status updated; commit those two files, `chore(items): <slug> defer SPEC-NNN`.
- `undefer`: `status: draft`, `deferred_reason` removed, README row updated, commit `chore(items): <slug> undefer SPEC-NNN`.
- `defer` refusals (exit 1, reason named, nothing changed): missing/empty `--reason`; no `--by human`; status `committed`, `done`, `blocked`, `skipped` or `deferred`; an exact `Spec: <item>/SPEC-NNN` trailer on any local or remote branch (`git log --branches --remotes --format=%H%x09%(trailers:key=Spec,valueonly)`; body mentions don't count); a `speclane/<item>/*` branch exists; `elsewhere` set; type has `specShape`; unknown id.
- `undefer` refusals: spec not `deferred`; a finalize `pass` record exists.
- Reason sanitised to one line (`\n`, `\r`, `\x85`, U+2028, U+2029).

## Acceptance

### Functional
- [ ] `defer <item> SPEC-009 --by human --reason "outbox not built"` on a draft, and on an approved spec with `approved_by: lead`, sets `status: deferred`, adds `deferred_reason`, removes `approved_by`, keeps every other frontmatter line byte for byte, updates the README row, and commits only those two files.
- [ ] `undefer <item> SPEC-009 --by human` sets `status: draft`, removes `deferred_reason`, updates the README row, and commits.
- [ ] **Each** `defer` refusal above exits 1, names its reason, and changes no file.
- [ ] `undefer` refuses a non-deferred spec and refuses after a finalize `pass` record. A reason containing `\n` or U+2028 is stored on one line.
- [ ] After `defer`, `approve --lead` refuses the spec; execute's state script pre-flight accepts the deferred spec.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: defer on a draft and on an approved spec with approved_by: lead sets status: deferred, adds deferred_reason, removes approved_by, keeps every other frontmatter line byte for byte, updates README row, and commits only those two files (scripts/item_records.py:644-678 (defer function); tests/scripts/test_item_records.py:937-972 (test_defer_draft_and_lead_approved_then_undefer) covers both draft and approved+approved_by:lead cases; check_deferred helper at lines 922-935 verifies byte-for-byte preservation, README row, and committed files)
- [x] PASS: undefer sets status: draft, removes deferred_reason, updates README row, and commits (scripts/item_records.py:681-703 (undefer function); tests/scripts/test_item_records.py:955-959 verifies status restored to draft, README row updated, correct commit subject, and clean working tree)
- [x] PASS: Each defer refusal exits 1, names its reason, and changes no file (scripts/item_records.py:647-666 covers all refusal paths (empty reason, wrong --by, non-deferrable status, trailer commit, lane branch, elsewhere, specShape, unknown id); tests/scripts/test_item_records.py:980-1021 (test_defer_refusals, test_defer_refuses_spec_shape_types_and_elsewhere) verify exit 1, error message, and snap unchanged via the refused() helper)
- [x] PASS: undefer refuses a non-deferred spec and refuses after a finalize pass record; a reason containing newlines/U+2028 is stored on one line (scripts/item_records.py:686-691 (non-deferred and finalize pass checks, including legacy type rules per deviation); scripts/item_records.py:646 (reason sanitized); tests/scripts/test_item_records.py:1023-1029 (test_undefer_refusals) and 974-978 (test_reason_is_one_line))
- [x] PASS: After defer, approve --lead refuses the spec; execute's state script pre-flight accepts the deferred spec (scripts/item_records.py:412 (approve_lead refuses non-draft); tests/scripts/test_item_records.py:650-651 (explicitly tests deferred status refused by approve --lead) and 947-953 (test_defer_draft_and_lead_approved_then_undefer verifies state script accepts deferred and approve --lead refuses it))
- [x] PASS: tests/run.sh exits 0 (Ran 236 tests in 152.674s, OK (exit 0))
- [x] PASS: claude plugin validate . exits 0 (Validation passed with warnings (only cosmetic icon warning, exit 0))
