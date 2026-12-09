---
id: SPEC-002
title: Decide acceptance keys
priority: P0
lane: A
depends_on: [SPEC-001]
status: done
commits: [c5b14567d85817f43e676fb840c1ea54fa18a25f]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0006 decision 1 adds `accepted_by: human` and `accepted_files` to the `decide` record. They stay optional output keys, validated only when present, so the decide record of other projects doesn't change (plan Decision 2). Record values are single quoted strings (`scripts/item_records.py:46-48`); both keys, and `files`, are comma-separated lists of paths (relative to the item folder) or `ADR-NNNN` ids (plan Decision 3). One resolver serves the writer here and the checkers in SPEC-003/004. Ask-tier detection (plan Decision 7, header line) is added here so SPEC-002's Status check and later specs share the ADR helpers.

**Related**: `scripts/item_records.py` `write()` (`:113-145`); `tests/scripts/test_item_records.py` class `Records`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `resolve_entries`, `is_ask_tier` (and an ADR Status reader) |
| MODIFY | `scripts/item_records.py` | `write`: validate `accepted_by` / `accepted_files` / `files` on `decide` |
| MODIFY | `tests/scripts/test_item_records.py` | Writer cases |
| MODIFY | `tests/scripts/test_item_state.py` | Resolver and ask-tier cases |

## Interfaces

```python
# scripts/item_state.py
def resolve_entries(root: str, item_abs: str, value: str) -> tuple[list[dict], list[str]]:
    """'docs/plan.md, ADR-0007' -> ([{'entry': str, 'path': abs_path}...], [unresolved entries]). Never raises.
    Path entry: relative to item_abs, normalised, must be an existing file inside item_abs.
    ADR-NNNN: first sorted match of {item}/docs/**/NNNN-*.md, else {root}/docs/adr/NNNN-*.md.
    Duplicates (same resolved path) collapse to one entry."""
def is_ask_tier(adr_path: str) -> bool   # a line before the first '## ' matches ^- \*\*Tier:\*\* ask\b
```

`write` refusals (exit 1, `errors[]`, no record written, nothing staged): `accepted_by` ≠ `human`; `accepted_by` without `--by human`; either key with `--fail`; `accepted_by` without non-empty `accepted_files` or the reverse; either key on a phase other than `decide`; an unresolved entry in `files` or `accepted_files`; an accepted ADR whose `- **Status:**` value's first word isn't `Accepted` (real lines read `Accepted (2026-12-08)` or `Accepted, provisional (…)`).

## Acceptance

### Functional
- [ ] **Given** an item with `docs/a.md`, **When** `item_records.py write <item> decide --by human files=docs/a.md accepted_by=human accepted_files=docs/a.md`, **Then** it exits 0 and `phases/decide.md` has both keys.
- [ ] **Each** of these exits 1 with no record on disk and nothing staged: `accepted_by=lead`; `accepted_by=human` without `--by human`; with `--fail`; without `accepted_files`; `accepted_files` without `accepted_by`; `accepted_by` on `intake`; `docs/missing.md` or `ADR-9999` in either key; `../x.md`; an accepted ADR whose Status is `Proposed`. An accepted ADR whose line is `- **Status:** Accepted, provisional (2026-12-07). …` (as ADR-0004's) is accepted.
- [ ] **Given** `{item}/docs/adr/0007-x.md` and `{root}/docs/adr/0007-y.md`, `ADR-0007` resolves to the item's file; with only the root file, to that. `./docs/a.md` and `docs/a.md` resolve to one entry.
- [ ] `is_ask_tier` is true for a file with header line `- **Tier:** ask`, false when that line sits below the first `## `.
- [ ] A decide record with only `files` (no acceptance keys) still writes and passes.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given item with docs/a.md, write decide with acceptance keys exits 0 and phases/decide.md has both keys (scripts/item_records.py:132-161 (check_acceptance validates then write commits); tests/scripts/test_item_records.py:172-177 (test_acceptance_keys_are_written passes))
- [x] PASS: Each refusal (accepted_by=lead; no --by human; --fail; without accepted_files; accepted_files without accepted_by; on intake; unresolved entries; ../x.md; Proposed ADR; provisional Accepted ADR accepted) exits 1 with no record on disk and nothing staged (scripts/item_records.py:136-161 (each sub-case raises st.Error before any write); scripts/item_records.py:86-111 (commit_writes rollback ensures nothing on disk/staged); item_state.py:360-363 (adr_status returns first word 'Accepted' for 'Accepted, provisional'); tests/scripts/test_item_records.py:179-197 (test_refusals_write_and_stage_nothing) and 199-201 (test_provisional_accepted_adr_is_accepted))
- [x] PASS: ADR-0007 resolves to item's file when both exist, to root file when only root; ./docs/a.md and docs/a.md resolve to one entry (scripts/item_state.py:324-343 (_resolve_entry walks item/docs first, then root/docs/adr); item_state.py:318-320 (seen set deduplicates by resolved path); tests/scripts/test_item_state.py:361-373 (test_adr_prefers_the_item_then_the_repo and test_paths_normalise_and_collapse))
- [x] PASS: is_ask_tier is true for header line '- **Tier:** ask', false when that line sits below the first ## heading (scripts/item_state.py:353-368 (_header returns text before first '## ', is_ask_tier searches only that); tests/scripts/test_item_state.py:382-388 (test_ask_tier_reads_the_header_only))
- [x] PASS: A decide record with only files (no acceptance keys) still writes and passes (scripts/item_records.py:135-148 (given is empty so acceptance checks are skipped, files is validated via resolve_entries); tests/scripts/test_item_records.py:203-207 (test_files_only_still_writes exits 0 and advances to review))
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 210 tests OK, all examples PASS, workflow harness 48 passed)
- [x] PASS: claude plugin validate . exits 0 (Validation passed with warnings (only an icon warning, not a failure))
