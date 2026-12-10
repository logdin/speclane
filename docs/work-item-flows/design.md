# Design spec: Work-item flows

- **Status:** Draft for review (revision 4: rules settled by the prototype)
- **Date:** 2026-12-07
- **Implements:** [PRD](prd.md) · **Decisions:** [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) · [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) · [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) · [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md) · **Delivery:** [Plan](plan.md)

This document is the feature-level **design spec**. It is not a speclane spec, which is a thin task for one commit (O1).

Facts marked **(verified)** were checked on 2026-12-07 against this repository at `8ccbf40`, or against the source named. Facts marked **(unverified)** still need checking before the plan phase that depends on them.

**Revision 4** applies what the [prototype](https://github.com/logdin/speclane/tree/claude/prototype-item-flows/prototype/item-flows) showed by running the rules. Its 16 scenarios are in `FINDINGS.md` there.

- **`spec`, `approve` and `execute` keep no record.** They are worked out from the spec files. So approving a spec is its own record, and legacy items need no writes (§3.2, §3.7, O9).
- **`implement` and `converge` are one `execute` phase,** because one `/speclane:execute` run does both (§3.2, O10).
- **Every gap in §10 is settled,** each by a rule a prototype scenario confirmed.
- **Chores need a per-lane grader setting in `execute-lanes`,** which the prototype confirmed is missing today (§4.3).
- **Finalize writes its record through a script** (§3.2).
- **Q1 is closed.** Lane groups show in run order, confirmed in a live run (PR #2).

**Revision 3** responded to the second review of PR #1:

- Bugs are now test-first: SPEC-001 commits a failing test, and SPEC-002 makes it pass. The existing grader checks both at HEAD. The runner agent, the file swap and the failure-text matching are gone (ADR-0004, §4.3).
- Chores converge with the existing grader agent on Sonnet. There is no runner agent (§4.3, O6).
- Several state-logic findings are recorded in §10 as gaps for the prototype to settle, rather than fixed on paper.

**Revision 2** fixed these findings from the first review:

- Reconcile could move an item backwards. Exit results are now recorded once and never re-checked (§4.1).
- `/speclane:next` couldn't start `/speclane:init`. The `feature` spec phase is now your step (§3.2).
- "Fails before the fix" passed for free (§4.3, ADR-0004).
- The command-based converge modes had nowhere to run (§4.3).
- v5 items no longer get stuck at intake (§3.7).
- The inbox now reads every local branch, not only the current checkout (§6.3).
- The chore and bug budgets were wrong (§7).
- Several claims were overstated, and two states didn't exist (§3.1, §3.2).

## 1. Overview

```
 intake ──► item (repo files)                        phase library (built in)
 /speclane:new   README frontmatter: type, issue      phase · kind · actor · exit check
 #issue | ask    phases/<phase>.md = exit records     kind: record | derived (from spec files)
                        │
         /speclane:next <item>                        /speclane:next   (no item)
           1. reconcile: current phase = first phase   → inbox over all local branches:
              not passed (record or spec files)           waiting on you, then ready
           2. human phase? check what you did → record it, or say what to do
           3. agent phase → run it → check keys → exit check once → write record → commit
                        │
     execute phase reuses /speclane:execute + execute-lanes (spec lifecycle unchanged)
                        │
     status view: all items × phases, from the same reconcile (§6.2)
```

- **Two kinds of phase.** A *recorded* phase's exit check runs once, when the phase ends, and its result is committed as a record that is never re-checked. A *derived* phase (`spec`, `approve`, `execute`) passes whenever the spec files say so. The spec files are already a record that moves forward only (§3.2, §4.1).
- **One reconcile, three readers.** `/speclane:next`, the inbox and the status view all read the same computed state (ADR-0003).
- **The spec lifecycle doesn't change.** Execute, converge and the trailer rules stay as they are in `skills/execute/SKILL.md` (ADR-0001).

## 2. Verified source facts

### 2.1 speclane today (verified)

- **No type concept.** Searching `skills/`, `docs/runbook.md` and `schema/` for bug, chore, spike, refactor, kind or `type:` finds only the bookkeeping commit message `chore(specs): …` (`skills/execute/SKILL.md:360`).
- **One path:** plan → review-plan → init → approve → execute → finalize → merge (`docs/runbook.md:7-20`).
- **`/speclane:plan` and `/speclane:init` can only be started by you.** Both are marked `disable-model-invocation: true` (`skills/plan/SKILL.md:5`, `skills/init/SKILL.md:5`). Another skill can't invoke them.
- **Spec statuses:** `draft → approved → committed → done`, plus `blocked` and `skipped` (`skills/execute/SKILL.md:60`, `docs/runbook.md:28`). Reconcile is in the state script (`skills/execute/SKILL.md:130-163`). Statuses move forward only.
- **"Untestable" is not a status.** A spec whose converge result is `untestable (n/m)` stays `committed` until you decide (`docs/runbook.md:32`). The state script doesn't read the `converge` field.
- **A pass can leave a spec `committed`.** A pass behind a blocked lane-mate stays `committed` (`skills/execute/SKILL.md:479-481`). The workflow doesn't know about that rule.
- **The state script stops when an item has no `specs/` folder.** It exits with an error (`skills/execute/SKILL.md:76-77`).
- **The state script prints only the specs that will run.** Its output has `input.lanes`, `held`, `awaiting`, `order` and `wouldSkip` (`skills/execute/SKILL.md:67`, `:171-188`). A status view needs every spec, so it needs new fields (plan phase 2).
- **Skills can find the plugin folder** through `${CLAUDE_PLUGIN_ROOT}` (`skills/execute/SKILL.md:22`).
- **The state script's skill-folder argument sets `contractFile`** (`skills/execute/SKILL.md:73`). A caller must pass execute's folder, not its own.
- **The converge agent is read-only.** It may run only the spec's acceptance commands, and must never check out, reset or set work aside (`agents/converge.md:17-21`).
- **The hand-off check runs on the grader model, once per `/speclane:init`** (`skills/init/SKILL.md:149-153`). You read its report before approving; it is not a gate (`skills/init/SKILL.md:207`).
- **Writes under `.claude/` ask for approval,** and headless runs refuse them. Execute avoids this by writing state through scripts (README, "Known limits").
- **Issues are already referenced.** The README has `Issue: #N`. Spec commits carry `Refs: #N`, and only the merge commit says `fixes #N` (`skills/execute/SKILL.md:261`, `docs/runbook.md:56`).
- **Workflow scripts can't run commands.** The test harness runs a script body with `(args, agent, log, parallel)` only (`tests/workflow/harness.mjs:14`). Anything that runs a command inside a workflow has to be an agent.
- **The default gate is `analyze` then `test`** (`docs/config.md:43`).

### 2.2 Claude Code Workflow display (verified against the workflow-authoring reference, 2026-12-07)

- **The run display is built from three things only:** phase groups (`meta.phases`, `phase()`, `opts.phase`), agent labels, and `log()` lines. There is no status badge for each item and no custom rendering.
- **`meta` must be a plain literal,** so it can't list lane names that come from `args`.
- **A `phase()` or `opts.phase` with no matching `meta` entry gets its own progress group.** They are ordered by first use, which is run order (**verified** 2026-12-07 in a live run, Q1).
- **The display lasts for the session.** It can't be the lifecycle view.

### 2.3 Vercel Board (read from the launch post, 18 Nov 2026, via a subagent summary on 2026-12-07)

- **Model:** board → channels → threads. Labels are key=value pairs. Tasks can be claimed with leases that expire, carry dependencies, and are filtered by readiness. Posts can be checked against versioned schemas. Watchers wake agents on changes.
- **No phases, gates or approval primitive** are described.
- **Storage and pricing are (unverified).** The docs pages weren't read. The post implies a Vercel-hosted store, and it is early access.

### 2.4 Ticketing for agents (LangChain essay, 6 Dec 2026, via a subagent summary on 2026-12-07)

- **Framing only.** No schema or mechanics.
- **Who creates and who does the work sets what a ticket carries:**
  - human → agent: scope and the definition of done;
  - agent → human: blockers and approvals;
  - agent → agent: how the work breaks down.
- **For speclane:** agent → human is the weak spot. Approvals, blocked specs and untestable criteria exist, but nothing gathers them across items.

### 2.5 A docs-first design process (from another project of the author; general knowledge, not checked for this repo)

- A major feature starts as an issue. A docs-only PR adds a README, ADRs, PRD, design spec and plan. Each plan phase ships as one PR.
- **IDs are never renumbered:** G, R, N, Q, O, and ADR-NNNN.
- **Each fact is marked verified or unverified.** An unverified fact that a phase depends on becomes a Q.
- **Optional documents are struck out with a reason.**
- **Phase checkboxes on the issue are ticked by hand.** This design records them through exit checks instead (ADR-0003).

## 3. Domain model

### 3.1 Two lifecycles

| Level | States | Who moves it | Changes per type? |
|---|---|---|---|
| Item | phase (from the flow) and state: `active`, `waiting-on-human`, `blocked`, `done`, `dropped` | Reconcile, from exit records and spec statuses | Yes: the flow |
| Spec | `draft → approved → committed → done`, `blocked`, `skipped` | The state script, from `Spec:` trailers, plus you (or, in lead mode, `approve --lead`) for `approved` | No |

An item is **`waiting-on-human`** when any of these holds:
- the current phase's actor is you;
- `questions.md` has an unanswered entry;
- a `committed` spec has `converge: untestable (n/m)`. Reconcile reads the `converge` field for this; the state script doesn't today.

An item is **`blocked`** when any of these holds:
- a spec is `blocked`;
- the current phase has a `fail` record and its retries are used up (two for agent phases).

An item is **`dropped`** only when you set `state: dropped` and a `dropped_reason` in its README. This is the one item field you edit by hand. Reconcile never overwrites it.

### 3.2 Phase library

The library has one canonical order (ADR-0002). A flow is a subset of it, in this order.

**Definition:** [`flows.json`](../../flows.json) at the plugin root holds each phase's kind, actor, output keys, exit check name and hint, in canonical order (ADR-0007). This table adds the rationale; where the two differ, the file is what runs.

- **Kind `record`:** the phase ends with a record in `phases/<phase>.md`. The record carries the "output keys", frontmatter keys that a script checks are present. That is the extent of the "schema"; there is no schema language for markdown. A record is written once and never re-checked.
- **Kind `derived`:** no record. The phase passes when its predicate over the spec files holds. Spec statuses already move forward only and are reconciled from git, so they *are* the record (O9).

| # | Phase | Kind | Actor | Output keys | Exit check |
|---|---|---|---|---|---|
| 1 | `intake` | record | you confirm the type, inside `/speclane:new` | `type`, `ask`, `source` | You confirmed the type |
| 2 | `diagnose` | record | agent | `observed`, `expected`, `root_cause`, `confidence` (`confirmed` \| `inferred`), `test_plan` | Keys present. Weak on purpose: the real check is SPEC-001's converge (ADR-0004). |
| 3 | `investigate` | record | agent | `question`, `answer`, `facts` (each `verified` \| `unverified`) | Every fact is marked; `answer` is present or the question is marked unanswerable |
| 4 | `decide` | record | agent writes; you accept ADRs. Under `flows.<type>.lead`, **you** write the record with `--by human` and the acceptance keys (ADR-0006) | doc set (§3.6); the record lists the files (`files`). Optional, validated when present: `accepted_by` (only `human`) and `accepted_files` (the paths and ADR ids you accepted) | ADRs `Accepted`; no open Q blocks delivery phase 1. Each ADR in `accepted_files` must be `Accepted` |
| 5 | `review` | record | reviewer agents. Opted-in `feature`: the lead resolves blockers (ADR-0006 row 5; arrives with the review phase, plan phase 6) | the report path | You dismissed or resolved each blocker. A lead-mode feature needs a real record: a waived `review` turns lead mode off |
| 6 | `spec` | derived | `feature`, `refactor`: **you**, by running `/speclane:init`. Opted-in `feature`, `refactor` with lead mode on: **the lead**, through `/speclane:next` (`lead-check`, then init `--lead`). `bug`, `chore`: agent (§4.5) | — | Spec files exist in the type's shape (bug: two specs in lanes A and B; chore: one) and pass the state script's pre-flight |
| 7 | `approve` | derived | you (or `auto` where allowed). Opted-in `feature` with lead mode on: **the lead**, with `item_records.py approve --lead`, for drafts that trace to the accepted plan and passed the hand-off check; drafts under an ask-tier ADR stay yours. `refactor` approvals stay yours | — (each spec's `approved_by: lead` says the lead approved it; no key means you) | Every spec is `approved` or later |
| 8 | `execute` | derived | `/speclane:execute` (workers and grader) | — | Every spec is `done` |
| 9 | `finalize` | record | `/speclane:finalize`; its script writes the record, committed with the reports | `verdict` (`pass` \| `fail` \| `unverified`), `report` | `verdict: pass`, or `unverified` that you accepted (`manual: "true"`) |
| 10 | `deploy` | record | you or a configured command | `sha`, `env`, `how` | Record exists (Q10) |
| 11 | `verify-deployed` | record | agent or you | `checks`, `result` | `result: pass` |
| 12 | `report` | record | agent | an ADR or plan draft path | The file exists with status `Proposed` |

- **Lead mode (ADR-0006, opt-in per type).** A project sets `flows.<type>.lead: true` for a type whose `flows.json` entry has a `leadable` list (`feature`: review, spec, approve; `refactor`: spec). Lead mode is on for an item only when `item_state.lead_status()` passes every rule in `LEAD_RULES`:
  - a passing `decide` record with `accepted_by: human`;
  - full acceptance: every entry of `files` is in `accepted_files` (partial acceptance is Q16);
  - exactly one accepted file is a plan with a `## Specification Breakdown` (the accepted plan);
  - when the type's flow has `review`, it isn't waived;
  - README `type` and `waivers` are unchanged since the decide record's commit.

  With lead mode on, a leadable phase whose actor would be you reports `actor: lead` and `state: active`; an agent phase keeps its actor. `item_records.py lead-check <item>` prints the same result and names why lead mode is off. Every lead decision is logged in `decisions.md` (§3.4). Finalize, merge and deploy stay yours.
- **Finalize's verdict comes from the gate alone** (lead decision, plan review of phase 3b, 2026-12-07):
  - `pass`: every configured gate command ran and exited 0.
  - `fail`: a gate command exited non-zero. It counts toward the retry limit like any agent phase.
  - `unverified`: no gate commands are configured, so nothing ran. Retrying can't change that, so it burns no attempt (like execute's `untestable`). The record's script adds a question to `questions.md`. Answering it `→ accept` makes the next `/speclane:next` record `exit: pass` with `manual: "true"`. You can also configure commands and finalize again, or waive finalize.
  - `item_records.py finalize` enforces this against `.claude/speclane.json`: it refuses `unverified` when gate commands are configured, and `pass` or `fail` when none are. A later `pass` or `fail` ticks an open finalize question as `→ superseded by finalize <verdict>`, in the same commit, so a stale question can't hold the item.
  - Reviewer findings and the cross-model verifier stay advisory. The validation report's Verdict line names them (`Verdict: pass (advisory: 2 critical review findings, verifier FAIL on …)`), so they are seen at merge.
  - Legacy items, and types whose flow has no finalize, get no record. Their validation report counts, as before (N2).
- **Derived phases can go back, by design.** A new draft spec reopens `spec` or `approve`. Unblocking a spec reopens `execute`. They mirror spec statuses, and that is correct (prototype: `test_new_draft_spec_reopens_approve`).
- **Recorded phases never go back on their own.** Diagnose stays passed after the fix lands (prototype: `test_bug_flow_and_monotonic_after_fix`). Only redo removes a record (§4.2).
- **Phases 6–9 call today's commands.** The flow doesn't replace them.

### 3.3 Flows

**Definition:** the `types` entries in [`flows.json`](../../flows.json) hold each type's phases, its spec shape, its per-phase actor overrides and its default `run` (ADR-0007). This table adds what differs and why.

| Type | Phases | What differs |
|---|---|---|
| `feature` | intake · decide · review · spec · approve · execute · finalize · deploy · verify-deployed | Today's path, with the doc set and the deploy checks added |
| `bug` | intake · diagnose · spec · approve · execute · finalize · deploy · verify-deployed | Diagnose first. The agent drafts two specs in two lanes: SPEC-001 commits a failing regression test, and SPEC-002 (lane B, depends on A) makes it pass (ADR-0004). Then it runs the hand-off check. `hotfix: true` waives finalize's reviewers but keeps the high-risk verify. The item merges with `--no-ff` only, as every speclane item does: never squash (it would erase the `Spec:` trailers) or rebase (it would put SPEC-001's failing commit on `main`'s first-parent history). See the ADR-0004 erratum. |
| `refactor` | intake · decide · spec · approve · execute · finalize | Converge mode `behaviour-unchanged`. Decide needs only the ADR; the other docs are waived by default. |
| `chore` | intake · spec · approve · execute | The agent drafts one spec, with no hand-off check. Sonnet worker. Converge mode `gate`. No grader-model call (R11). Runs until it waits on you (O2). |
| `spike` | intake · investigate · report | No commits under `Spec:`. The report can seed a `feature` with `/speclane:plan --from`. |

### 3.4 Item layout

```
{workDir}/items/<slug>/
  README.md            frontmatter: type, issue, parent, hotfix, waivers, state (dropped only); then today's README
  questions.md         Q&A between agents and you (§4.4)
  decisions.md         lead mode only: the lead's dated decision log (ADR-0006 decision 6), written by `item_records.py decision`
  phases/              <phase>.md exit records: intake.md, diagnose.md, …
  docs/                feature doc set (§3.6), when the decide phase runs
  specs/  reports/  reviews/   as today
```

**Slug from an issue:** `<number>-<short-title>`, such as `42-search-date-filter`.

### 3.5 Item README frontmatter and exit records

```yaml
---                       # README.md
type: bug                 # feature | bug | refactor | chore | spike; missing = legacy (§3.7)
issue: 42                 # optional
parent: null              # a feature's item slug, for a delivery-phase item (Q4)
hotfix: false             # bug only
waivers:                  # phase or output → reason; adds to the config's waivers
  deploy: "library; nothing to deploy"
state: null               # only `dropped`, set by you; everything else is computed
---
```

```yaml
---                       # phases/diagnose.md
phase: diagnose
exit: pass                # pass | fail
at: 3f2a9c1               # HEAD when the check ran
checked_by: script        # script | agent:<name> | human
attempt: 1
root_cause: "date filter compares UTC midnight to local timestamps"
confidence: confirmed
test_plan: "src/search/date.test.ts: 'filters by date' expects 3 results for 2026-12-01"
# …other output keys…  (a path such as finalize's `report` is relative to the item folder)
---
<the phase's notes>
```

The `decide` record that turns lead mode on, written by you (ADR-0006 decision 1):

```yaml
---                       # phases/decide.md
phase: decide
exit: pass
at: 9b1e04d
checked_by: "human"       # --by human; required with accepted_by
attempt: 1
files: "docs/prd.md, docs/design.md, docs/plan.md, ADR-0012"
accepted_by: "human"      # only you write it; the lead never does
accepted_files: "docs/prd.md, docs/design.md, docs/plan.md, ADR-0012"
---
```

- **`files` and `accepted_files`** are comma-separated. A path is relative to the item folder. An `ADR-NNNN` id resolves to `{item}/docs/**/NNNN-*.md`, then `docs/adr/NNNN-*.md`. Every entry must resolve, and each accepted ADR must be `Accepted`, or `item_records.py write` refuses with nothing written.
- **Spec frontmatter** gains `approved_by: lead` after the `status:` line when `approve --lead` approves it. Only that script writes it. A spec with no `approved_by` was approved by you.

### 3.6 Feature doc set and IDs

The decide phase writes the document set from §2.5 into `docs/`, with `design.md` for the design spec (O1). An unneeded document is waived with a reason.

- **IDs make readiness checkable by a script.** The plan's "Blocked on" table lists Q and ADR IDs for each delivery phase. A delivery phase is ready when every blocker is closed or `Accepted`. This check runs when `/speclane:next` is about to start that phase. It isn't re-run afterwards, so a new Q added later doesn't move a started phase backwards.
- **Converge criteria may cite R-IDs.** Each requirement can then be traced to a commit.

### 3.7 Legacy items (v5)

An item whose README has no `type` uses the internal **`legacy`** profile. It is not a sixth type.

- Its flow is: spec · approve · execute · finalize.
- Earlier phases count as implicitly waived.
- `spec`, `approve` and `execute` are derived phases, so a legacy item reconciles from its spec files alone, and nothing is written (prototype: `test_legacy_item_reads_without_writing`).
- `/speclane:next` drives a legacy item through the legacy flow as it is, and never converts it to another type (plan review of phase 3, 2026-12-07: converting would only add waiver boilerplate to items that already have their specs).
- `/speclane:execute` and `/speclane:finalize` keep working on legacy items unchanged (N2).

## 4. Mechanics

### 4.1 Reconcile an item

Reconcile is a read-only script. It runs no exit checks and runs no commands except `git`.

1. Read the README frontmatter, the waivers (config and item), and `phases/*.md`.
2. Walk the flow in canonical order, skipping waived phases. The current phase is the first one that:
   - has no `exit: pass` record (recorded phases); or
   - fails its predicate over the spec files (derived phases).
   A spec that is `blocked` makes the item `blocked`, whatever the current phase.
3. Only once `specs/` exists, run today's state script without `--write`. Use `${CLAUDE_PLUGIN_ROOT}/skills/execute/SKILL.md` and pass execute's folder as the skill-folder argument (O4).
4. Work out the state (§3.1).

**Options considered for how exit results are kept:**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Records for recorded phases, spec files for the rest (chosen)** | A commit for each recorded phase | Phases move forward only, as spec statuses do | When a record is wrong. Fix: redo (§4.2). |
| Recompute every exit check on each reconcile | Commands run on every inbox call | Nothing stored | At once. Diagnose's "repro fails" turns false after the fix, and the item drops back. |
| Cache the phase in README frontmatter | One field | Frontmatter becomes the source, against ADR-0003 | When the cache and git disagree with nothing to settle it |

**The deciding reason:** speclane's spec statuses work because they only move forward and are recorded. Item phases need the same property.

### 4.2 `/speclane:next`

- **With an item:**
  1. Reconcile.
  2. If the item's furthest copy is on another branch, refuse and name that branch (§6.3).
  3. **Human phase:** check what you have already done, for example a deploy record you wrote. If the check passes, write the record with `checked_by: human` and go on. Otherwise print exactly what to do and stop: "run `/speclane:init 42-…`", "approve SPEC-001", or "answer Q2 in questions.md". Derived human phases such as `approve` pass by themselves once you act.
  4. **Agent phase:** run it. For a recorded phase, check the output keys, run the exit check once, and write the record.
  5. Commit the record with `chore(items): <slug> <phase> <pass|fail>`, through a script (N6).
  6. Repeat for the next phase only if the type runs until waiting (O2).
- **Retry:** a `fail` record is replaced by the next attempt's record, with `attempt` counting up. Two failed attempts block the item.
- **Redo:** `/speclane:next <item> --redo <phase>` deletes that phase's record and every later record, in one commit. Nothing stale survives. Redo is also how you unblock an item (prototype: `test_retry_block_and_redo`).
- **Measured call counts (prototype):**
  - a chore takes `/speclane:new`, two `next` calls and one approval;
  - a bug with deploy waived takes four `next` calls and one approval: diagnose, spec, execute, finalize.
  - The call that drafts specs already reports "approve", so approval costs no extra call.
- **Lead path (ADR-0006, lead mode on):** where reconcile reports `actor: lead`, `next` acts instead of handing the phase to you.
  - **`spec`:** it runs `item_records.py lead-check <item>` and stops on failure. Then it reads `skills/init/SKILL.md` and follows its `--lead` mode: init drafts from the accepted plan, keeping its spec ids and titles, and records each `speclane:handoff-check` round with `item_records.py handoff-record`, which writes `reports/handoff-check.md` with a `**Round**` and a `**Checked**` hash of every draft and commits it with the drafts. For this path only, `next` may write the item's draft specs, the README `## Specifications` and lanes tables and `context/PLAN.md` (with `Write` and `Edit`, so they prompt under `.claude/`); never the report, the README frontmatter, `accepted_by`, `approved_by` or `phases/`.
  - **`approve`:** it runs `item_records.py approve --lead <item> <drafts>`, all or nothing: each draft that traces to a row of the accepted plan (id and title), passed the hand-off check at its current hash and cites no ask-tier ADR becomes `status: approved` with `approved_by: lead`, in one commit. Any other draft keeps the item `waiting-on-human`, naming the spec and why.
  - **Lead spec updates (drafts only):** the lead may edit its own drafts while the item is at `spec`, or at `approve` with `actor: lead`. Each round ends with `handoff-record`; after three rounds with blockers left, the item waits on you. The lead never edits a spec it approved or a draft waiting on you: such a change is logged with `item_records.py decision --tier ask`, which opens a question, so only that phase waits.
  - **Decisions:** `item_records.py decision <item> --tier fits|extends|ask --adr ADR-NNNN|none --text …` appends a dated line to `decisions.md` and commits it; `item_records.py decisions <item>` prints the "Decisions made" list for a PR body.
- **`--until finalize`** (ADR-0006 decision 7, Proposed): `/speclane:next <item> --until finalize` refuses unless `lead-check` passes, then loops reconcile and the next phase regardless of `run`. Before each phase runs it stops, first match wins, when: finalize is next (yours); the state is `waiting-on-human`, `blocked`, `error`, `done` or `dropped`, or the item is further on elsewhere; a board-imported answer (`board_answers`) hasn't been shown yet; the item touches an ask-tier ADR; or a pass made no progress. It never pushes, opens a PR, merges or rewrites history.
- **Without an item:** print the inbox (§6.3).

**Options considered for how much one call does (O2):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **One phase per call by default; `chore` runs until it waits on you (chosen)** | A per-type setting | You see each phase result for the larger flows | When an early chore phase goes wrong unseen. The gate still catches broken code. |
| One phase per call for every type | More calls for chores | Uniform | A chore takes five calls, and people skip speclane for small work (G2) |
| Run until waiting for every type | Fewest calls | Several phases build on unchecked output | When a wrong diagnose feeds a wrong spec |

**The deciding reason:** looking at each phase is worth the extra calls for features and bugs, and not for chores. A project can change the setting per type (`flows.<type>.run`).

### 4.3 Converge modes and where commands run

Workflow scripts can't run commands, and the converge agent is read-only (§2.1). Every mode therefore runs through the existing converge agent, which may run the spec's acceptance commands. No mode needs a new agent.

| Mode | Used by | Grader model | Check |
|---|---|---|---|
| `criteria` | feature (today), legacy | `graderModel` (default `claude-opus-4-6`) | Grader judges each criterion |
| test-first (two lanes) | bug | `graderModel` | SPEC-001: the test command exits non-zero with the assertion that shows the bug, and the test exercises the recorded root cause. SPEC-002: the same command exits 0. Both are checked at HEAD when their lane converges (ADR-0004). |
| `behaviour-unchanged` | refactor (later) | `graderModel` | The existing tests pass. `git diff --name-status` over the spec's commits shows no modified test file (renames allowed). Whether the public API changed beyond what the spec lists is **a model's judgement**: speclane has no API diff that works across languages. |
| `gate` | chore | **Sonnet**, set per lane | The spec's acceptance criteria are the project's gate commands, each expected to exit 0. The converge agent runs them like any acceptance command. A project with no `analyze` or `test` command can't use it: pre-flight error. |

- **`gate` needs one change in `execute-lanes`:** a per-lane `grader` setting, like today's per-lane `worker`. It is read by `convergeSpecs` and carried in the state script's lane input. Today a `sonnet` worker lane still converges on the global `graderModel`, which the prototype's harness test confirmed.
- **Test-first bugs need no change.** In the prototype's harness tests against today's `execute-lanes`:
  - lane A converges before lane B starts;
  - a test that catches nothing blocks lane A, and lane B is skipped;
  - SPEC-001 is never re-graded after the fix.
- **For chores, the worker and grader are both on Sonnet.** That gives up the different-model split. It is acceptable because the verdict comes from commands, not judgement.

**Log line wording.** `execute-lanes` logs `converge pass`, not `→ done`. Only the skill's results step decides `done`, because a pass behind a blocked spec stays `committed` (§2.1).

### 4.4 Questions

`questions.md` is a markdown checklist, one entry per question:

```markdown
- [ ] Q1: Which time zone does the date filter use? (diagnose, 2026-12-07)
- [x] Q2: Keep the old endpoint? (spec, 2026-12-07) → Yes, until 0.3.
```

- **Open** means `- [ ] Q<n>:`. `item_state.py` reads exactly this form; any open entry puts the item in the inbox as `waiting-on-human`.
- **You answer** by writing the answer after `→` and ticking the box (`- [x]`). The item leaves the waiting-on-you list.
- **An agent asks** through a script that appends an entry, and **the next `/speclane:next`** passes the answers to the phase that asked. Both arrive in plan phase 4 with the first phases that ask (diagnose and the spec drafter).
- **The first question** comes earlier, in plan phase 3b: `item_records.py finalize --verdict unverified` appends it in the same commit as the record, tagged `(finalize, <date>)`, one open at a time. An answer starting `accept` lets `item_records.py human` record the manual pass (§3.2).

### 4.5 The spec phase for bug and chore

`/speclane:init` is yours to start (§2.1), and it is built for plans with several specs and lanes. For `bug` and `chore`, `/speclane:next` drafts the one spec itself:

- It uses `skills/init/spec-template.md`.
- It writes a one-lane table: `A | SPEC-001 | default or sonnet | —`.
- It writes both through a script, so nothing hits the `.claude/` approval prompt.
- For `bug`, SPEC-001's context and acceptance say outright that the test must fail when committed, and that `## Files` excludes the code under test. The Q12 live run relied on this wording.
- For `bug`, it then dispatches `speclane:handoff-check` once, as init does.
- For `chore`, it skips the hand-off check.

The state script's pre-flight checks still apply.

### 4.6 Waivers

A waiver names a phase, or an output inside a phase, and gives a reason. The first release supports phase waivers only; waiving a single output arrives with the decide phase (plan phase 6). Config waivers apply to every item of the type. Item waivers add to them. An item can't remove a config waiver.

Reconcile treats a waived phase as passed. The status view shows it struck through, with its reason. A waiver without a reason is a pre-flight error.

## 5. Config

New keys in `.claude/speclane.json`, all optional:

```json
{
  "flows": {
    "chore": { "approve": { "actor": "auto" }, "run": "until-waiting" },
    "bug":   { "waive": { "deploy": "library", "verify-deployed": "library" } },
    "feature": { "lead": true }
  },
  "intake": {
    "labels": { "bug": "bug", "enhancement": "feature", "documentation": "chore", "refactor": "refactor", "question": "spike" }
  }
}
```

- **`flows.<type>`** can only waive phases, set parameters (including `run`) and set actors where the library allows a choice (ADR-0002). An unknown phase or setting is a pre-flight error.
- **`flows.<type>.lead`** (boolean, default `false`) opts a type into lead mode (ADR-0006, §3.2). It is allowed only for a type whose `flows.json` entry has a non-empty `leadable` list (`feature`, `refactor`); on any other type, or with a non-boolean value, it is a pre-flight error. `flows.feature.lead` lets the lead own spec and approve; `flows.refactor.lead` only spec. It takes effect per item once your `decide` record accepts the doc set.
- **`board`** (ADR-0005) names an optional agent board: `{"url": "https://…", "redactAnswers": false}`. With it set, speclane appends events to a local outbox, ships them, and imports board answers to open questions. `load_config` only checks that it is an object; `outbox.board_config` is the strict reader, and an invalid value disables the board with one warning. **`board.redactAnswers`** (boolean, default `false`) drops answer text from `question.answered` events; question text in `item.state` is still sent. Credentials come only from the environment (`SPECLANE_BOARD_URL`, `SPECLANE_BOARD_CLIENT_ID`, `SPECLANE_BOARD_CLIENT_SECRET`).
- **`intake.labels`** maps issue labels to types. The defaults use GitHub's standard labels. With no mapped label, intake suggests a type and you confirm it.

## 6. Surfaces

### 6.1 Run display in `/workflows` (plan phase 1)

- `execute-lanes` sets `opts.phase` to `Lane A`, `Lane B`, and so on, instead of `Converge`, `Implement` and `Fix`. Labels don't change.
- `meta.phases` is removed, since it can't list lane names.
- `log()` writes one line for each spec event:
  - `SPEC-002 committed (lane A)`
  - `SPEC-002 converge pass`
  - `SPEC-002 converge fail, round 1/3`
  - `SPEC-002 blocked: <reason>`
  - `lane B skipped: depends on A`

### 6.2 Status view (plan phase 5)

Called the "status view", not "board": "board" now means the separate agent board of ADR-0005 (lead decision, 2026-12-07). Earlier text and ADRs 0001–0003 say "board" for this view.

- **`/speclane:status`** prints a terminal table. It also writes one self-contained HTML file to `${TMPDIR}/speclane-status.html`.
- **Rows** are items, from every local branch (§6.3). **Columns** are phases in canonical order. Waived cells are struck through, with the reason on hover. `waiting-on-human` items come first.
- **With an item,** it shows that item's lanes and specs, coloured by spec status.
- **It is read-only.** `scripts/item_status.py` reads items through `item_state.py`'s inbox scan (§6.3), so it shows the same rows, in the same order, as the inbox. It writes only the HTML file, through a temporary file renamed into place. All text from the repo is HTML-escaped.
- **No network.** With a `board` configured, it also appends `item.state` snapshots to the local board outbox (ADR-0005, `scripts/outbox.py`); shipping them is `/speclane:next`'s and `/speclane:execute`'s job, never the status view's.

**Options considered for where the HTML goes (O3):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **`${TMPDIR}` (chosen)** | None | A local file that you open | When you want a link to share |
| `reports/status.html` in the item | None | Execute's bookkeeping `git add` would commit a copy that goes stale | The first time the copy disagrees with git |
| Publish a Claude artifact | Depends on artifact tools | A plugin dependency it can't count on | Headless runs |

### 6.3 Inbox, across branches

Items and their exit records live on whichever branch the work happens on. That includes the worktrees of other sessions, which share the repository's branches. If the inbox read only the current checkout, it would miss most items.

- **Reading:** the inbox lists `refs/heads/*` and reconciles each branch's items in a checkout of that branch:
  - A branch held by a worktree is read in that worktree, so its uncommitted changes (approvals, answers) count.
  - Any other branch that has `{workDir}/items/` is read in a temporary detached worktree. Only `.claude/` and `{workDir}/` are written to disk: every other path is marked skip-worktree, so no smudge filter (git-lfs) runs on it, and `GIT_LFS_SKIP_SMUDGE=1` covers the rest. Hooks are disabled (`core.hooksPath=/dev/null`), and no repository config changes. The inbox reads it and removes it again. Git's worktree metadata is the only write. A copy read this way reports no worktree: to act on it, switch to its branch.
  - A branch whose config fails to load is one error row, not a failed inbox.
- **One item on several branches:** the copy with the furthest phase wins, and the status view shows its branch.
- **Spec statuses on other branches:** reconciled from that branch's own `Spec:` trailers, because each checkout runs execute's state script (read-only).
- **`next` refuses** an item whose furthest copy is on another branch, and names that branch (prototype: `test_inbox_reads_other_branches_and_next_refuses_elsewhere`).
- **Cost:** every call reconciles every item on every local branch. Cache the results by branch tip, and skip items that are `done` on the default branch.
- **Not covered:** a worktree whose folder is gone (its branch is skipped), a detached HEAD in another worktree, and branches whose config sets a different `workDir`.

**Options considered (O7):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Read every local branch through git (chosen)** | One temporary worktree per branch that no worktree holds, on every call, writing only `.claude/` and `{workDir}/` (its index still lists the whole tree) | Uncommitted state counts only for branches held by a worktree; other branches are read as committed | In big repos, where building an index per branch makes `next` slow (plan risk: cache by branch tip) |
| The current checkout only | None | The inbox misses work on other branches | At once, with worktree sessions |
| Keep items on the default branch only | Item commits go to `main` outside PRs | A second write path to `main` | With branch protection |

### 6.4 Intake

`/speclane:new <#issue | "ask"> [--type T]`:

- Reads the issue with `gh issue view` when given a number.
- Proposes a type from `intake.labels`, or from the text, and asks you to confirm it.
- Creates the item folder and the `intake` record through a script, then commits.
- Writing a label back to the issue is outward-facing, so it happens only when you say yes.

For `feature` and `refactor`, the item folder exists before `/speclane:init` runs. Init must accept an existing folder that has no `specs/` yet (plan phase 3).

## 7. Budgets

Model calls per item, on the happy path with no fix rounds. "Session" means the model you run, which may be Opus. "Grader" means `graderModel`, default `claude-opus-4-6`.

| Flow | Session model | Sonnet | Grader |
|---|---|---|---|
| chore | intake, spec | 1 worker, 1 converge (gate) | **0** |
| bug | intake, diagnose, spec, 2 workers (lanes A, B; Sonnet if the lane says so) | — | 1 hand-off check, 2 converge (one per spec), plus finalize's high-risk verify if the files match `highRisk` |
| feature | as today, plus the doc set | as today | as today: hand-off check, converge per spec, finalize verify |

- **Each fix round adds** one fix worker and one more converge call, up to the 3-round cap.
- **A bug costs three or more grader calls.** Whether that is cheaper than ad-hoc work isn't measured (Q9). The claim that bugs are cheaper through speclane (G2) applies to chores only.
- **finalize** also runs one reviewer agent for each reviewer group (session or configured agents).
- **If cost becomes a problem:** waive `review` for small features first. The grader stays, since it is the independent check (G5).

## 8. Testing

Fixtures: scratch repos built by `tests/scripts/test_scripts.py`. Each has one item per type, in these states: new, mid-flow, waiting on you, blocked, done, and legacy.

Cases:
The prototype's 12 scenarios (`test_flowproto.py`) and 4 harness scenarios (`bug_lanes.test.mjs`) are the seed for these tests.

- **Reconcile:**
  - the current phase follows records and spec files, and a later pass never re-opens a recorded phase;
  - waivers pass a phase;
  - legacy items start at `spec` and nothing is written;
  - no state script runs before `specs/` exists.
- **Inbox:** finds items on another branch, read in its worktree or a temporary one; the furthest phase wins.
- **`/speclane:next`:**
  - one phase per call, or until waiting for `chore`;
  - stops on `waiting-on-human` with the right instruction;
  - every write goes through a script.
- **Converge modes, in the workflow harness:**
  - a chore lane converges on Sonnet, and no call uses the grader model;
  - a two-lane bug: lane B runs only after SPEC-001 converges, and a SPEC-001 whose test passes is a converge `fail`.
- **Status view:** escapes spec text; writes nothing in the repo; leaves the working tree unchanged.
- **Run display:** every agent in lane A has `phase: 'Lane A'`; the log lines appear for pass, fix round and blocked.

## 9. Open questions

| ID | Question | Blocks | Status / leaning |
|---|---|---|---|
| Q1 | How does `/workflows` order groups that aren't in `meta.phases`? | — | Closed (2026-12-07, live run in a scratch project, PR #2). Groups appear in run order (`Lane A` index 1, `Lane B` index 2), and the fix agent sits inside its lane. Read from the run record's `workflowProgress`, not a screenshot. |
| Q2 | Does `CLAUDE_SKILL_DIR` point at the running skill's folder, so `../execute/SKILL.md` resolves? | — | Closed (revision 2). Use `${CLAUDE_PLUGIN_ROOT}`, as execute does (`skills/execute/SKILL.md:22`). |
| Q3 | Is putting the parent's source files back in the session's tree safe enough for the before run? | — | Closed (revision 3). Test-first bugs need no swap (ADR-0004). |
| Q4 | Is a feature's delivery phase a child item (`parent:`) or a folder inside the feature item? | Plan phase 6 | Open. Leaning: a child item. |
| Q5 | Does `gh issue view --json` return GitHub's native issue type? | Plan phase 4 (intake) | Open (unverified). Fall back to labels. |
| Q6 | Do existing v5 items need migrating? | Plan phase 2 | Leaning: no. The `legacy` profile reads them unchanged (§3.7). |
| Q7 | Should `approve: auto` be the default for `chore`? | Plan phase 4 | Open. Leaning: no. You approve by default, and a project can opt in. |
| Q8 | When parallel sessions arrive, do items need claims with leases? | — (later) | Open. Leaning: frontmatter `claimed_by` and `lease_until`, added only then. |
| Q9 | Can the flows be compared with ad-hoc work at all? | — (success measure) | Open. Ad-hoc commits rarely carry `Refs:`, so a baseline from history isn't comparable. Leaning: compare types with each other, and drop the ad-hoc baseline. |
| Q10 | Where do the `deploy` and `verify-deployed` records go, since they happen after the merge? | Plan phase 7 | Open. Options: a small follow-up commit on the default branch, records kept outside git, or the PR's merge commit. |
| Q11 | Is matching `expected_failure` text reliable across test runners? | — | Closed (revision 3). No failure text is matched; the grader judges the assertion at HEAD. |
| Q12 | Will a lane A worker commit a test that fails, when its acceptance requires the failure? The worker contract says to commit "only after its checks pass" (`skills/execute/SKILL.md:240`). | — | Closed (2026-12-07, live run in a scratch project). Yes. The lane A worker, on the session model, committed only `tests/test_average.py`, with no `failedAt`, no deviations and no change to `stats.py`. The grader passed SPEC-001 at lane A's HEAD, citing `AssertionError: 2.0 != 3`. Lane B's Sonnet worker then fixed `stats.py` without touching the test. One run, with a spec that says outright the test must fail. The spec drafter must write that wording (§4.5). |
| Q13 | Should `question.answered` events carry the answer text, or only a link (ADR-0005)? | — | Closed (2026-12-09, ADR-0005 bridge). Text, unless `board.redactAnswers` is true; then the event carries who answered, when and the thread link, not the text. |
| Q14 | Do feed events from several clones need ordering beyond `at` (ADR-0005)? | — | Open. Snapshots are ordered by tip commit time (`tip_time`), not `at`. Leaning: no for the feed. Ids deduplicate, and consumers sort feed events by `at`, then `id`. |
| Q15 | Which ADRs are ask-tier, and how does an ADR say so? Who classifies them (a fixed topic list, the ADR author, or you at acceptance), and can a change in tier reopen specs already approved by the lead (ADR-0006)? | — | Open. Until settled, only an ADR whose header says `- **Tier:** ask` is ask-tier. |
| Q16 | Can a doc set be accepted partially, for example the PRD and ADRs but not the plan, and which phases may the lead then run on what `accepted_files` covers (ADR-0006)? | — | Open. |

### Options decided inside this spec

| ID | Decision | Where |
|---|---|---|
| O1 | Call the feature-level document the **design spec** (`design.md`). A speclane **spec** stays the one-commit task. | Header, §3.6 |
| O2 | One phase per `/speclane:next` call by default; `chore` runs until it waits on you. | §4.2 |
| O3 | The status view's HTML goes to `${TMPDIR}`. | §6.2 |
| O4 | Item reconcile runs execute's state script, extracted at runtime from `${CLAUDE_PLUGIN_ROOT}/skills/execute/SKILL.md`, and passes execute's folder. | §4.1 |
| O5 | Items with no `type` use an internal `legacy` profile. | §3.7 |
| O6 | No runner agent. Chores converge with the existing grader agent on Sonnet, set per lane. (Revision 2's runner was dropped in revision 3.) | §4.3 |
| O7 | The inbox and status view read every local branch: in its worktree, or in a temporary detached worktree with hooks disabled. | §6.3 |
| O8 | Exit results of recorded phases are committed records, written once. | §4.1 |
| O9 | `spec`, `approve` and `execute` are derived from spec files and keep no record. | §3.2 |
| O10 | `implement` and `converge` are merged into one `execute` phase. | §3.2 |

## 10. Gaps from the second review, settled by the prototype

Each row was settled by running it in the [prototype](https://github.com/logdin/speclane/tree/claude/prototype-item-flows/prototype/item-flows). The scenario names are in `test_flowproto.py` unless marked.

| Gap | Rule | Where | Scenario |
|---|---|---|---|
| Human phases never get recorded | Derived phases need no record. For recorded human phases, `next` checks what you did before saying it waits. | §3.2, §4.2 | `test_chore_takes_new_plus_two_calls`, `test_human_phase_recorded_when_done` |
| Legacy items look stuck at `spec` | Derived phases reconcile from spec files; nothing is written | §3.7 | `test_legacy_item_reads_without_writing` |
| Finalize is mislabelled | A recorded phase; finalize's script writes the record with the verdict | §3.2 | (rule; the prototype's `finalize` callback writes `verdict`) |
| Redo, retry and unblock are undefined | Retry replaces a `fail` record. Redo deletes from that phase on, and also unblocks. | §4.2 | `test_retry_block_and_redo`, `test_blocked_spec_blocks_item_and_unblock_resumes` |
| Phases 8–10 can go backwards | Accepted for derived phases, by design | §3.2 | `test_new_draft_spec_reopens_approve` |
| Inbox items checked out elsewhere | `next` refuses and names the branch | §4.2, §6.3 | `test_inbox_reads_other_branches_and_next_refuses_elsewhere` |
| The plan's live exits use later phases | Each live exit names the waivers it uses; `review` goes into plan phase 6 | Plan | — |
| N6 is overstated | N6 covers only the writes `next` makes | PRD N6 | — |
| (new) Chores can't converge on Sonnet | Per-lane `grader` setting | §4.3 | `bug_lanes.test.mjs` (GAP scenario) |
| (new) implement and converge cost two calls | Merged into `execute` | §3.2 | call counts in `test_bug_flow_and_monotonic_after_fix` |

**Q12 is closed** by a live run (§9). **Still open:** the prototype read spec statuses from frontmatter, not through the real state script from `Spec:` trailers.
