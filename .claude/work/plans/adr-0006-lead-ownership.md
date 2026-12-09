# Implementation Plan: ADR-0006 lead ownership after doc-set acceptance

> **Goal**: Build ADR-0006: a recorded doc-set acceptance lets a lead session own `spec` and `approve` on opted-in item types, behind script guards, with every lead decision logged.
> **Status**: Revision 5, which adds the `deferred` spec status you approved (Decision 18, lane D). It still waits for your confirmation of `reopen --lead` (Decision 17). Revisions 2 and 3 were approved on 2026-12-08: revision 2 approved with `--until finalize` kept; revision 3 adds your decision that the lead can update specs (Decisions 13, 17); revision 4 closes the holes an independent review of revision 3 found (see "Review of revision 3"). Build gated on the parallel-lanes merge.
> **Created**: 2026-12-08
> **Base**: `origin/main` at `46d9704` (release 0.2.0). Line references below are at that commit (checked by the reviewers).
> **Hard prerequisite**: the parallel-lanes work item (branch `claude/vigorous-raman-628493`) is merged to `main` before `/speclane:init` runs on this plan. See Execution Order and Risks.
> **Inputs**: [ADR-0006](../../../docs/adr/0006-lead-owns-delivery-after-doc-set-acceptance.md) (Accepted 2026-12-08) · [ADR-0002](../../../docs/adr/0002-built-in-phases-configurable-flows.md) decision 3 · [ADR-0003](../../../docs/adr/0003-repo-is-the-system-of-record.md) decision 2 · [ADR-0005](../../../docs/adr/0005-board-is-a-view-and-an-answer-source.md) decision 5 · [design](../../../docs/work-item-flows/design.md) §3.2, §3.4, §3.5, §4.2, §5
> **Review**: [`.claude/work/reviews/adr-0006-lead-ownership-review.md`](../reviews/adr-0006-lead-ownership-review.md); resolution at the end of this plan.

---

## Problem Statement

### Current State

- **Acceptance lives in conversation.** The `decide` record carries one key, `files` (`scripts/item_state.py:43`). Nothing in the repo says you accepted a doc set, so nothing can check it.
- **`spec` is always yours for `feature`, `refactor` and legacy.** `SPEC_BY_HUMAN` (`scripts/item_state.py:67`) makes the phase `waiting-on-human` with the hint "run /speclane:init" (`:73`, `:311-314`). `/speclane:init` sets `disable-model-invocation: true` (`skills/init/SKILL.md:5`).
- **`approve` is always yours.** Its actor is `human` (`scripts/item_state.py:46`). No spec records who approved it.
- **Config refuses anything but `waive` and `run`** under `flows.<type>` (`scripts/item_state.py:166-175`; error texts at `:168` and `:173`). The schema matches (`schema/speclane.schema.json:219-241`, "Only waive and run for now").
- **`/speclane:next` hands every human phase back** (`skills/next/SKILL.md:90`). It may not write item files (`:19`, `:98`) and has no `Write`, `Edit` or `Agent` tool (`:6-11`). It loops only under `run: until-waiting` (`:96`).
- **`decide` and `review` are not built** (`skills/next/SKILL.md:94`); plan phase 6 brings them. A human `decide` record can be written by hand with `item_records.py write <item> decide --by human files=…` (`scripts/item_records.py:113-145`), the path ADR-0006 names. A `review` record can be written the same way.
- **Board answers are not imported yet.** ADR-0005 decision 5 fixes the `source: board` continuation line; no code writes it.

### Desired State

On a project that sets `flows.feature.lead: true` (or `flows.refactor.lead: true`), once you have written a passing `decide` record with `accepted_by: human`:

- `item_state.py` reports `spec` (feature, refactor) and `approve` (feature only) as `active`, owned by the lead, and says why lead mode is off when it is off.
- `/speclane:next` runs `item_records.py lead-check`, stops on failure, follows `/speclane:init`'s guarded `--lead` mode, and approves traced, hand-off-clean specs with `item_records.py approve --lead`.
- Each approval says who gave it (`approved_by: lead`; no key means you).
- The lead can update its draft specs, re-checked by the hand-off check each time, and reopen specs it approved with `item_records.py reopen --lead`.
- Each lead decision is in `{item}/decisions.md`, written by a script and committed; a change that is yours stops that phase with an open question.
- `/speclane:next {item} --until finalize` loops the item and stops before finalize, at any gate of yours, on any board-imported answer before a phase acts on it, and on any ask-tier ADR.
- A spec you deliberately leave unbuilt can be `deferred` (Decision 18). Execute skips it, specs that depend on it wait and name it, and finalize's done gate passes with it listed in the validation report. This applies with or without lead mode.
- Projects that don't opt in to lead mode see no change in behaviour, and every existing test still passes.

---

## Design Decisions

### Decision 1: Build all of ADR-0006 now; a feature needs a real `review` record

**Context**: ADR-0006's Consequences say `decide` and `review` aren't built until plan phase 6, "so this ADR can't take effect before then". Revision 1 proposed waiving `review` to reach lead mode early. Both reviewers flagged that as policy the ADR doesn't make: row 5 moves blocker resolution to the lead, it doesn't drop review.
**Options Considered**:
1. **Build now; lead mode refuses a feature whose `review` is waived** - refactor (no review phase) is usable at once; a feature becomes usable when `review` is recorded, by hand today or by plan phase 6.
2. **Build now and document waiving `review`** - usable on features today, but removes a check the ADR keeps.
3. **Wait for plan phase 6** - nothing built twice, but the guards sit unbuilt while phase 6 waits on Q4.
**Decision**: Option 1. `lead_status()` gives `on: false`, "lead mode needs a review record; review is waived for this item", for a feature with `review` waived (config or README).
**Rationale**: It follows the ADR's text: lead mode takes effect for features once review exists. The guards, records and `approved_by` don't depend on how decide and review get automated. Row 5 (the lead resolves review blockers) has no review phase to attach to, so it is scoped into plan phase 6, not built here.

### Decision 2: Acceptance keys are optional, validated when present

**Context**: ADR-0006 decision 1 adds `accepted_by: human` and `accepted_files` to `decide`, and says non-opted projects see no change.
**Decision**: Optional output keys. `item_records.py write` refuses, with nothing written: `accepted_by` with any value but `human`; `accepted_by` without `--by human`; either key on a `--fail` record; `accepted_by` without a non-empty `accepted_files` (or the reverse); either key on any phase but `decide`; an `accepted_files` or `files` entry that doesn't resolve (Decision 3); an accepted ADR whose `Status` line isn't `Accepted` (design §3.2 row 4's exit check).
**Rationale**: Required keys (`LIBRARY` row) would change the decide record for every project. `--by human` keeps `checked_by` and `accepted_by` coherent; it's still a convention, backed by the commit (ADR-0006 decision 4).

### Decision 3: `files` / `accepted_files` format and resolution

**Context**: Record values are single quoted strings (`scripts/item_records.py:46-48`, `:140`). The doc set lives in the item's `docs/` (design §3.6); repo ADRs live in `docs/adr/`.
**Decision**: Both keys are comma-separated lists. A path entry is relative to the item folder (as finalize's `report` is, design §3.5), normalised, and must be a file inside it. An `ADR-NNNN` entry resolves to the first match, in sorted order, of `{item}/docs/**/NNNN-*.md`, then `{root}/docs/adr/NNNN-*.md`. Entries compare by resolved path, so `docs/plan.md` and `./docs/plan.md` are one entry. One helper, `item_state.resolve_entries(root, item_abs, value) -> (resolved, unresolved)`, serves the writer and the checkers. It never raises.

### Decision 4: Lead mode needs full acceptance until Q16 is settled

**Context**: ADR-0006 Q16 leaves partial acceptance open.
**Decision**: Lead mode is on only when every resolved entry of `files` is in `accepted_files`. `lead-check` names the unaccepted entries.
**Rationale**: Decision 5 of the ADR sends a tie to the higher tier. When Q16 settles, this is one predicate in `lead_status()`.

### Decision 5: Two shared functions in `item_state.py`

**Context**: Reconcile, `lead-check` and `approve --lead` must agree. Revision 1 shared item-level qualification but left the per-spec checks unnamed, so reconcile could report `approve` active while `approve --lead` refused.
**Decision**:
- `lead_status(root, item_abs, cfg, typ, records) -> {on, why, accepted, ask_tier}`. Checks in order: the type's flow has `decide`; `flows.<type>.lead` is `true`; a feature's `review` is not waived (Decision 1); a `decide` record with `exit: pass`; `accepted_by: human`; full acceptance (Decision 4); every entry resolves. `ask_tier` lists the ask-tier ADRs among accepted entries and ADRs that specs cite (Decision 7). **Never raises**: any failure is `on: false` with a `why`.
- `lead_approvable(root, item_abs, lead, specs) -> {spec_id: reason | None}`, for draft specs. Checks: status `draft`; trace (Decision 8); hand-off check (Decision 9); not under an ask-tier ADR.
- `reconcile()` adds `lead` to its output and uses both. `lead-check` prints `lead_status()`; `approve --lead` refuses on any non-`None` reason from `lead_approvable()`.

### Decision 6: What `item_state.py` reports

**Decision**:
- **Lead on, `spec`** (feature, refactor): `state: active`, `actor: lead`, `why: "lead: run lead-check, then init --lead"`.
- **Lead on, `approve`** (feature): `active`, `actor: lead`, when every draft is approvable; otherwise `waiting-on-human`, `why` naming each spec and its reason ("approve by hand: SPEC-003 (cites ask-tier ADR-0009)").
- **Refactor `approve`**: always `waiting-on-human` (ADR-0006 decision 2).
- **Lead configured but off**: the human hint names why. `decide`: "write the decide record: `item_records.py write {item} decide --by human files=… accepted_by=human accepted_files=…`". `spec`: "lead mode off ({why}): run /speclane:init {slug}".
- **Acceptance revoked:** with lead off, a spec still at `status: approved` with `approved_by: lead` holds `approve` at `waiting-on-human`: "approved by the lead without a current acceptance: approve by hand (remove approved_by) or restore the decide record". Specs past `approved` (committed, done) are not reopened.
- **Output shape**: every item gains `lead` (`{on: false, why: "not opted in"}` when off) and `board_answers` (SPEC-010); lead-owned phases add `actor`. No other key or value changes for items with lead off and no `approved_by: lead` spec.
**Rationale**: `/speclane:next` dispatches on `state` (`skills/next/SKILL.md:85-94`), so the lead path needs `active`. The inbox and `/speclane:status` then show it as ready to run, not as waiting on you.

### Decision 7: Ask-tier detection

**Context**: Until Q15 settles, an ADR is ask-tier only if its header says `- **Tier:** ask` (ADR-0006 Consequences).
**Decision**: An ADR file is ask-tier when a line before its first `## ` matches `^- \*\*Tier:\*\* ask\b`. A spec is under an ADR when `ADR-NNNN` is cited, and resolves (Decision 3), in any of: the spec's current text; any committed version of the spec file (`git log --branches --remotes -p -- <spec path>`); or the accepted plan's row and Scope bullet for that spec id. Taking the union means that editing a citation out of a draft can't move a spec out from under an ask-tier ADR. An item touches an ask-tier ADR when an accepted ADR or a cited ADR is ask-tier.

### Decision 8: In `--lead` mode init drafts from the accepted plan, and the trace checks id and title

**Context**: Reviewers found the revision 1 trace nearly tautological: init's existing-item mode drafts from `docs/design.md` (`skills/init/SKILL.md:47`) and numbers specs itself, so any `SPEC-001..N` would match a plan table by id.
**Decision**:
- **The accepted plan** is the one `accepted_files` path whose file has a `## Specification Breakdown` table (the `/speclane:plan` template, `skills/plan/plan-template.md:49`). None, or more than one: lead mode is off ("no single accepted plan with a Specification Breakdown").
- **In `--lead` mode, init's source is that plan** (plan-file mode), and init keeps the plan's spec ids and titles.
- **Trace:** a spec traces when its `id` is a row of that table and its `title` equals the row's Title (case- and whitespace-insensitive).
- **Reading of the ADR:** "trace to a phase of the accepted plan" is read as "a row of the accepted plan's Specification Breakdown". This is a lead decision under ADR-0006 decision 5's second tier; it is flagged in the PR for your approval.

### Decision 9: The hand-off gate needs a positive, content-bound signal

**Context**: Reviewers found two holes: a report with `## Unparsed output` has no Blockers table, so "no Blockers row" passed every spec; and mtime comparisons break after checkout, rebase, or a failed commit's rollback (`scripts/item_records.py:84-91` rewrites files).
**Decision**: In `--lead` mode init doesn't write `reports/handoff-check.md` itself. It saves the agent's final JSON block to a temporary file and runs `item_records.py handoff-record {item} --json <file>`. That script writes the report in init's step 5 format and adds `**Round**: N` and `**Checked**: SPEC-001=<hash>, …` for **every** draft. The hash is `git hash-object --no-filters` of the whole spec file, frontmatter included. The script commits the report and every draft together. A spec passes the gate when: the report has no `## Unparsed output`; the spec id is on the `**Clean**:` line, or appears only in Warnings or Notes; and its current `git hash-object` equals its `**Checked**` hash. `approve --lead` writes `approved_by`, which changes the hash; that is fine, because the gate applies only to drafts. `reopen --lead` restores the draft's bytes, so an unedited reopened spec needs no new check.
- **What this guards:** the lead can't change a draft after its check without `approve --lead` refusing it. The lead could still fabricate the JSON it passes in. Like every guard in ADR-0006 decision 4, this one catches mistakes, not intent. The report's commit, next to the drafts it covers, is what review reads.
- **Rounds:** `**Round**` counts `handoff-record` runs since the item's last `approve --lead` commit (or since the spec phase began). At round 3 with blockers left, the item reads `waiting-on-human`: "hand-off blockers after 3 rounds: …".

### Decision 10: `approve --lead` is a guarded, all-or-nothing writer

**Decision**: `item_records.py approve --lead <item> <spec>...` refuses (exit 1, `errors[]`, no file changed) unless: `lead_status().on`; type `feature` (refactor: "approvals stay yours for refactor"); reconcile reports `phase: approve`, `state: active`; `st.elsewhere()` is `None` (as every existing writer checks, `scripts/item_records.py:178-181`, `:251`, `:266-268`); the branch is not under `speclane/` (parallel lanes' lane branches); and `lead_approvable()` gives `None` for every named spec. A bare `approve` without `--lead` is refused ("you approve by hand").
Then, in one `commit_writes` (`scripts/item_records.py:70-96`): each spec's `status: draft` becomes `status: approved`, and `approved_by: lead` is inserted after the `status:` line; every other line is kept byte for byte. The commit holds the approved specs, `README.md`, `context/PLAN.md` and `reports/handoff-check.md` (init leaves them uncommitted today). Message: `chore(items): <slug> approve (lead) SPEC-001, SPEC-002`.
`main()` (`scripts/item_records.py:305-311`) is restructured so a subcommand can take flags before the item; the module docstring's Usage lists every command.

### Decision 11: `decisions.md` has a script writer, and the third tier stops the phase

**Context**: `/speclane:next` writes item files only through scripts (`skills/next/SKILL.md:19`). ADR-0006 decision 6 asks for a dated log; decision 5 row 3 says the lead writes a Proposed ADR and "only that phase waits".
**Decision**: `item_records.py decision <item> --tier fits|extends|ask --adr ADR-NNNN|none --text TEXT`:
- `fits` / `extends` append one line to `{item}/decisions.md` and commit it alone: `- 2026-12-08 · extends · ADR-0006 · [review] <text>`. `extends` and `--adr none` add `[review]`.
- `ask` requires `--adr` to name a file the lead just wrote with `Status: Proposed`. It appends the entry with `[yours]`, appends an open question to `questions.md` ("Q7: accept or reject Proposed ADR-0009 (<text>) (decision, <date>)"), and commits the three files together. `finish()` already turns the open question into `waiting-on-human` (`scripts/item_state.py:335-337`), so only that item's current phase waits.
- `--adr` must resolve (Decision 3), except `none`. The text is made one line as ADR-0005 decision 5 sanitises answers, and a leading `- [` is escaped.
- Refused on a `speclane/` branch and when `st.elsewhere()` is set (same reason as Decision 10).
- `item_records.py decisions <item>` prints a `### Decisions made` list (or `- none`) for PR bodies.

### Decision 12: `/speclane:next`'s lead path may write through init, with prompts accepted

**Context**: Both reviewers' critical finding: following init needs `Write`, `Edit` and `Agent`, which next lacks, and next's rules forbid writing item files. Under the default `workDir` (`.claude/work`), each `Write` or `Edit` asks for approval (design N6).
**Options Considered**:
1. **Add `Write`, `Edit`, `Agent` to next and scope its rules**: init's instructions run as written; you see approval prompts for the drafts unless your session allows them.
2. **Route every init write through a new `item_records.py` writer**: no prompts, but init's drafting moves into a script interface that the user-run init doesn't use, so two drafting paths.
**Decision**: Option 1. `allowed-tools` gains `Write`, `Edit`, `Agent`. `:19` and `:98` gain one exception: "on the lead path (init `--lead`, or a lead spec update under Decision 17), and then only draft spec files under `specs/`, the `## Specifications` and lanes tables of `README.md`, and `context/PLAN.md` of that item". `reports/handoff-check.md` is not in the exception: only `handoff-record` writes it in lead mode. README frontmatter is not in it either (Decision 17). The runbook says the drafts prompt under `.claude/` unless the session allows them.
**Rationale**: Option 2 is a second drafting path for one opt-in mode. The prompts are the same ones you see when you run init yourself; the waiting the ADR removes is starting init and approving, not the write prompts. Revisit if live use shows the prompts are the main wait.
- When next follows init, it treats `${CLAUDE_SKILL_DIR}` as `${CLAUDE_PLUGIN_ROOT}/skills/init` and `$ARGUMENTS` as `{item} --lead`.

### Decision 13: Init's `--lead` mode

**Decision**: `skills/init/SKILL.md` gains a "Lead mode (`--lead`)" section. Frontmatter is unchanged (`disable-model-invocation: true`, `user-invocable: true`).
- **Entry:** only with `{item} --lead` on an existing item folder. First command: `item_records.py lead-check {item}`; on exit 1, print `why` and stop with nothing written.
- **Source:** the accepted plan (Decision 8), plan-file mode, keeping its ids and titles.
- **Hand-off check and spec updates:** the lead may update its drafts (your decision, 2026-12-08). Each round of edits ends with one hand-off dispatch over **all** drafts, recorded with `item_records.py handoff-record` (Decision 9). After three rounds that still leave blockers, stop, waiting on you (the same three-round limit converge uses; the counter is Decision 9's `**Round**`). This overrides step 5's "don't fix the specs yourself" for lead mode only. Rules for updates are in Decision 17.
- **Step 6:** for a feature, `item_records.py approve --lead {item} <approvable drafts>`; print refusals. For a refactor, stop at drafts.
- The section states, verbatim: "Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself."

### Decision 14: `/speclane:next --until finalize` (ADR-0006 decision 7, marked Proposed in the ADR)

**Context**: Decision 7 of the accepted ADR is labelled "Proposed". It is built in its own spec (SPEC-010) so you can drop it alone.
**Decision**:
- **Entry:** `/speclane:next {item} --until finalize`; refused unless `lead-check` passes. Other `--until` values are refused.
- **Loop:** §3 a, b, then the stop checks, then c; repeated regardless of `run`.
- **Stop checks run between b and c on every pass, including the first**, first match wins:
  1. `phase: finalize`: "run `/speclane:finalize {item}` yourself" (the existing §3c row);
  2. `state` is `waiting-on-human`, `blocked`, `error`, `done` or `dropped`, or `elsewhere` is set;
  3. `board_answers` is non-empty and contains an answer not yet shown in this loop. At entry every listed answer counts as not shown. The loop prints each answer with its `answered_by` line and stops before §3c acts;
  4. `lead.ask_tier` is non-empty;
  5. no progress: phase and state are the same as after the previous pass.
- `item_state.py` gains `board_answers`: ids of answered questions whose continuation line contains `source: board`.
- The loop never pushes, opens a PR, merges, or rewrites history (ADR-0006 decision 7, ADR-0004).
**Rationale**: When the ADR-0005 importer lands it runs inside step a/b of a pass; checking before c is what "before any phase acts on it" needs. Stop 3 reads the file marker ADR-0005 fixes, so it holds whatever code writes it.

### Decision 15: Config: `lead` only for types with `decide`

**Decision**: `flows.feature.lead` and `flows.refactor.lead` accept `true`/`false` (default `false`). `lead` on `bug`, `chore` or `spike` is a pre-flight error ("flows.bug.lead: only feature and refactor have a decide phase"); a non-boolean is an error. Error texts at `scripts/item_state.py:168` and `:173` name `waive, run and lead`. The schema adds `$defs.flowLead`, a full copy of `flow` plus `lead: boolean` (`tests/check_examples.py`'s validator has no `allOf`), used by `feature` and `refactor`.

### Decision 16: Inbox copies can resolve repo ADRs

**Context**: For a branch no worktree holds, `checkout_for_reading()` (`scripts/item_state.py:431-448`) puts only `.claude/` and `{workDir}/` on disk, so `{root}/docs/adr/` is missing and lead state would differ by branch.
**Decision**: The keep list gains `docs/adr/`. The docstring (`:4-9`) and the function's comment say so. `lead_status()` never raises (Decision 5), so a missing ADR still gives `on: false`, not `state: error`.

### Decision 17: The lead can update specs (your decision, 2026-12-08; tightened in revision 4)

**Context**: Revision 2 let the lead fix drafts once, after a failed hand-off check. You decided that lead mode should be able to update specs. An independent review of revision 3 found ways an update could reach something you approved: README `type`, a citation edited out, a spec you deleted, a reopen during execute. Revision 4 closes them.
**Decision**: On an item where `lead.on` is true (feature or refactor):
- **Drafts the lead owns:** the lead may edit a draft while the item's phase is `spec`, or `approve` with `actor: lead`. Every round ends with `handoff-record` (Decision 9), so `approve --lead` refuses any spec edited after its check.
- **The `status:` line:** the lead never changes a spec's `status:` line by hand. Only `approve --lead` and `reopen --lead` move it on the lead path, and only `defer`/`undefer` (yours) set or clear `deferred` (Decision 18).
- **Drafts waiting on you:** once `item_state.py` lists a draft as waiting for your approval (every refactor draft after the lead's init run; a feature draft held for you under Decision 6), the lead doesn't edit it. A needed change goes through `decision --tier ask`. The runbook says your hand approval covers the text whose hash is on the `**Checked**:` line.
- **Specs the lead approved:** `item_records.py reopen --lead <item> <spec>...` sets `status: approved` back to `draft` and removes `approved_by: lead`. It updates the spec's row in the README `## Specifications` table in the same commit. It is all or nothing, and refuses unless:
  - reconcile reports `phase: approve`;
  - the spec has `approved_by: lead` and status `approved` (so not one you approved, and not `committed`, `done`, `blocked` or `skipped`);
  - no commit on any local or remote branch carries the exact trailer `Spec: <item>/SPEC-NNN` (`git log --branches --remotes --format=%H%x09%(trailers:key=Spec,valueonly)`, the match execute uses; `--all` would include the shared `refs/stash`);
  - no `refs/heads/speclane/<item>/*` lane branch exists;
  - lead is on, `elsewhere` is unset, and the session isn't on a `speclane/` branch.
  The code is the record: a change after code exists goes into a new spec.
- **Scope of an update:** an update keeps the spec's id and title equal to its plan row, or the spec stops tracing and needs you (Decision 8). Ask-tier is decided from every version of the spec and its plan row (Decision 7), so editing a citation out changes nothing. Each update is logged with `item_records.py decision` and tiered by ADR-0006 decision 5. An update that changes what the accepted plan or an accepted ADR says is `--tier ask`.
- **New specs:** the lead may add a draft only for a plan row whose spec file never existed (`git log --branches --remotes -- '{item}/specs/SPEC-NNN-*'` is empty). A row whose spec was deleted is untraced, so you approve its spec if one comes back.
- **README:** the lead edits only the `## Specifications` and lanes tables. `lead_status()` compares README `type` and `waivers` with their values at the decide record's commit. A difference turns lead mode off ("README type or waivers changed since your acceptance").
- **Your approvals:** reconcile reports `state: error` for a spec at `status: approved` without `approved_by` whose body differs from the last committed version that had `status: approved` ("SPEC-003 changed after you approved it"). Approvals you never commit aren't covered, so the runbook says to commit your approvals.
- **Needs your confirmation:** `reopen` moves a spec backwards. ADR-0003 and execute (`skills/execute/SKILL.md:24`) only know forward moves, and ADR-0006's Consequences justify only `approve --lead` writing frontmatter. The plan reads "the lead can update specs" as covering reopen; SPEC-011 adds a note to ADR-0006's Consequences saying so. If you don't want that, drop `reopen` (SPEC-006's second half) and the lead edits drafts only.
**Rationale**: Ownership of `spec` means the lead can correct its own drafts. Hash-bound, script-written checks, citation history and git-based guards keep each correction re-checked and visible. Your approvals, deleted specs and landed code stay out of the lead's reach.

### Decision 18: A `deferred` spec status, set only by you (revision 5; you approved it 2026-12-08)

**Context**: Parallel lanes' finalize stopped at its done gate, because SPEC-009 is deliberately left as a draft until the outbox exists, and finalize had to be scoped by hand. Finalize's gate passes only when every spec is `done` (`skills/finalize/SKILL.md:95-100`, exit 1 at `:129`). `item_state.py` passes `execute` only when every spec is `done` (`scripts/item_state.py:253-254`). `--until finalize` would hit the same wall. This decision is independent of lead mode and applies to every item.
**Options Considered**:
1. **A new status, `deferred`, set only by a script you run** - explicit, recorded in git, visible in every view; costs one status in execute's state script and the readers.
2. **Let finalize take a spec list or an `--except`** - no new state, but the exception lives only in one run, so `/speclane:next` and `--until` still see the item stuck at `execute`.
3. **Delete the spec and re-add it later** - no code, but it loses the spec's history and, under Decision 17, a re-added spec is yours to approve anyway.
**Decision**: Option 1.
- **Setting it:** `item_records.py defer <item> <SPEC-NNN> --reason TEXT` sets `status: deferred` and adds `deferred_reason: "<text>"` after the `status:` line. It updates the spec's README `## Specifications` row, and commits both files: `chore(items): <slug> defer SPEC-NNN`. The reason is required and made one line, as ADR-0005 decision 5 sanitises answers.
- **Which specs:** only a spec at `draft` or `approved`, with no commit on any local or remote branch whose exact `Spec` trailer is `<item>/SPEC-NNN` (the same match as Decision 17's reopen), no lane branch `speclane/<item>/*`, and `elsewhere` unset. A spec whose code landed can't be deferred: the code is the record.
- **Which types:** `feature`, `refactor` and legacy items. `bug` is refused, because its two specs are the fails-before/passes-after pair (ADR-0004). `chore` is refused, because its one spec is the whole item.
- **Clearing it:** `item_records.py undefer <item> <SPEC-NNN>` sets `status: draft`, removes `deferred_reason`, updates the README row and commits. It refuses once the item has a finalize `pass` record: start a new item for the deferred work, or `--redo finalize` first.
- **`approved_by` doesn't survive:** `defer` removes any `approved_by` line, so an undeferred draft carries no stale lead approval. A draft needs approval again (yours, or the lead's under Decision 10 when the spec traces).
- **Only you:** like `accepted_by: human`, this is a convention backed by the commit (ADR-0006 decision 4). The state script's pre-flight checks it: a `deferred` spec is an error unless it has a `deferred_reason`, its file matches HEAD, and the last commit that changed its `status:` line (`git log -1 -G'^status:' -- <spec>`) has the subject `chore(items): <slug> defer SPEC-NNN`. A hand-written `status: deferred`, from the lead or anyone, fails pre-flight. `defer` and `undefer` require `--by human`. Init, `/speclane:next` and the lead path never run them (an exact sentence in each skill, static-tested). `approve --lead` and `reopen --lead` refuse a deferred spec because it isn't `draft` or `approved`. Decision 17's lead edits cover drafts only, so a deferred spec is outside them.
- **Execute (state script):**
  - `deferred` joins `STATUSES`.
  - A deferred spec is never sent to the workflow.
  - It holds its dependents and later lane-mates, as a draft does. The output gains `heldBy: {SPEC-NNN: [deferred or blocked ids behind it]}`, so the summary names the deferred spec: "held behind deferred SPEC-009 (outbox not built)".
  - A trailer commit on a deferred spec leaves it `deferred` and adds a `changes` note, as a draft does today (`skills/execute/SKILL.md:142`). The reconcile branch at `:143-148` skips `deferred`, so `--write` never records its commits.
  - `done_lane` (`:179`) counts `deferred` as finished, so a lane after a lane that ends in a deferred spec still runs its unheld specs. Dependents of the deferred spec stay held through `held()`.
  - The §3 dirty-tree guard (`:173-174`) skips `deferred`, as it skips `draft` and `done`.
  - Parallel lanes' unreachable-commit block, which moves statuses back to `approved`, excludes `deferred`, as it excludes draft and blocked.
  - `deferred_reason` goes into the script's `specs` output (`:166-168`) and `item_state.reconcile`'s spec fields (`scripts/item_state.py:288-289`), so the views can show it.
  - The §4 print line and the §7 summary say "held behind a blocked, draft or deferred spec".
- **Item state:**
  - `approve` passes when every spec is approved, later, or `deferred`.
  - `execute` passes when every spec is `done` or `deferred` and at least one is `done`. Every spec deferred: `waiting-on-human`, "every spec is deferred: undefer one or drop the item".
  - A spec held only behind deferred specs gives `waiting-on-human`, `why` naming each deferred spec, its reason and the two ways out ("SPEC-010 waits on deferred SPEC-009 (outbox not built): defer SPEC-010 too, or undefer SPEC-009"), so the inbox shows it.
  - An item whose only unfinished specs are deferred moves on to `finalize`, so the inbox doesn't count deferred specs as waiting on you.
- **Finalize:**
  - The done gate passes a spec that is `deferred` with no trailer commit. A deferred spec with a trailer commit fails the gate, with the remedy: "SPEC-009 was deferred but has commits: undefer it, approve it, then execute".
  - Reviewer grouping and changed-file collection skip deferred specs.
  - The script's output gains `deferred: [{spec, reason}]`.
  - The validation report gets a `## Deferred specs` table (spec, title, reason).
- **Views:** `item_status.py` gives `deferred` its own class and shows `deferred_reason` in the note column. `/speclane:next`'s §4 report and the state hint name deferred specs.
- **Migration:**
  - Existing items are unaffected; none can contain `deferred` before this ships.
  - Parallel lanes' SPEC-009 is the first user: after this merges, `item_records.py defer .claude/work/items/parallel-lanes SPEC-009 --by human --reason "outbox writer not built (ADR-0005)"`.
  - That item's hand-scoped finalize report stays as it is.
  - The runbook says: don't defer a spec while execute runs on that tree.
  - **Rollback:** an older plugin treats `deferred` as an unknown status (pre-flight error), so `undefer` deferred specs before rolling back. The runbook says so.
**Rationale**: A deferral is a decision that should outlive one finalize run, and every reader (execute, item state, finalize, the views) has to agree on it. A status in the spec file, written by a script and committed, is the existing pattern for that (ADR-0003). Making it a user-only state keeps the lead from using it to step around a spec it can't finish.

---

## Architecture

### File Structure

```
scripts/
├── item_state.py      lead in load_config; resolve_entries(); lead_status(); lead_approvable(); reconcile() emits lead,
│                      actor, board_answers; hints; checkout_for_reading keeps docs/adr/
└── item_records.py    write validates accepted_*; lead-check; approve --lead; handoff-record; reopen --lead; decision; decisions; main() dispatch
skills/
├── init/SKILL.md      Lead mode (--lead) section; frontmatter unchanged
├── init/spec-template.md   status comment mentions approved_by
└── next/SKILL.md      allowed-tools + lead exception; §3c lead rows; §5 --until finalize
schema/speclane.schema.json   $defs.flowLead
docs/  config.md · runbook.md · work-item-flows/design.md (§3.2, §3.4, §3.5, §4.2, §5)
README.md · CHANGELOG.md (## Unreleased)
tests/scripts/test_item_state.py · test_item_records.py · test_item_status.py · tests/static_test.py
```

```
you: item_records.py write <item> decide --by human files=… accepted_by=human accepted_files=…
                          │  (the commit shows who and when)
/speclane:next ─► item_state.py ─► lead_status() + lead_approvable() ─► spec/approve: active (lead)
      │                                   ▲              ▲
      ├─► item_records.py lead-check ─────┘              │
      ├─► Read init SKILL.md, follow `{item} --lead` ─► drafts from accepted plan, handoff-check, **Checked** hashes
      ├─► item_records.py approve --lead ────────────────┘  (one commit, all or nothing)
      └─► item_records.py decision ─► decisions.md (+ questions.md for tier ask) ─► PR "Decisions made"
```

### Key Interfaces

```python
# scripts/item_state.py
def resolve_entries(root: str, item_abs: str, value: str) -> tuple[list[dict], list[str]]:
    """'docs/plan.md, ADR-0007' -> ([{'entry', 'path'}...], [unresolved entries]). Never raises."""
def is_ask_tier(adr_path: str) -> bool
def accepted_plan(resolved: list[dict]) -> str | None      # the one file with '## Specification Breakdown'
def plan_rows(plan_path: str) -> dict[str, str]            # {'SPEC-001': 'Title', ...}
def handoff(item_abs: str) -> dict                         # {'unparsed': bool, 'clean': set, 'blockers': set, 'checked': {id: hash}}
def lead_status(root, item_abs, cfg, typ, records) -> dict # {'on', 'why', 'accepted', 'ask_tier'}; never raises
def lead_approvable(root, item_abs, lead, specs) -> dict   # {spec_id: reason | None}
# reconcile() output gains: lead, board_answers ['Q3', ...]; lead-owned phases add actor: 'lead'

# scripts/item_records.py  (CLI; JSON out; exit 0 ok, 1 refused/error with errors[])
#   lead-check <item>
#   approve --lead <item> <SPEC-NNN>...
#   reopen --lead <item> <SPEC-NNN>...     (lead-approved, uncommitted specs back to draft)
#   handoff-record <item> --json FILE      (lead mode: writes and commits reports/handoff-check.md with hashes)
#   defer <item> <SPEC-NNN> --by human --reason TEXT   /   undefer <item> <SPEC-NNN> --by human   (yours only)
#   decision <item> --tier fits|extends|ask --adr ADR-NNNN|none --text TEXT
#   decisions <item>
```

```yaml
# phases/decide.md (written by you with --by human)
phase: decide
exit: pass
checked_by: "human"
files: "docs/prd.md, docs/design.md, docs/plan.md, ADR-0007"
accepted_by: "human"
accepted_files: "docs/prd.md, docs/design.md, docs/plan.md, ADR-0007"

# spec frontmatter after approve --lead
status: approved
approved_by: lead
```

---

## Specification Breakdown

<!-- One spec = one commit. Acceptance commands run from the repo root; tests use the scratch-repo helpers in tests/scripts. -->

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | Config flows lead setting | P0 | — |
| SPEC-002 | Decide acceptance keys | P0 | SPEC-001 |
| SPEC-003 | Lead status and spec phase | P0 | SPEC-002 |
| SPEC-004 | Lead approvable specs | P0 | SPEC-003 |
| SPEC-005 | Lead-check and approve --lead commands | P0 | SPEC-004 |
| SPEC-006 | Hand-off record and reopen commands | P0 | SPEC-005 |
| SPEC-007 | Decisions log commands | P1 | SPEC-006 |
| SPEC-008 | Init lead mode | P0 | SPEC-007 |
| SPEC-009 | Next lead path | P0 | SPEC-008 |
| SPEC-010 | Next until finalize | P1 | SPEC-009 |
| SPEC-011 | Lead mode docs | P1 | SPEC-010 |
| SPEC-012 | Deferred status in execute's state script | P0 | SPEC-011 |
| SPEC-013 | Deferred status in item state and views | P0 | SPEC-012 |
| SPEC-014 | Defer and undefer commands | P0 | SPEC-013 |
| SPEC-015 | Finalize gate accepts deferred | P0 | SPEC-014 |
| SPEC-016 | Deferred status docs and skill text | P1 | SPEC-015 |

### Scope and acceptance criteria (what each spec's tests check)

- **SPEC-001 Config flows lead setting** — `scripts/item_state.py` (`load_config`), `schema/speclane.schema.json`, `docs/config.md`, tests.
  - `{"flows": {"feature": {"lead": true}}}` and `{"refactor": {"lead": false}}` load; `item_state.py` exits 0.
  - `flows.bug.lead: true` exits 1 with `flows.bug.lead: only feature and refactor have a decide phase`; `flows.feature.lead: "yes"` exits 1 naming `must be true or false`.
  - `flows.feature.foo` exits 1 with an error naming `waive, run and lead`.
  - `tests/check_examples.check()` run on an inline config accepts `lead` under `feature`/`refactor` and rejects it under `bug`.
  - `docs/config.md` documents `lead` in the `flows` table with the ADR-0006 link; `git grep -n "Only waive and run" schema docs` prints nothing.
  - `tests/run.sh` passes.
- **SPEC-002 Decide acceptance keys** — `scripts/item_state.py` (`resolve_entries`, `is_ask_tier`), `scripts/item_records.py` (`write`), tests.
  - `write <item> decide --by human files=docs/a.md accepted_by=human accepted_files=docs/a.md` passes and the record has both keys.
  - Refused (exit 1, no record on disk, nothing staged): `accepted_by=lead`; `accepted_by=human` without `--by human`; with `--fail`; without `accepted_files`; `accepted_files` without `accepted_by`; `accepted_by` on `intake`; an unresolved entry (`docs/missing.md`, `ADR-9999`) in either key; `../x.md`; an accepted ADR whose Status is `Proposed`.
  - `ADR-0007` resolves to `{item}/docs/adr/0007-x.md` before `docs/adr/0007-y.md` at the root; with only the root one, to that. `./docs/a.md` and `docs/a.md` resolve to one entry.
  - `is_ask_tier` is true for a header line `- **Tier:** ask`, false when the line sits below the first `## `.
  - A decide record with only `files` still passes.
  - `tests/run.sh` passes.
- **SPEC-003 Lead status and spec phase** — `scripts/item_state.py` (`lead_status`, `accepted_plan`, reconcile `spec` row, hints, `checkout_for_reading` keep list), tests.
  - Lead on: a feature item (review recorded, no specs) reports `phase: spec`, `state: active`, `actor: lead`, `lead.on: true`; a refactor item likewise.
  - `lead.on` is false, with a `why` naming the missing piece, for: no config; `lead: false`; feature with `review` waived in config, and in README; no decide record; `exit: fail`; no `accepted_by`; `files` entry not accepted; unresolved entry; no single accepted plan. bug/chore/spike/legacy: `lead.on: false`. `lead_status` raises for none of these.
  - Lead configured but off: `decide`'s `why` contains `accepted_by=human`; `spec`'s `why` contains `lead mode off`.
  - `--inbox` reports the same `lead.on` for an item on a branch no worktree holds as in its worktree, with an `ADR-NNNN` entry resolved from the root `docs/adr/`.
  - Existing `test_item_state.py` and `test_item_status.py` cases pass unchanged; a new `test_item_status.py` case renders an item carrying `lead`.
  - `tests/run.sh` passes.
- **SPEC-004 Lead approvable specs** — `scripts/item_state.py` (`plan_rows`, `handoff`, `lead_approvable`, reconcile `approve` row, revocation), tests.
  - Drafts whose id and title match the accepted plan, listed on `**Clean**:` with matching `**Checked**` hashes, citing no ask-tier ADR: feature `approve` is `active`, `actor: lead`; refactor `approve` is `waiting-on-human`.
  - Each of these makes `approve` `waiting-on-human` with the spec id and reason in `why`: id not in the plan table; title differs; report missing; `## Unparsed output`; spec in Blockers; hash differs (spec edited after the check); spec cites an ask-tier ADR.
  - Warnings-only and Notes-only specs are approvable.
  - A spec whose committed history cited ask-tier `ADR-0009` stays under it after the citation is edited out; so does one whose plan row cites it.
  - A draft for a plan row whose spec file was deleted in history is untraced. A changed README `type` or `waivers` since the decide commit gives `lead.on: false`. A hand-approved spec whose body changed after its approving commit gives `state: error`.
  - With lead off, a spec at `approved` with `approved_by: lead` holds `approve` at `waiting-on-human`; a `committed` one does not reopen it.
  - `tests/run.sh` passes.
- **SPEC-005 Lead-check and approve --lead commands** — `scripts/item_records.py` (`main` dispatch, docstring, `lead-check`, `approve --lead`), tests.
  - `lead-check` exits 0 with `lead_status()` on a qualifying item and 1 with the same `why` for each SPEC-003 failure case.
  - `approve --lead <item> SPEC-001 SPEC-002` sets `status: approved` and `approved_by: lead`, keeps every other frontmatter line byte for byte, and makes one commit containing only the two specs, `README.md`, `context/PLAN.md` and `reports/handoff-check.md`.
  - Each refusal exits 1, names its reason, and changes no file: refactor; lead off; item not at `approve`/`active`; `elsewhere` set; on a `speclane/x/A` branch; any `lead_approvable` reason; unknown spec id; bare `approve` without `--lead`. One refused spec among several refuses the call.
  - A commit rejected by a hook leaves every spec as it was, and a retry after fixing the hook succeeds.
  - After `approve --lead`, execute's state script with `--write` keeps `approved_by: lead` (regression for parallel lanes' SPEC-003 promise).
  - `git grep -n "approved_by: lead" -- scripts` matches only `item_records.py`. `tests/run.sh` passes.
- **SPEC-006 Hand-off record and reopen commands** — `scripts/item_records.py` (`handoff-record`, `reopen --lead`, docstring), tests.
  - `handoff-record <item> --json f.json` writes `reports/handoff-check.md` in init's step 5 format plus `**Round**` and `**Checked**` for every draft (`git hash-object --no-filters`), and commits the report with every draft; unparsable JSON writes `## Unparsed output` and nothing is approvable. `**Round**` counts up per run and resets after an `approve --lead` commit.
  - `reopen --lead <item> SPEC-002` on an `approved` spec with `approved_by: lead` sets `status: draft`, removes the `approved_by` line, keeps every other frontmatter line byte for byte, updates the README Specifications row, and commits those two files only. The unedited spec is approvable again without a new check; once edited, `approve --lead` refuses it until `handoff-record` runs.
  - `reopen` refusals (exit 1, reason named, no file changed): no `approved_by: lead`; status `committed`, `done`, `blocked` or `skipped`; a `Spec: <item>/SPEC-002` trailer on any branch; a `speclane/<item>/A` branch exists; phase not `approve`; lead off; `elsewhere` set; session on a `speclane/` branch; unknown id; bare `reopen` without `--lead`. One refused spec refuses the call.
  - `tests/run.sh` passes.
- **SPEC-007 Decisions log commands** — `scripts/item_records.py` (`decision`, `decisions`), tests.
  - `decision <item> --tier fits --adr ADR-0006 --text x` appends `- <today> · fits · ADR-0006 · x` and commits only `decisions.md`.
  - `--tier extends` and `--adr none` add `[review]`; an unresolved `--adr` exits 1.
  - `--tier ask --adr ADR-0009` (a Proposed ADR) appends a `[yours]` entry and an open question, commits `decisions.md`, `questions.md` and the ADR file together, and the item reads `waiting-on-human`; with an `Accepted` ADR it exits 1.
  - `--text` with `\n`, `\r`, `\x85`, U+2028 becomes one line; a leading `- [` is escaped.
  - Refused on a `speclane/` branch and when `elsewhere` is set. `decisions <item>` prints `### Decisions made` and the entries, or `- none`.
  - `tests/run.sh` passes.
- **SPEC-008 Init lead mode** — `skills/init/SKILL.md`, `skills/init/spec-template.md`, `tests/static_test.py`.
  - Init's frontmatter keeps `disable-model-invocation: true` and `user-invocable: true` (static test).
  - The lead-mode section runs `item_records.py lead-check` before any `Write`/`Edit` (static test checks order), uses the accepted plan as source, lets the lead update drafts with one hand-off dispatch per round and stops after three rounds with blockers, rewrites the `**Checked**:` line each round, records each round with `item_records.py handoff-record` and never writes `reports/handoff-check.md` with `Write` or `Edit`, names `reopen --lead` for a lead-approved spec, calls `approve --lead`, and says refactor stops at drafts (static test greps each).
  - The section contains the exact sentence "Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself." (static test).
  - The template's `status:` comment names `approved_by: lead` and "no key = you".
  - `tests/run.sh` passes.
- **SPEC-009 Next lead path** — `skills/next/SKILL.md`, `tests/static_test.py`.
  - `allowed-tools` includes `Write`, `Edit` and `Agent`; `:19`'s and `:98`'s rules carry the lead-mode exception naming exactly draft spec files under `specs/`, the README `## Specifications` and lanes tables, and `context/PLAN.md`, and excluding `reports/handoff-check.md` and README frontmatter (static tests).
  - A §3c note for lead spec updates: edit only drafts the lead owns (Decision 17), end with `handoff-record`, and use `reopen --lead` for a lead-approved spec; never edit a draft waiting on you.
  - §3c row for `active`, `spec`, `actor: lead`: run `lead-check`, stop on exit 1, then `Read` `${CLAUDE_PLUGIN_ROOT}/skills/init/SKILL.md` and follow it with `${CLAUDE_SKILL_DIR}` as `${CLAUDE_PLUGIN_ROOT}/skills/init` and `$ARGUMENTS` as `{item} --lead` (static test: `lead-check` precedes the init read).
  - Row for `active`, `approve`, `actor: lead`: run `approve --lead` on the approvable drafts; print refusals.
  - The skill forbids writing `accepted_by`, names `item_records.py decision` (with `--tier ask` for a change that is yours) and `decisions` for PR bodies.
  - The "not built yet" row still names `decide` and `review` (phase 6).
  - `tests/run.sh` passes.
- **SPEC-010 Next until finalize** — `skills/next/SKILL.md`, `scripts/item_state.py` (`board_answers`), tests.
  - `item_state.py` reports `board_answers: ["Q3"]` when answered Q3 has a `source: board` continuation line, `[]` otherwise; an open question never counts.
  - The skill documents `--until finalize`: refused unless `lead-check` passes; other values refused; stop checks between §3b and §3c on every pass including the first; the five stops in Decision 14's order (static test asserts order).
  - `argument-hint` includes `--until finalize`; the section says the loop never pushes, opens a PR, merges or rewrites history.
  - `tests/run.sh` passes.
- **SPEC-011 Lead mode docs** — `docs/work-item-flows/design.md`, `docs/runbook.md`, `README.md`, `CHANGELOG.md`, and one-line notes in `docs/adr/0006-…md` and `docs/adr/0003-…md`.
  - Design §3.2 rows 4-7 name the opted-in actors and the decide keys; §3.4 lists `decisions.md`; §3.5 shows the decide record from Key Interfaces; §4.2 describes the lead path, lead spec updates, `reopen --lead` and `--until finalize`; §5 shows `flows.feature.lead`.
  - The runbook has a "Lead mode" section: opt-in; the full decide command with `--by human`; adding acceptance to an existing decide record needs `redo decide` (which deletes later records); commit your hand approvals; your approval covers the hash on the `**Checked**:` line; how the lead updates drafts and when it may `reopen`; a feature needs a review record; drafts prompt under `.claude/`; `decisions.md` and PR "Decisions made"; a hand-unblocked lead-approved spec keeps `approved_by: lead`; run `decision` from the session worktree; what stays yours (finalize, merge, ask-tier, refactor approval).
  - `README.md` lists lead mode; `CHANGELOG.md` `## Unreleased` names every new command and key.
  - ADR-0006 gains a dated note under Consequences: `reopen --lead` moves a lead-approved, uncommitted spec back to draft (your decision, 2026-12-08). ADR-0003 gets the same one-line note next to its ADR-0006 amendment.
  - `tests/run.sh` passes.

- **SPEC-012 Deferred status in execute's state script** — `skills/execute/SKILL.md` (state script, States table, §4 print line, §7 summary), tests in `tests/scripts/test_scripts.py`.
  - A `deferred` spec with a `deferred_reason`, clean against HEAD, whose last `status:` change is a `chore(items): <slug> defer SPEC-NNN` commit, passes pre-flight. It is never in the workflow input. Its dependents and later lane-mates are in `held`, and `heldBy` names it.
  - Pre-flight exits 1 for a `deferred` spec without `deferred_reason`, with uncommitted changes, or whose `status:` line was last changed by any other commit (a hand edit).
  - A trailer commit on a deferred spec leaves it `deferred` with a `changes` note, and `--write` doesn't record the commits.
  - A lane after a lane ending in a deferred spec gets its unheld specs in the input, not in `wouldSkip`.
  - Uncommitted edits in a deferred spec's `## Files` don't trip the dirty-tree guard. The `specs` output carries `deferred_reason`.
  - Existing execute harness and `test_scripts.py` cases pass unchanged; `tests/run.sh` passes.
- **SPEC-013 Deferred status in item state and views** — `scripts/item_state.py`, `scripts/item_status.py`, tests.
  - `approve` passes with approved plus deferred specs. `execute` passes with done plus deferred specs and at least one done. All deferred gives `waiting-on-human`, "every spec is deferred".
  - A spec held only behind a deferred one gives `waiting-on-human`, naming the deferred spec, its reason and both ways out.
  - An item whose unfinished specs are all deferred reports `phase: finalize`, `state: active`, so `--inbox` shows it as ready to run.
  - `item_status.py` renders `deferred` with its own class and shows `deferred_reason`.
  - Existing `test_item_state.py` and `test_item_status.py` cases pass unchanged; `tests/run.sh` passes.
- **SPEC-014 Defer and undefer commands** — `scripts/item_records.py` (`defer`, `undefer`, docstring), tests.
  - `defer <item> SPEC-009 --by human --reason "outbox not built"` on a draft (and on an approved spec) sets `status: deferred`, adds `deferred_reason`, removes any `approved_by`, keeps every other frontmatter line byte for byte, updates the README row, and commits those two files only.
  - `undefer <item> SPEC-009 --by human` sets `status: draft`, removes `deferred_reason`, updates the README row, and commits.
  - `defer` refusals (exit 1, reason named, no file changed): no `--reason` or an empty one; no `--by human`; status `committed`, `done`, `blocked`, `skipped` or already `deferred`; an exact `Spec: <item>/SPEC-009` trailer on any local or remote branch (a mention in a commit body doesn't count); a `speclane/<item>/*` branch; `elsewhere` set; a `bug` or `chore` item; unknown id.
  - `undefer` refuses a spec that isn't `deferred`, and refuses after a finalize `pass` record. A reason containing `\n` or U+2028 is stored on one line.
  - After `defer`, `approve --lead` and `reopen --lead` refuse the spec.
  - `tests/run.sh` passes.
- **SPEC-015 Finalize gate accepts deferred** — `skills/finalize/SKILL.md` (finalize script, report template), tests.
  - The finalize script exits 0 when every spec is `done` or `deferred` (no trailer commit), and its output lists `deferred: [{spec, reason}]`. It exits 1 when a deferred spec has a trailer commit, or when nothing is `done`.
  - Changed-file collection and reviewer groups exclude deferred specs.
  - The report template has a `## Deferred specs` table, filled from `deferred`, or omitted when it is empty.
  - The finalize script's gate tests in `tests/scripts/test_scripts.py` gain cases: one deferred spec, a deferred spec with a trailer commit (exit 1 with the undefer remedy), and nothing done.
  - `tests/run.sh` passes.
- **SPEC-016 Deferred status docs and skill text** — `skills/next/SKILL.md`, `skills/init/SKILL.md`, `skills/init/spec-template.md`, `docs/runbook.md`, `CHANGELOG.md`, `tests/static_test.py`.
  - The `status:` comment in `spec-template.md` lists `deferred` (yours, via `item_records.py defer`).
  - The runbook's State table and a "Deferring a spec" section cover the command, which specs can be deferred, not deferring during a run, undefer after finalize, what execute, `item_state` and finalize do, the migration (parallel lanes' SPEC-009) and the rollback (undefer first).
  - `/speclane:next` and init's lead section each contain the exact sentence "Never run `item_records.py defer` or `undefer`: deferring a spec is yours." (static tests).
  - `/speclane:next`'s §4 report names deferred specs. `CHANGELOG.md` `## Unreleased` lists the status and both commands.
  - `tests/run.sh` passes.

### Lanes (advisory)

<!-- /speclane:init re-derives lanes. Specs that share files sit in one lane or in dependent lanes, so parallel lanes' rule 6 never puts two of them in one wave. -->

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004, SPEC-005, SPEC-006, SPEC-007 | default | — |
| B | SPEC-008, SPEC-009, SPEC-010 | default | A |
| C | SPEC-011 | default | B |
| D | SPEC-012, SPEC-013, SPEC-014, SPEC-015, SPEC-016 | default | C |

- **Rule 1:** in-lane order follows `depends_on`. **Rule 2:** B depends on A (SPEC-008 → SPEC-007), C on B (SPEC-011 → SPEC-010), D on C (SPEC-012 → SPEC-011). **Rule 3:** SPEC-007, SPEC-010 and SPEC-011 are last in A, B and C. **Rule 4:** A → B → C → D is acyclic. **Rule 5:** no lane is purely mechanical, so every worker is `default`.
- **Shared files:** `scripts/item_state.py` (001-004, 010), `scripts/item_records.py` (002, 005, 006, 007), `tests/static_test.py` (008-010), `skills/next/SKILL.md` (009, 010, 016), `skills/init/` (008, 016), `docs/runbook.md` and `CHANGELOG.md` (011, 016), `skills/execute/SKILL.md` (012), `scripts/item_state.py` and `item_status.py` also in 013, `scripts/item_records.py` also in 014. Lane D comes after C, so it builds on the lead specs and documents both. Each pair shares a lane or sits in dependent lanes.
- **Why lane D is last:** the deferred status doesn't need lead mode, but its files overlap lanes A-C. The whole item merges as one PR, so running D last costs nothing at release and keeps every shared file in one chain.
- **Size:** each spec has at most 4 non-test files and at most 6 functional criteria, except SPEC-011 and SPEC-016. Both are docs-and-text sweeps over 6 files: SPEC-011 because two files get one-line ADR notes, SPEC-016 because it adds exact sentences to two skills. SPEC-004 and SPEC-005 split revision 1's heaviest specs.

---

## Execution Order

```
Prerequisite: parallel-lanes merged to main (claude/vigorous-raman-628493)
   │  bring this branch up to main; re-check line refs; then /speclane:init
   ▼
Lane A: SPEC-001 → 002 → 003 → 004 → 005 → 006 → 007
   ▼
Lane B: SPEC-008 → 009 → 010
   ▼
Lane C: SPEC-011
   ▼
Lane D: SPEC-012 → 013 → 014 → 015 → 016
```

1. **Hard prerequisite: parallel lanes is merged to `main`.** It changes `skills/init/SKILL.md`, `scripts/item_state.py`, `schema/speclane.schema.json`, `docs/config.md`, `docs/runbook.md`, `README.md`, `CHANGELOG.md`, `tests/static_test.py` and `tests/check_examples.py`, all of which this plan edits. Do not run `/speclane:init` on this plan before it merges.
2. After the merge, bring this plan's branch up to `main`, re-check every line reference here against the merged files (parallel lanes changes `scan()`, adds lane-helper heredocs to `skills/execute/SKILL.md`, and edits init), and fix the plan in its own commit.
3. `/speclane:init .claude/work/plans/adr-0006-lead-ownership.md` (you run it: this item has no `type`, so it follows the `legacy` flow and ADR-0006 doesn't apply to its own delivery). You approve the specs.
4. `/speclane:execute adr-0006-lead-ownership`, then `/speclane:finalize`. The lanes are a chain, so waves run one lane at a time.
5. Live check (Success Criteria), then one PR, merged with `git merge --no-ff`.

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| **Parallel lanes (branch `claude/vigorous-raman-628493`, executing now) edits the same files**: init `SKILL.md`, `item_state.py`, schema, `docs/config.md`, runbook, README, CHANGELOG, `tests/static_test.py`, `tests/check_examples.py` | Hard prerequisite (Execution Order 1-2): build starts only after parallel lanes merges; line references are re-checked then. This plan's PR changes only the plan and its review, so it doesn't conflict |
| Parallel lanes' SPEC-003 changes `scan()` (skips `refs/heads/speclane/`) and execute's state script | This plan doesn't touch `scan()` or the state script; Decision 16 touches only `checkout_for_reading()`'s keep list. SPEC-005 adds a regression test that `approved_by: lead` survives `--write` |
| `item_state.py` finds execute's state script as the first `<<'PYEOF'` heredoc (`scripts/item_state.py:193`) | No spec here adds a heredoc to `skills/execute/SKILL.md` |
| Lane worktrees (after parallel lanes) append to `decisions.md` and conflict at merge | `decision` refuses on `speclane/` branches; the runbook says to run it from the session worktree |
| The lead writes `accepted_by: human` itself | Not preventable by a script (ADR-0006 decision 4). `write` requires `--by human`; init and next forbid it in an exact sentence (static tests); the record's commit shows who and when; the runbook says to check it |
| Lead drafting prompts for approval under `.claude/` (design N6) | Decision 12 accepts and documents it; revisit if it is the main wait in live use |
| Acceptance is revoked (`redo decide`) after the lead approved specs | Decision 6: an `approved` spec with `approved_by: lead` holds `approve` for you while lead is off. Specs already committed stay (their code exists; the merge is still yours) |
| A non-lead project's output changes | Only added keys (`lead`, `board_answers`); existing tests unchanged; a `test_item_status.py` case covers rendering |
| `--until` acts on a board answer once the importer lands | Stops run before §3c on every pass (Decision 14), and read the file marker ADR-0005 fixes |
| Execute's state script gains `deferred`; parallel lanes also changes that script and adds heredocs | Lane D runs after the parallel-lanes merge (hard prerequisite) and adds no heredoc; `item_state.py` still finds the state script as the first `<<'PYEOF'` |
| Lane D could ship sooner as its own item: it doesn't need lead mode | Kept in this plan as asked. If parallel lanes needs it first, SPEC-012 to SPEC-016 lift out as a unit; their only tie to lanes A-C is SPEC-014's check that lead commands refuse a deferred spec |
| The lead defers a spec it can't finish | `defer` requires `--by human`; a hand-written `status: deferred` fails pre-flight; init and next forbid it in an exact sentence; the commit shows who; lead tools refuse deferred specs |
| A deferred spec hides unfinished work at merge | The validation report lists every deferred spec with its reason; `item_status.py` shows them |
| ADR-0006 decision 7 is marked Proposed | It is SPEC-010 alone; drop it without touching SPEC-001-009 |

---

## Success Criteria

- [ ] All sixteen specs `done`, each one commit (plus fix rounds) under its `Spec:` trailer
- [ ] `tests/run.sh` passes; `claude plugin validate .` passes
- [ ] A scratch project without `flows.<type>.lead` behaves as before (existing tests unchanged)
- [ ] **Live check** in a scratch repo with `flows.feature.lead: true` and `flows.refactor.lead: true`: (a) a refactor item with a hand-written decide record: `/speclane:next` runs `lead-check`, drafts through init `--lead`, and stops at `approve`, waiting on you; (b) a feature item with hand-written decide and review records and an accepted plan: drafts, approves with `approved_by: lead`, `reopen --lead` sends one spec back, the lead edits it, `handoff-record` runs and it is approved again, and `--until finalize` stops at finalize; (c) without the decide record, both stop at `spec`, waiting on you, with the acceptance hint
- [ ] **Live check, deferred:** in a scratch legacy item, `defer` one draft that another spec depends on. Execute runs the rest and names the held spec. Finalize passes, and its report lists the deferred spec.
- [ ] Rollback: `undefer` any deferred spec, then revert the merge commit. Opted-in projects then fail pre-flight on `flows.<type>.lead` until they remove it; `approved_by: lead` and `decisions.md` stay as inert text
- [ ] Code review passed; `CHANGELOG.md` `## Unreleased` updated (the version bump is the release PR's)

---

## Review resolution (revision 1 → 2)

Independent review on 2026-12-08: `/speclane:review-plan` with two `general-purpose` reviewers (architecture: APPROVE_WITH_CHANGES; code quality: REQUEST_CHANGES). Report: `.claude/work/reviews/adr-0006-lead-ownership-review.md`.

| Finding | Severity | Resolution |
|---|---|---|
| next's lead path can't follow init: no `Write`/`Edit`/`Agent`, and `:19`/`:98` forbid item writes | critical (both) | Decision 12, SPEC-009 |
| Inbox copies lack `docs/adr/`; `resolve_accepted` raised | critical | Decision 16; `lead_status`/`resolve_entries` never raise; SPEC-003 criterion |
| Building before phase 6 by waiving `review` is invented policy | warning (both) | Decision 1: feature needs a review record; no waiver advice |
| Trace by bare id is tautological; init drafts from `docs/design.md` | warning (both) | Decision 8: init `--lead` drafts from the accepted plan; id + title trace; reading flagged for you |
| Hand-off gate passes an unparsed report; mtime unreliable | warning (both) | Decision 9: positive Clean signal + content hash |
| No shared per-spec predicate | warning (both) | Decision 5: `lead_approvable()` |
| `approve --lead`/`decision` skip `elsewhere` and phase checks | warning | Decisions 10, 11 |
| Board/ask-tier stops after the pass; answers at entry hidden | warning (both) | Decision 14: stops before §3c, every pass, entry answers count |
| Third tier ("only that phase waits") has no mechanism | warning (both) | Decision 11: `--tier ask` opens a question |
| SPEC-002 criterion contradicted Decision 3 on paths | warning | Fixed (`docs/a.md`); `files` resolved too; sorted globs |
| Decide command needs `files` and `--by human` | suggestion | Decision 2, runbook in SPEC-011 |
| `main()` can't parse `approve --lead <item>` | suggestion | Decision 10, SPEC-005 |
| `${CLAUDE_SKILL_DIR}` / `$ARGUMENTS` don't resolve when read raw | suggestion | Decision 12, SPEC-009 |
| Lead fixing drafts is unstated policy | suggestion (both) | Settled by you: the lead can update specs (Decisions 13, 17; SPEC-006) |
| Hints don't say why lead mode is off | suggestion (both) | Decision 6, SPEC-003 |
| Revoked acceptance leaves lead approvals | suggestion | Decision 6, SPEC-004 |
| Weak criteria (status ignores keys, grep for "never", schema check) | suggestion | SPEC-003, SPEC-008 exact sentence, SPEC-001 names `check()` |
| `decisions.md` in lane worktrees; `approved_by` after hand unblock; `--write` regression | suggestion | Decision 11 refusal; runbook; SPEC-005 test |
| design §3.4; risk table missing static_test/check_examples; output-shape wording | suggestion | SPEC-011; Risks; Decision 6 |
| Accepted ADRs must have Status Accepted | suggestion | Decision 2 |

**Decided 2026-12-08 (your answers):**
1. **ADR-0006 decision 7 (`--until finalize`), labelled Proposed in the ADR:** built, as recommended. It is SPEC-010 (SPEC-009 in revision 2; you chose "Approve, keep SPEC-009").
2. **"Trace to a phase of the accepted plan"** means a row of the plan's Specification Breakdown, and init `--lead` drafts from that plan, as recommended (Decision 8).
3. **The lead can update specs.** This goes beyond revision 2's single fix round: the lead edits drafts as often as needed, with each round re-checked, and reopens specs it approved (Decisions 13 and 17; new SPEC-006). Revision 3 renumbers the later specs: revision 2's SPEC-006 to SPEC-010 are now SPEC-007 to SPEC-011.

## Review of revision 3 (2026-12-08)

A fresh subagent reviewed only revision 3's changes (Decision 17, SPEC-006, the renumbering). All findings were applied in revision 4.

| Finding | Severity | Resolution |
|---|---|---|
| The lead could rewrite `**Checked**`/`**Clean**` without running the check | critical | Decision 9: `handoff-record` is the only writer in lead mode and commits the report with the drafts; next's write exception excludes the report; the claim is worded as a guard (ADR-0006 decision 4) |
| Editing a citation out escapes an ask-tier ADR | critical | Decision 7: union of current text, committed history and plan row |
| `reopen` races execute and lane branches; "has commits" undefined | critical | Decision 17: phase `approve`, no `Spec:` trailer on any branch, no lane branch; SPEC-006 refusals |
| A spec you deleted can be re-added and lead-approved | critical | Decision 17: only for plan rows whose spec file never existed |
| README write reaches `type` and waivers | warning | Exception limited to two tables; `lead_status` compares `type`/`waivers` with the decide commit |
| Edits to specs you approved are not detected | warning | Reconcile errors on a body change after a committed hand approval; runbook: commit approvals |
| Drafts waiting on you can change under you | warning | The lead doesn't edit them; `--tier ask` instead; you approve the checked hash |
| `reopen` isn't sanctioned by ADR-0003/0006 | warning | Listed for your confirmation; SPEC-011 adds ADR notes, runbook and design text |
| Round limit unclear | warning | Decision 9: `**Round**` counter, resets at `approve --lead` |
| `**Checked**` rewrite could drop other specs | warning | Every round checks and stamps all drafts |
| Hash flags unspecified | suggestion | `git hash-object --no-filters`, whole file |
| `reopen` leaves the README status stale | suggestion | Same commit updates the README row |
| No next row or live check for updates/reopen | suggestion | SPEC-009 criterion; live check (b) |
| Status line cites only Decision 13 | suggestion | Fixed |
| Renumbering | — | Checked out: chain, lanes, rules 1-5, shared files, references |

**For you to confirm:** `reopen --lead` (a backward move ADR-0003 and execute don't know). Approving revision 4 keeps it and adds ADR notes. To drop it, remove `reopen` from SPEC-006 and Decision 17.

## Review of revision 5 (2026-12-08)

A fresh subagent reviewed only revision 5's changes (Decision 18, the deferred specs, lane D) against the code and the parallel-lanes branch. All findings were applied; the deferred specs now run SPEC-012 to SPEC-016.

| Finding | Severity | Resolution |
|---|---|---|
| The lead could write `status: deferred` by hand under next's write exception | critical | Decision 18: pre-flight requires `deferred_reason`, a clean file and a `defer` commit as the last `status:` change; Decision 17: the lead never edits `status:` |
| `done_lane` treats a lane ending in a deferred spec as unfinished | warning | Decision 18, SPEC-012 criterion |
| `defer` keeps `approved_by: lead` | warning | `defer` removes `approved_by`; SPEC-014 |
| Parallel lanes' unreachable-commit block could undefer silently | warning | Exclusion added (Decision 18) |
| Deferring during a run leaves a deferred spec with commits | warning | Reconcile skips it; finalize names the remedy; runbook warns |
| Dirty-tree guard doesn't skip deferred | warning | Decision 18, SPEC-012 |
| Wrong test file for the finalize gate | warning | SPEC-015 points to `tests/scripts/test_scripts.py` |
| SPEC-012 too big | warning | Split into SPEC-012 (state script) and SPEC-013 (item state, views) |
| `git log --all --grep` is loose and reads `refs/stash` | warning | Exact trailer match over `--branches --remotes`, here and in Decision 17 |
| Undefer after finalize passed | suggestion | `undefer` refuses after a finalize pass |
| Hint should give the ways out | suggestion | Decision 18 hint |
| `deferred_reason` needs a path to the views | suggestion | Named fields in the state script and `reconcile` |
| Stale "blocked or draft" text in execute | suggestion | SPEC-012 |
| Ship lane D as its own item | suggestion | Not taken: it was asked for in this plan; noted under Risks |

