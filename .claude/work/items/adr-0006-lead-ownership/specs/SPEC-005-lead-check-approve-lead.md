---
id: SPEC-005
title: Lead-check and approve --lead commands
priority: P0
lane: A
depends_on: [SPEC-004]
status: approved
commits: []
converge: null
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
