---
id: SPEC-005
title: Lead-check and approve --lead commands
priority: P0
lane: A
depends_on: [SPEC-004]
status: done
commits: [833d25448e890958688a1cbc9e41ea6630bf2c06]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

The lead path needs two script entry points (plan Decision 10): `lead-check` prints `lead_status()`, and `approve --lead` is the only writer of `approved_by: lead`, guarded and all-or-nothing. `main()` (`scripts/item_records.py:305-311`) takes the item as its first argument today, so it is restructured to allow flags before the item; the module docstring's Usage lists every command. Every existing writer checks `st.elsewhere()` (`:178-181`, `:251`, `:266-268`); this one does too, and also refuses on `speclane/` lane branches (parallel lanes).

**Related**: `scripts/item_records.py` `commit_writes()` (`:70-96`, rollback on a failed commit), `finalize()` (`:205`); `tests/scripts/test_item_records.py` class `Records`; `tests/scripts/test_scripts.py` class `StateScript` (`--write` fixture)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | `main` dispatch, docstring, `lead-check`, `approve --lead` |
| MODIFY | `tests/scripts/test_item_records.py` | Command cases |
| MODIFY | `tests/scripts/test_scripts.py` | `--write` keeps `approved_by: lead` |

## Interfaces

```
item_records.py lead-check <item>                    # JSON lead_status(); exit 0 when on, 1 with the same why when off
item_records.py approve --lead <item> <SPEC-NNN>...  # JSON; exit 0 ok, 1 refused with errors[] and no file changed
```

Refusals: `approve` not in the type's `leadable` ("approve isn't leadable for refactor: approvals stay yours"); lead off; reconcile not at `phase: approve`, `state: active`; `elsewhere` set; current branch under `speclane/`; any non-`None` `lead_approvable` reason; unknown spec id; a named spec that isn't a draft ("SPEC-NNN is not a draft (status: X)"); bare `approve` without `--lead` ("you approve by hand"). One refused spec refuses the call. On success, one `commit_writes`: each named spec's `status: draft` → `status: approved` with `approved_by: lead` inserted on the next line, every other byte kept; the commit holds those specs plus any of `README.md`, `context/PLAN.md` and `reports/handoff-check.md` that have changes (after SPEC-006 the report is usually already committed by `handoff-record`), and no other path; message `chore(items): <slug> approve (lead) SPEC-001, SPEC-002`.

## Acceptance

### Functional
- [ ] `lead-check` exits 0 with `lead_status()` JSON on a qualifying item, and 1 with the same `why` for each SPEC-003 off case.
- [ ] **Given** an approvable feature item, **When** `approve --lead <item> SPEC-001 SPEC-002`, **Then** both specs have `status: approved` and `approved_by: lead`, every other frontmatter line is byte-identical, and exactly one commit holds the two specs and no path outside {those specs, `README.md`, `context/PLAN.md`, `reports/handoff-check.md`}.
- [ ] **Each** refusal above exits 1, names its reason, and changes no file (including one refused spec among several, a `speclane/x/A` branch, and a named spec at `approved` or `deferred`).
- [ ] **Given** a pre-commit hook that rejects the commit, every spec is left as it was; after removing the hook a retry succeeds.
- [ ] **Given** a spec with `approved_by: lead`, **When** execute's state script runs with `--write`, **Then** the line survives.
- [ ] `git grep -n "approved_by: lead" -- scripts` matches only `scripts/item_records.py`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: lead-check exits 0 with lead_status() JSON on a qualifying item, and 1 with the same why for each SPEC-003 off case (scripts/item_records.py:373-375 (lead_check returns lead_of result, code 0 when on else 1); tests/scripts/test_item_records.py:578-596 (test_lead_check_on_and_off covers both paths and multiple off reasons))
- [x] PASS: Given an approvable feature item, When approve --lead <item> SPEC-001 SPEC-002, Then both specs have status: approved and approved_by: lead, every other frontmatter line is byte-identical, and exactly one commit holds the two specs and no path outside the allowed set (scripts/item_records.py:418-433 (approve_lead writes only status->approved + approved_by: lead via regex, commits specs + optional README/PLAN/handoff-check); tests/scripts/test_item_records.py:598-611 (test_approve_lead_commits_exactly_the_specs) and 613-624 (test_approve_lead_takes_changed_readme_plan_and_report_only))
- [x] PASS: Each refusal exits 1, names its reason, and changes no file (including one refused spec among several, a speclane/x/A branch, and a named spec at approved or deferred) (scripts/item_records.py:387-414 (guards: not leadable, lead off, lane branch, unknown spec, not draft, lead_approvable reasons, not approve/active, elsewhere); tests/scripts/test_item_records.py:626-663 (test_refusals_change_nothing, test_named_spec_that_is_not_a_draft, test_refused_when_the_item_got_further_elsewhere; refused() helper verifies code=1, message, and unchanged snap))
- [x] PASS: Given a pre-commit hook that rejects the commit, every spec is left as it was; after removing the hook a retry succeeds (scripts/item_records.py:86-112 (commit_writes restores old contents and unstages on BaseException); tests/scripts/test_item_records.py:665-678 (test_a_rejected_commit_leaves_every_spec_and_a_retry_works))
- [x] PASS: Given a spec with approved_by: lead, When execute's state script runs with --write, Then the line survives (tests/scripts/test_scripts.py:227-238 (test_write_keeps_the_leads_approved_by_line) and 477-485 (test_approved_by_survives_write in LaneBranches); both confirm approved_by: lead persists after --write)
- [x] PASS: git grep -n 'approved_by: lead' -- scripts matches only scripts/item_records.py (git grep returned exactly one match: scripts/item_records.py:423)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: static 13 OK, harness 48 passed, embedded 210 OK, examples ALL PASS)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: Validation passed with warnings (only cosmetic: missing author, missing icon))
