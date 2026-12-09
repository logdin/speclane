# Implementation Plan: ADR-0006 follow-ups (hand-approval guard, ask-tier path, accepted ask-tier ADRs)

> **Goal**: Close the three spec-level gaps the independent review of logdin/speclane#17 found, before any project turns lead mode on.
> **Status**: Revision 2, approved by you on 2026-12-09, together with both points under "Needs your decision". Revision 1 went through `/speclane:review-plan` (architecture and code-quality, both APPROVE_WITH_CHANGES, no critical findings; report in `.claude/work/reviews/adr-0006-followups-review.md`). Revision 2 takes in every warning. See "Changes from review".
> **Created**: 2026-12-09
> **Base**: `origin/main` at b54a2a5 (merge of logdin/speclane#17)

---

## Needs your decision when you approve

1. **Decision 3 reverses part of the approved `adr-0006-lead-ownership` plan's Decision 7** (built as SPEC-010). That plan counts an ADR in `accepted_files` as "touched", so `--until finalize` stops on it. This plan counts an accepted ask-tier ADR as satisfied while its file is unchanged since your acceptance. Consequence: under `--until`, the lead may approve and execute specs that *don't cite* that ADR, exactly as single-step `/speclane:next` already can today. Specs that cite it still wait for you. Approving this plan approves that reversal.
2. **Decision 2 keeps "every `--tier ask` needs a Proposed ADR"**, so a spec-level ask ("SPEC-003 needs a wording change") also produces a short Proposed ADR in `docs/adr/`. The alternative was to relax the check. Approving this plan accepts that cost.

---

## Problem Statement

### Current State

Lead mode (ADR-0006) merged in logdin/speclane#17. Its review found three gaps (hand-over note `adr-0006-build.md`, items 1–3):

1. **A committed edit to a hand-approved spec gets past the guard.** `changed_hand_approvals()` (`scripts/item_state.py:604-619`) walks `git log -- <spec>` newest first and compares the working file's body against the *first approved version it meets*, which is the *latest* commit with `status: approved`. If anyone edits an approved spec and commits the edit with `status: approved` still set, that commit becomes the baseline and the guard sees no change. Only uncommitted edits are caught. SPEC-004 of `adr-0006-lead-ownership` specified exactly this ("the last committed version with `status: approved`"), so the spec was wrong. The guard also skips any truthy `approved_by`, so an explicit `approved_by: human` (allowed by ADR-0006 decision 3) is never checked.
2. **`decision --tier ask` needs a Proposed ADR, and nothing tells the lead to write one.** `decision()` (`scripts/item_records.py:578-582`) refuses `--tier ask` unless `--adr` resolves to a `Proposed` ADR. Init's lead step 4 (`skills/init/SKILL.md:62`) and next's "Lead decisions" (`skills/next/SKILL.md:104`) say to run `--tier ask --adr ADR-NNNN` but never to write the ADR first. Next's two lead-path allow-lists (`:22`, `:108`) don't mention an ADR file. The bundled `skills/init/adr-template.md` has two defects: it writes `> **Status**: Proposed`, but `adr_status()` (`item_state.py:363-366`) parses only `- **Status:** X`; and it writes `ADR-{NNN}`, but ids are four digits (`ADR_ID`). A lead that followed it would be refused with the misleading "ADR-0009 is not a file".
3. **`--until finalize` stops on every pass when the accepted doc set has an ask-tier ADR.** `lead_status()` puts every ask-tier ADR among `accepted_files` into `lead.ask_tier` (`item_state.py:457`), and §3e stop 4 (`skills/next/SKILL.md:121`) stops whenever `lead.ask_tier` is non-empty. So the loop never gets anywhere.

### Desired State

1. The guard compares against the commit that **started the current hand approval**, so both uncommitted and committed edits are caught, including under `approved_by: human`.
2. The lead has a documented path that works end to end: write a Proposed ADR from the plugin's template, then run `decision --tier ask`. The template parses.
3. An ask-tier ADR you accepted, and that hasn't changed since you accepted it, doesn't stop `--until finalize`. A cited ask-tier ADR you haven't accepted still stops it, and the stop says how to clear it.

### Out of scope (deferred)

- **Per-spec git cost in lead-mode reconcile** (hand-over item 4). `cited_ask_tier()` runs one full-history `git log -p` per spec. `changed_hand_approvals()` runs one `git log` plus one `git show` per commit it walks. SPEC-001 makes the walk longer: it now reads every commit of the current approval run instead of stopping at the first approved one. That usually means a few commits per spec. The fix for both (one `git log -p` or `git cat-file --batch` pass) is deferred to its own item.
- **A cited, unaccepted ask-tier ADR stays a permanent `--until` stop**, because citations accumulate across history. The way out is the one that exists today: add the ADR to `accepted_files` with `--redo decide`, which removes the records after it. Treating such an ADR as satisfied once every citing spec is hand-approved is a further change of ADR-0006 decision 7. It is deferred as an open question. This plan only makes the stop's message and the runbook name the way out.
- **ADR number collisions across parallel branches.** Two items on different branches can each pick the same next free number. This is documented as a known risk; there is no cross-branch check.
- **ADRs already written from the old template** (blockquote `> **Status**:`) still don't parse. Widening `adr_status()` changes what counts as Accepted at decide time, which is a separate decision. This plan fixes the template and makes `decision`'s refusal message name the cause.
- Other gaps from the hand-over note: errored items carry no `lead`/`board_answers` keys; finalize's Deferred-specs Title column; `--diff-filter=D` misses renames; and `approve --lead` stripping a stale `approved_by` (583be22), which still needs your OK against SPEC-005.
- Hand-off `approve --lead` racing your draft → re-approve recovery. This is a runbook note only (Decision 1).

---

## Design Decisions

### Decision 1: The baseline is the oldest commit of the current hand-approval run

**Context**: A spec's history can hold several approvals: approved, blocked, re-approved; lead-approved and then made yours by removing `approved_by`; set back to `draft` and approved again. Execute also writes statuses (`committed`, `done`, `skipped`) and moves some back to `approved` (`skipped` → `approved` once a spec is no longer held, and the unreachable-sha move from `committed`/`done` back to `approved`). None of those moves is a human approval.
**Options Considered**:
1. **Oldest commit in the whole history with `status: approved`.** Wrong after a legitimate re-approval: body changes made while the spec was `draft` would be flagged forever.
2. **Oldest hand-approved commit of the current run.** Walk `git log --first-parent --format=%H -- <spec>` newest first.
   - A version is **hand-approved** when `status: approved` and `approved_by` is absent or `human`.
   - Versions at `committed`, `done` or `skipped` (statuses only execute writes) **continue** the run, but are never the baseline.
   - The run **ends** at the first version that is `draft`, `blocked`, `deferred`, `approved_by: lead`, has any other or unparseable status, or where the file doesn't exist.
   - The baseline is the oldest hand-approved version in the run.
**Decision**: Option 2.
**Rationale**: Every deliberate re-approval passes through a version that ends the run: going back to `draft`, the runbook's unblock step from `blocked`, `undefer` from `deferred`, or removing `approved_by: lead`. So a new approval gets a fresh baseline. An edit committed with `status: approved`, or made while execute had the spec at `skipped` or `committed`, stays inside the run and is caught. `--first-parent` keeps the walk on the session branch's own line. A body edit merged in from a side branch shows up as the merge commit inside the run, so it is still caught.
**Edge cases** (each one is a criterion):
- **Empty run.** The newest committed version is not hand-approved (for example, an approval not committed yet). Result: no error, which matches the runbook's "an uncommitted one isn't protected".
- **Current file not hand-approved** (status ≠ `approved`, or `approved_by: lead`). The guard doesn't apply, same as today.
- **Lead off.** No check and no `git log`, same as today.
**After an intentional edit**: the error's `why` keeps SPEC-004's text "SPEC-003 changed after you approved it" and adds ": revert the edit, or set it to draft and approve it again". The runbook recommends reverting. If you re-approve, commit `draft` and then `approved` back to back before running `/speclane:next`. In between, the lead could re-check the draft and `approve --lead` it.

### Decision 2: Ask-tier path: document it and keep the check

**Context**: The task allowed either documenting how the lead drafts a Proposed ADR, or relaxing `decision --tier ask`.
**Options Considered**:
1. **Relax the check** (`--tier ask --adr none` opens the question with no ADR). Cheaper for spec-level asks. But ADR-0006 decision 5's third tier says "The lead writes a new Proposed ADR", and the question would then point at a sentence instead of a document you accept or reject. A spec-level ask isn't literally in decision 5's table, but next's "Lead decisions" already routes every change to an approved spec through `--tier ask`.
2. **Document the path and keep the check.** The script already expects it: `decision()` stages the ADR with `decisions.md` and `questions.md` in one commit (`item_records.py:599`). `test_ask_opens_a_question_and_waits` covers an untracked, just-written ADR.
**Decision**: Option 2. One script change: the refusal message.
**Rationale**: It matches the accepted ADR and the script as built. The gap is in the instructions, the template and one misleading message. Cost: spec-level asks produce short repo ADRs (listed under "Needs your decision").
**What the lead does** (init lead step 4, next "Lead decisions", runbook):
1. Pick `NNNN`: one more than the highest four-digit number used by any `NNNN-*.md` in the repo's `docs/adr/` **or** anywhere under the item's `docs/`. `resolve_entries` looks in the item's `docs/` first, so a number used there would resolve to the wrong file.
2. Copy `${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md` to `docs/adr/NNNN-<slug>.md` at the repo root (create the folder if missing). Fill it in, keeping `- **Status:** Proposed`.
3. Run `decision --tier ask --adr ADR-NNNN --text …`. It commits the ADR, the decision line and the question together.
4. Stop. If `decision` refuses, delete the ADR file it wrote (it is untracked), print the refusal and stop.
5. Never edit an existing ADR.
**Your answer**: to accept, set the ADR's status to `Accepted`. To reject, set it to `Rejected`. Either way it is no longer `Proposed`, so a later `--tier ask` can't reuse it. The template's comment lists the statuses.
**Template**: title `# ADR-{NNNN}: {Title}`. Header lines in the `- **Key:** value` form: `- **Status:** Proposed`, `- **Date:** {YYYY-MM-DD}`, `- **Spec:** {SPEC-ID or N/A}`. Below them, an HTML comment listing the other statuses (`Accepted`, `Rejected`, `Superseded by ADR-NNNN`, `Deprecated`) and the optional `- **Tier:** ask` line.
**Message**: when the ADR resolves but has no parseable status, `decision` says "ADR-0009 has no `- **Status:**` header line" instead of "is not a file".

### Decision 3: An accepted ask-tier ADR counts as satisfied for `--until`, while unchanged

**Context**: The approved lead-ownership plan (Decision 7, built as SPEC-010) counts accepted ask-tier ADRs as "touched". That is what makes stop 4 fire on every pass. You have decided on the ADRs in `accepted_files`. But nothing pins their content: `_readme_pinned` pins only the README's type and waivers.
**Options Considered**:
1. **Remove accepted ADRs from `lead.ask_tier`.** This loses information, and existing tests assert what `ask_tier` contains.
2. **Add `lead.ask_tier_open`.** It holds the entries of `ask_tier` except accepted files whose content is unchanged since the decide record's commit.
**Decision**: Option 2.
**`ask_tier_open` rule**: an ask-tier ADR is **settled** when its resolved path is one of the resolved `accepted_files` paths **and** both of these match that file at the commit that last touched `phases/decide.md` (the sha `_readme_pinned` already finds): its committed version at HEAD (`git diff --quiet <sha> HEAD -- <path>`) and its working-tree copy. Every other ask-tier ADR, accepted-but-changed or cited-and-not-accepted, is **open**. Files are compared by resolved path, so `ADR-0009` cited in a spec and `docs/adr/0009-x.md` in `accepted_files` are the same ADR. `ask_tier_open` is `[]` on every return path of `lead_status`, including off and failure.
**Safety**: specs that cite an ask-tier ADR stay yours to approve whether you accepted the ADR or not: `lead_approvable()` refuses them with "cites ask-tier ADR-NNNN". The `approve` row then reads `waiting-on-human`, and the loop stops at §3e stop 2. Specs that don't cite it are lead-approvable, as they already are in single-step `/speclane:next`. This is the reversal named under "Needs your decision".
**Stop 4 text**: "`lead.ask_tier_open` is non-empty: stop and name those ADRs. Each one is yours to decide: an accepted one that changed needs your acceptance again (`--redo decide`), and a cited one you haven't accepted needs adding to `accepted_files` (`--redo decide`)."
**ADR text**: ADR-0006 is not edited (changing an ADR is yours). The runbook and the CHANGELOG state the refinement.

---

## Architecture

### Files

```
scripts/item_state.py              SPEC-001 changed_hand_approvals (+ why suffix); SPEC-003 lead_status/reconcile ask_tier_open
scripts/item_records.py            SPEC-002 decision(): refusal message for an unparseable status
tests/scripts/test_item_state.py   SPEC-001, SPEC-003 cases
tests/scripts/test_item_records.py SPEC-002 end-to-end case with the real template; message case
skills/init/SKILL.md               SPEC-002 lead step 4
skills/init/adr-template.md        SPEC-002 4-digit id, `- **Key:** value` header, status comment
skills/next/SKILL.md               SPEC-002 Lead decisions + both lead allow-lists (:22, :108); SPEC-003 §3e stop 4
docs/runbook.md                    SPEC-001 hand-approval bullet; SPEC-002 ask path; SPEC-003 --until line
tests/static_test.py               SPEC-002 (both allow-lists, init step 4), SPEC-003 (stop 4) text assertions
CHANGELOG.md                       each spec, under Unreleased
```

### Key Interfaces

```python
def changed_hand_approvals(root, item_abs, specs) -> list[str]   # signature unchanged; Decision 1's run rule

def lead_status(...) -> {'on', 'why', 'leadable', 'accepted', 'ask_tier', 'ask_tier_open'}
    # reconcile() extends ask_tier and ask_tier_open with cited ADRs under Decision 3's rule
```

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | Hand-approval baseline is the approval's first commit | P0 | — |
| SPEC-002 | Lead path to a Proposed ADR for ask-tier decisions | P1 | SPEC-001 |
| SPEC-003 | Accepted ask-tier ADRs don't stop until-finalize | P1 | SPEC-002 |

The dependencies only order edits to shared files (`docs/runbook.md`, `CHANGELOG.md`, `skills/next/SKILL.md`, `tests/static_test.py`, `scripts/item_state.py`).

- **SPEC-001 Hand-approval baseline is the approval's first commit**: `scripts/item_state.py`, `tests/scripts/test_item_state.py`, `docs/runbook.md`, `CHANGELOG.md`. With lead on, `state: error` and `why` containing "SPEC-001 changed after you approved it" for:
  - a body edit left **uncommitted**;
  - a body edit **committed** with `status: approved` kept (this case fails before the change);
  - the same with `approved_by: human` on the spec;
  - approve, commit; execute-style `skipped` with a body edit, commit; `approved`, commit.
  No error for:
  - a frontmatter-only commit;
  - re-approval through `draft` (approve, commit; `draft` + body edit, commit; `approved`, commit);
  - re-approval through `blocked`;
  - a lead approval made yours (`approved_by: lead`, commit; remove it, commit; no body change since);
  - an empty run (draft committed, approval uncommitted);
  - lead off with a committed body edit.
  Also:
  - a side branch that commits a body edit to the approved spec, merged with `--no-ff`, is an error;
  - `why` ends with "revert the edit, or set it to draft and approve it again";
  - the walk uses `--first-parent`.
- **SPEC-002 Lead path to a Proposed ADR for ask-tier decisions**: `skills/init/SKILL.md`, `skills/init/adr-template.md`, `skills/next/SKILL.md`, `scripts/item_records.py`, `tests/scripts/test_item_records.py`, `docs/runbook.md`, `tests/static_test.py`, `CHANGELOG.md`.
  - Init lead step 4 and next "Lead decisions" give Decision 2's five steps, with the template at `${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md`.
  - Both next allow-lists (`:22`, `:108`) add "a new Proposed ADR under `docs/adr/` for a `--tier ask` decision". The static test asserts it on both lines.
  - Template: `# ADR-{NNNN}:`, the `- **Status:** Proposed` line exactly, `- **Date:**`, `- **Spec:**`, and the status comment.
  - End-to-end test: copy the real template to `docs/adr/0009-x.md` and replace only its `{…}` placeholders. Then `decision --tier ask --adr ADR-0009` exits 0, and one commit holds the ADR, `decisions.md` and `questions.md`.
  - An ADR with a blockquote status header gives "has no `- **Status:**` header line".
  - Runbook "Lead mode" describes the path, accept/reject by status, and the numbering rule with its cross-branch risk.
- **SPEC-003 Accepted ask-tier ADRs don't stop until-finalize**: `scripts/item_state.py`, `tests/scripts/test_item_state.py`, `skills/next/SKILL.md` §3e stop 4, `tests/static_test.py`, `docs/runbook.md`, `CHANGELOG.md`.
  - `ask_tier_open` is a list on every `lead_status` return, including lead off and failure.
  - Accepted ask-tier ADR, unchanged: in `ask_tier`, not in `ask_tier_open`.
  - The same ADR edited and committed after the decide commit: in `ask_tier_open`. Edited but uncommitted: also in `ask_tier_open`.
  - Cited and not accepted: in both lists.
  - Accepted by path and cited by id: not in `ask_tier_open`.
  - A spec citing an accepted ask-tier ADR is still held ("cites ask-tier"), and `approve` is `waiting-on-human`.
  - Stop 4 reads Decision 3's text, and the static test matches.
  - Runbook `--until` line: "touches an ask-tier ADR you haven't accepted, or one that changed since you accepted it".

### Lanes (advisory)

| Lane | Specs (in order) | Depends on lanes |
|------|------------------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003 | — |

One lane, `default` model: the specs share files, and none of them is mechanical.

---

## Execution Order

```
Lane A: SPEC-001 → SPEC-002 → SPEC-003
```

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| SPEC-001 flags a spec you edited on purpose after approval, which passed before | That is the bug being fixed. The `why` and the runbook give the way out. Only lead-on items run the guard, and no project has lead mode on. |
| Merged history interleaves commits | `--first-parent` walk, plus a side-branch test. |
| Renamed spec files end the walk early | Same as today (`git log -- <path>` doesn't follow renames). Joins the deferred rename gap. |
| `ask_tier_open` drops a stop that the approved plan's Decision 7 had | Named under "Needs your decision". Specs that cite the ADR stay yours, and the ADR's content is pinned to your acceptance. |
| ADR numbers collide across parallel branches | Documented. The numbering rule covers the repo and the item on this branch. |
| Acceptance criteria written against the local `main` ref (lesson from #17) | Criteria and tests use temporary repos or the lane merge base, never `main`. |

---

## Rollout and rollback

- No record format changes. `lead.ask_tier_open` is a new output key. The template change affects only ADRs written after this change.
- Lead mode is opt-in, and no project has it on. Items with lead off see no behaviour change. The only change visible with lead off is the `decision` message, and `decision` is a lead command.
- **Rollback**: `git revert -m 1 <merge commit>` on `main`. Nothing else to undo.

---

## Changes from review (revision 1 → 2)

- Decision 1: execute-only statuses continue the run; `approved_by: human` counts as a hand approval; `--first-parent`; empty-run case; side-branch, `skipped` and `approved_by: human` criteria; recovery guidance. Cost note moved to the deferred list.
- Decision 2: plugin-root template path; numbering rule covers the item's `docs/`; cleanup on refusal; accept/reject by status; 4-digit template id; exact status line; both allow-lists; end-to-end test with the real template in `tests/scripts`; `decision` message fix (the one script change).
- Decision 3: accepted ADRs pinned to the decide commit; reversal of the approved Decision 7 named for your approval; stop 4 says how to clear each case; cited, unaccepted ADRs deferred as an open question.

---

## Success Criteria

- [ ] All specs done and converged
- [ ] `tests/run.sh` exits 0
- [ ] `claude plugin validate .` exits 0
- [ ] Finalize passes; an independent check of the PR diff against each spec's criteria passes
- [ ] PR merged with a merge commit (never squash)
