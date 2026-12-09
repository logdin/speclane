---
id: SPEC-004
title: Lead approvable specs
priority: P0
lane: A
depends_on: [SPEC-003]
status: draft
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Reconcile must not report `approve` active for specs `approve --lead` would refuse, so the per-spec checks are one shared predicate, `lead_approvable()` (plan Decision 5). A draft is approvable when it traces to the accepted plan by id and title (Decision 8), passes the hash-bound hand-off gate (Decision 9), and isn't under an ask-tier ADR, judged from the union of current text, committed history and plan row (Decision 7). Deleted-then-re-added specs are untraced and hand approvals edited afterwards are errors (Decision 17). Revoked acceptance holds lead approvals (Decision 6). Context size: 7 criteria, one predicate (plan "Size" note).

**Related**: `scripts/item_state.py` `reconcile()` (`:354`) and `finish()` (`:421`); init's step 5 report format in `skills/init/SKILL.md`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `plan_rows`, `handoff`, `lead_approvable`, `approve` row, `ask_tier` adds cited ADRs, hand-approval and revocation checks |
| MODIFY | `tests/scripts/test_item_state.py` | Approvable cases |

## Interfaces

```python
def plan_rows(plan_path: str) -> dict[str, str]      # {'SPEC-001': 'Title', ...} from '## Specification Breakdown'
def handoff(item_abs: str) -> dict                   # {'unparsed': bool, 'clean': set, 'blockers': set, 'checked': {id: hash}}
def lead_approvable(root, item_abs, lead, specs) -> dict  # {spec_id: reason | None}, drafts only
```

- Trace: spec `id` is a plan row and `title` equals the row's Title, case- and whitespace-insensitive. A spec whose file path for that id has git history of deletion (`git log --branches --remotes -- '{item}/specs/SPEC-NNN-*'` shows the file removed) is untraced.
- Hand-off: report present, no `## Unparsed output`, id on `**Clean**:` (or only in Warnings/Notes), not in Blockers, and current `git hash-object --no-filters <spec>` equals `**Checked**`.
- Ask-tier: any `ADR-NNNN` cited in the spec's text, any committed version (`git log --branches --remotes -p -- <spec>`), or the plan row and its Scope bullet, resolving to an ask-tier ADR.
- `approve` row, lead on and `approve` in `leadable`: `active`, `actor: lead` when every draft is approvable; else `waiting-on-human`, `why` "approve by hand: SPEC-003 (cites ask-tier ADR-0009)" naming each spec and reason. Not leadable: unchanged.
- Hand approval: a spec at `approved` without `approved_by` whose body differs from the last committed version with `status: approved` → `state: error`, "SPEC-003 changed after you approved it".
- Lead off, a spec at `approved` with `approved_by: lead` → `approve` `waiting-on-human`, "approved by the lead without a current acceptance: approve by hand (remove approved_by) or restore the decide record". `committed`/`done` specs don't reopen.

## Acceptance

### Functional
- [ ] **Given** drafts matching the plan by id and title, on `**Clean**:` with matching `**Checked**` hashes, citing no ask-tier ADR, **Then** feature `approve` is `active`, `actor: lead`; refactor `approve` is `waiting-on-human`.
- [ ] **Each** of these makes feature `approve` `waiting-on-human` with the spec id and reason in `why`: id not in the plan; title differs; report missing; `## Unparsed output`; spec in Blockers; hash differs; spec cites an ask-tier ADR.
- [ ] Warnings-only and Notes-only specs are approvable.
- [ ] A spec whose committed history cited ask-tier `ADR-0009` stays under it after the citation is edited out; so does one whose plan row cites it.
- [ ] A draft for a plan row whose spec file was deleted in history is untraced. A hand-approved spec whose body changed after its approving commit gives `state: error`.
- [ ] With lead off, an `approved` spec with `approved_by: lead` holds `approve` at `waiting-on-human`; a `committed` one does not.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
