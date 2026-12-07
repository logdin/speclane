# Design spec: Work-item flows

- **Status:** Draft for review
- **Date:** 2026-12-07
- **Implements:** [PRD](prd.md) · **Decisions:** [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) · [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) · [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) · [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md) · **Delivery:** [Plan](plan.md)

This document is the feature-level **design spec**. It is not a speclane spec, which is a thin task for one commit (O1).

Facts marked **(verified)** were checked on 2026-12-07 against this repository at `8ccbf40`, or against the source named. Facts marked **(unverified)** still need checking before the plan phase that depends on them.

## 1. Overview

```
 intake ──► item (repo files)                        phase library (built in)
 /speclane:new   README frontmatter: type, state      verb · actor · output@schema · exit check
 #issue | ask    phases/*.md  questions.md  specs/    flows = subsets, per type (§3.3)
                        │
         /speclane:next <item>                        /speclane:next   (no item)
           1. reconcile: compute phase from files+git    → inbox: waiting on you, then ready
           2. actor is you?  → say what it waits on
           3. else run phase → validate schema → exit check
                        │
     execute phase reuses /speclane:execute + execute-lanes (spec lifecycle unchanged)
                        │
     board: all items × phases, generated from the same reconcile (§6.2)
```

- **One reconcile, three readers.** `/speclane:next`, the inbox and the board all read the same computed state, so they can't disagree (ADR-0003).
- **Phases carry the process.** A flow is a list. The checking lives in the phase library, which is tested (ADR-0002).
- **The spec lifecycle doesn't change.** Execute, converge and the trailer rules stay as they are in `skills/execute/SKILL.md` (ADR-0001).

## 2. Verified source facts

### 2.1 speclane today (verified)

- **No type concept.** Searching `skills/`, `docs/runbook.md` and `schema/` for bug, chore, spike, refactor, kind or `type:` finds only the bookkeeping commit message `chore(specs): …` (`skills/execute/SKILL.md:360`).
- **One path:** plan → review-plan → init → approve → execute → finalize → merge (`docs/runbook.md:7-20`).
- **Spec statuses:** `draft → approved → committed → done`, plus `blocked` and `skipped` (`docs/runbook.md:28`). Reconcile is in the state script (`skills/execute/SKILL.md:130-163`).
- **The state script prints only the specs that will run.** Its output has `input.lanes` (approved and committed specs not held), `held`, `awaiting`, `order` and `wouldSkip` (`skills/execute/SKILL.md:67`, `:171-188`). A board needs every spec, so it needs new fields (plan phase 2).
- **Issues are already referenced.** The README has `Issue: #N`. Spec commits carry `Refs: #N`, and only the merge commit says `fixes #N` (`skills/execute/SKILL.md:261`, `docs/runbook.md:56`).
- **Workflow test harness.** It runs the script body with `(args, agent, log, parallel)` only (`tests/workflow/harness.mjs:14`). It has no `phase()`, so workflows must set the group with `opts.phase`. Tests assert on labels and on the `meta` phase titles (`tests/workflow/execute.test.mjs:10-12`).

### 2.2 Claude Code Workflow display (verified against the workflow-authoring reference, 2026-12-07)

- **The run display is built from three things only:** phase groups (`meta.phases`, `phase()`, `opts.phase`), agent labels, and `log()` lines. There is no status badge per item and no custom rendering.
- **`meta` must be a plain literal**, so it can't list lane names that come from `args`.
- **A `phase()` or `opts.phase` with no matching `meta` entry gets its own progress group.** How those groups are ordered in `/workflows` is **(unverified)** (Q1).
- **The display lasts for the session.** It can't be the lifecycle view.

### 2.3 Vercel Board (read from the launch post, 18 Nov 2026, via a subagent summary on 2026-12-07)

- **Model:** board → channels → threads. Labels are key=value pairs. Tasks can be claimed with expiring leases, carry dependencies, and are filtered by readiness. Posts can be checked against schemas with versions, such as `security-finding@1`. Watchers wake agents on changes.
- **No phases, gates or approval primitive** are described.
- **Storage and pricing are (unverified).** The docs pages weren't read. The post implies a Vercel-hosted store, and it is early access.

### 2.4 Ticketing for agents (LangChain essay, 6 Dec 2026, via a subagent summary on 2026-12-07)

- **Framing only.** No schema or mechanics.
- **Who creates and who does the work sets what a ticket carries:**
  - human → agent: scope and the definition of done;
  - agent → human: blockers and approvals;
  - agent → agent: how the work breaks down.
- **Closed tickets are where results get measured.**
- **For speclane:** agent → human is the weak spot. Approvals, blocked specs and untestable criteria exist, but nothing gathers them across items.

### 2.5 A docs-first design process (from another project of the author; general knowledge, not checked for this repo)

- A major feature starts as an issue. A docs-only PR adds a README, ADRs, PRD, design spec and plan. Each plan phase ships as one PR that says "Part of #N", and the last says "Closes #N".
- **IDs are never renumbered:** G (goal), R (requirement, naming its goal), N (non-functional), Q (open question, naming what it blocks), O (option inside the spec), ADR-NNNN.
- **Each fact is marked verified or unverified.** An unverified fact that a phase depends on becomes a Q.
- **Optional documents are struck out with a reason.**
- **Each plan phase has an exit, a deploy check and a rollback.**
- **Phase checkboxes on the issue are ticked by hand.** This design computes them instead (ADR-0003).
- These docs follow that format as a first test of it.

## 3. Domain model

### 3.1 Two lifecycles

| Level | States | Who moves it | Changes per type? |
|---|---|---|---|
| Item | phase (from the flow) and state: `active`, `waiting-on-human`, `blocked`, `done`, `dropped` | Computed by reconcile | Yes: the flow |
| Spec | `draft → approved → committed → done`, `blocked`, `skipped` | Reconcile from `Spec:` trailers, plus you for `approved` | No |

An item is `waiting-on-human` when any of these holds:
- the current phase's actor is you;
- `questions.md` has an unanswered question;
- a spec is `untestable` and needs `manual`.

An item is `blocked` when a spec is `blocked`, or when a phase's exit check failed and its retry budget is used up.

### 3.2 Phase library

The library has one canonical order (ADR-0002). A flow is a subset of it, in this order.

| # | Phase | Actor | Writes | Output schema | Exit check |
|---|---|---|---|---|---|
| 1 | `intake` | agent, then you confirm the type | README frontmatter | `intake@1` {type, ask, source} | Type set and confirmed; ask not empty |
| 2 | `diagnose` | agent | `phases/diagnose.md` | `diagnose@1` {repro_cmd, observed, expected, root_cause, confidence: confirmed \| inferred} | `repro_cmd` fails at HEAD |
| 3 | `investigate` | agent | `phases/investigate.md` | `investigate@1` {question, findings[], facts[] each verified \| unverified} | Every fact marked; the question is answered or marked unanswerable |
| 4 | `decide` | agent writes; you accept ADRs | design-doc set (§3.6) | IDs and statuses in headers | ADRs `Accepted`; no open Q blocks delivery phase 1 |
| 5 | `review` | reviewer agents | `reviews/` | existing review-plan report | No unresolved blocker, or you dismissed it |
| 6 | `spec` | agent | `specs/`, lanes table | existing spec template | Hand-off check has no blockers (existing) |
| 7 | `approve` | you (or `auto` where allowed) | spec `status: approved` | — | Every spec approved or dropped |
| 8 | `implement` | workers | commits with `Spec:` | existing worker contract | A trailer commit for each spec (existing) |
| 9 | `converge` | grader, or commands | converge results | existing; mode per type (§4.3) | Every spec `done` |
| 10 | `finalize` | reviewers | `reports/validation-*.md` | existing | Existing done gate and validation |
| 11 | `deploy` | you or a command | `phases/deploy.md` | `deploy@1` {sha, env, at, how} | Record exists for a merged sha |
| 12 | `verify-deployed` | agent or you | `phases/verify-deployed.md` | `verify@1` {checks[], result} | `result: pass` |
| 13 | `report` | agent | an ADR draft or a plan draft | ADR template | File exists with status `Proposed` |

Phases 6–10 already exist as `/speclane:init`, `/speclane:execute` and `/speclane:finalize`. The flow calls them; it doesn't replace them.

### 3.3 Flows

| Type | Phases | What differs |
|---|---|---|
| `feature` | intake · decide · review · spec · approve · implement · converge · finalize · deploy · verify-deployed | Today's path, with the doc set and deploy checks added |
| `bug` | intake · diagnose · spec · approve · implement · converge · finalize · deploy · verify-deployed | Diagnose first. Converge mode `fail-before-pass-after` (ADR-0004). Finalize runs only the routed reviewers. `hotfix: true` skips finalize reviewers but keeps the high-risk verify. |
| `refactor` | intake · decide · spec · approve · implement · converge · finalize | Converge mode `behaviour-unchanged`. Decide needs only the ADR; the other docs are waived by default. |
| `chore` | intake · spec · approve · implement · converge | One spec. Sonnet worker. Converge mode `gate`. No Opus call (R11). |
| `spike` | intake · investigate · report | No commits under `Spec:`. The report can seed a `feature` with `--from`. |

### 3.4 Item layout

```
{workDir}/items/<slug>/
  README.md            frontmatter: type, state, phase (cache), issue, parent, waivers; then today's README
  questions.md         Q&A between agents and you (§4.4)
  phases/              diagnose.md, investigate.md, deploy.md, verify-deployed.md
  docs/                feature doc set (§3.6), when the decide phase runs
  specs/  reports/  reviews/   as today
```

- **Slug from an issue:** `<number>-<short-title>`, such as `42-search-date-filter`.
- **`phase` and `state` in frontmatter are a cache.** Only reconcile writes them, as with spec frontmatter today.

### 3.5 Item README frontmatter

```yaml
---
type: bug                 # feature | bug | refactor | chore | spike; none = feature (N2)
issue: 42                 # optional
parent: null              # a feature's item slug, for a delivery-phase item (Q4)
hotfix: false             # bug only
waivers:                  # phase or output → reason
  deploy: "library; nothing to deploy"
state: active             # cache, written by reconcile
phase: diagnose           # cache, written by reconcile
---
```

### 3.6 Feature doc set and IDs

The decide phase writes the document set from §2.5 into `docs/`, with `design.md` for the design spec (O1). An unneeded document is waived with a reason in `waivers`.

- **IDs make readiness mechanical.** The plan's "Blocked on" table lists Q and ADR IDs for each delivery phase. Reconcile reads the Q table's status and the ADR headers. A delivery phase is ready when all of its blockers are closed or Accepted.
- **Converge criteria may cite R-IDs.** Each requirement can then be traced to a commit.

## 4. Mechanics

### 4.1 Reconcile an item

A script works out the item's phase and state from its files and git. It runs these steps in order:

1. Run today's state script for the item's specs (`skills/execute/SKILL.md:54`), without `--write`.
2. Walk the flow in canonical order. Skip waived phases. The current phase is the first one whose exit check doesn't hold.
3. Work out the state (§3.1).
4. With `--write`, store `phase` and `state` in the README frontmatter cache.

Exit checks that only read files are cheap. Checks that run commands (`repro_cmd`, gate commands) run only for the current phase, not on every reconcile.

### 4.2 `/speclane:next`

- **With an item:**
  1. Reconcile.
  2. If the state is `waiting-on-human`, print what it waits on and stop.
  3. Otherwise run the current phase's skill, then validate its output against its schema.
  4. Run the exit check, reconcile again, and print the new phase.
- **Without an item:** reconcile every item read-only. Print the inbox: `waiting-on-human` items first, then `active` items whose current phase an agent can run.

**Options considered for how much one call does (O2):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **One phase per call (chosen)** | You type `/speclane:next` more often | You see every phase result before the next one starts | When a chore's three agent phases feel like busywork |
| Run until the item waits on you or fails | One call per stretch of agent work | Several phases run without a look from you | When an early phase's output is wrong and later phases build on it |

**The deciding reason:** you can see each phase's exit result, which is the point of having phases. Switch to running until it waits, for `chore` only, if one phase per call proves tedious. The `approve: auto` setting already allows that.

### 4.3 Converge modes

| Mode | Used by | Check |
|---|---|---|
| `criteria` | feature (today's behaviour) | Grader judges each criterion |
| `fail-before-pass-after` | bug | Regression test fails at the parent of the first `Spec:` commit and passes at HEAD; grader judges the rest (ADR-0004) |
| `behaviour-unchanged` | refactor | Existing tests pass at HEAD; no test file changed except moves; no public API diff beyond what the spec lists |
| `gate` | chore | `commands.gate` passes. No grader agent |

### 4.4 Questions

`questions.md` is a list of entries, each with: id, phase, who asked, the question, an answer, and the date answered.

- **An agent asks** by appending an entry. The item becomes `waiting-on-human`.
- **You answer** by filling in the answer, either in the file or in chat; the skill writes it.
- **The next `/speclane:next`** passes the answers to the phase that asked.

This is the file-based version of a Board thread reply or a ticket comment (§2.3, §2.4).

### 4.5 Waivers

A waiver names a phase, or an output inside a phase, and gives a reason. Reconcile treats a waived phase as passed. The board shows it struck through, with its reason. A waiver without a reason is a pre-flight error.

## 5. Config

New keys in `.claude/speclane.json`, all optional:

```json
{
  "flows": {
    "chore": { "approve": { "actor": "auto" } },
    "bug":   { "waive": { "deploy": "library", "verify-deployed": "library" } }
  },
  "intake": {
    "labels": { "bug": "bug", "enhancement": "feature", "documentation": "chore", "refactor": "refactor", "question": "spike" }
  }
}
```

- **`flows.<type>`** can only waive phases, set parameters and set actors (ADR-0002). An unknown phase or setting is a pre-flight error.
- **`intake.labels`** maps issue labels to types. The default map uses GitHub's standard labels. An issue with no mapped label gets a type suggested by intake, which you confirm.

## 6. Surfaces

### 6.1 Run display in `/workflows` (plan phase 1)

- `execute-lanes` sets `opts.phase` to `Lane A`, `Lane B`, and so on, instead of `Converge`, `Implement` and `Fix`. Labels don't change.
- `meta.phases` is removed, since it can't list lane names.
- `log()` writes a line for each spec status change: `SPEC-002 committed (lane A)`, `SPEC-002 converge pass → done`, `SPEC-002 blocked: <reason>`, `lane B skipped: depends on A`.

### 6.2 Board (plan phase 5)

- **`/speclane:status`** prints a terminal table. It also writes one self-contained HTML file to `${TMPDIR}/speclane-status.html`.
- **Rows** are items. **Columns** are phases from the canonical order. Waived cells are struck through with their reason on hover. `waiting-on-human` items come first.
- **With an item,** it shows that item's lanes and specs, coloured by spec status.
- **It is read-only.** It calls no git command that writes.

**Options considered for where the HTML goes (O3):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **`${TMPDIR}` (chosen)** | None | A local file that you open | When you want a link to share |
| `reports/status.html` in the item | None | Execute's bookkeeping `git add` would commit a copy that goes stale | The first time the committed copy disagrees with git |
| Publish a Claude artifact | Depends on artifact tools | A plugin dependency it can't count on | Headless runs |

**The deciding reason:** generated state should never be committed next to the state it was generated from.

### 6.3 Inbox

`/speclane:next` without an item (§4.2).

### 6.4 Intake

`/speclane:new <#issue | "ask"> [--type T]` reads the issue with `gh issue view` when given a number. It proposes a type from `intake.labels`, or from the text, and asks you to confirm it. Then it creates the item folder.

Writing a label back to the issue is outward-facing. It happens only when you say yes.

## 7. Budgets

Model calls per item, at the happy path:

| Flow | Session model | Sonnet | Grader (`graderModel`, default `claude-opus-4-6`) |
|---|---|---|---|
| chore | intake, spec | 1 worker | 0 |
| bug | intake, diagnose, spec | 0–1 worker | 1 converge per spec, plus 1 hand-off check |
| feature | as today, plus the doc set | per lane | as today |

**If cost becomes a problem:** waive `review` for small features first. The grader stays, since it is the independent check (G5).

## 8. Testing

Fixtures: scratch repos built by `tests/scripts/test_scripts.py`, with one item per type in each of these states: new, mid-flow, waiting on you, blocked and done.

Cases:
- **Reconcile:**
  - the current phase follows the canonical order;
  - waivers pass a phase;
  - an item with no type is a `feature` (N2);
  - a v5 item runs unchanged.
- **`/speclane:next`:**
  - runs one phase per call;
  - stops on `waiting-on-human`;
  - the inbox orders items correctly.
- **Converge modes:**
  - `fail-before-pass-after` fails a test that passes at the parent;
  - `gate` makes no agent call;
  - `behaviour-unchanged` flags an edited test.
- **Board:**
  - escapes spec text;
  - writes nothing in the repo;
  - leaves the working tree unchanged.
- **Workflow harness:**
  - every agent in lane A has `phase: 'Lane A'`;
  - the log lines appear for pass, fix round and blocked.

## 9. Open questions

| ID | Question | Blocks | Status / leaning |
|---|---|---|---|
| Q1 | How does `/workflows` order groups that aren't in `meta.phases`? | Plan phase 1 exit | Open. Check in the phase 1 smoke run. |
| Q2 | Does `CLAUDE_SKILL_DIR` point at the running skill's own folder, so `../execute/SKILL.md` resolves? | Plan phase 5 | Open. Execute already uses it this way (`skills/execute/SKILL.md:54`). |
| Q3 | Can converge run a test at an older commit without touching the session's working tree? | Plan phase 4, ADR-0004 | Open. Leaning: a temporary `git worktree add` at the parent commit, removed afterwards. |
| Q4 | Is a feature's delivery phase a child item (`parent:`) or a folder inside the feature item? | Plan phase 6 | Open. Leaning: a child item, which keeps one folder layout and lets `execute` stay as it is. |
| Q5 | Does `gh issue view --json` return GitHub's native issue type? | Plan phase 4 (intake) | Open (unverified). Fall back to labels. |
| Q6 | Do existing v5 items need migrating? | Plan phase 2 | Open. Leaning: no. No `type` means `feature`, and the cache is written on the next reconcile. |
| Q7 | Should `approve: auto` be the default for `chore`? | Plan phase 4 | Open. Leaning: no. Default to you, and let a project opt in. |
| Q8 | When parallel sessions arrive, do items need claims with leases? | — (later) | Open. Leaning: frontmatter `claimed_by` and `lease_until`, added only then. |
| Q9 | What is the ad-hoc baseline for "fewer follow-up fixes"? | — (success measure) | Open. Leaning: commits that reference the same issue within 14 days, over the prior 3 months. |

### Options decided inside this spec

| ID | Decision | Where |
|---|---|---|
| O1 | Call the feature-level document the **design spec** (`design.md`). A speclane **spec** stays the one-commit task. | Header, §3.6 |
| O2 | `/speclane:next` runs one phase per call. | §4.2 |
| O3 | The board's HTML goes to `${TMPDIR}`. | §6.2 |
| O4 | The status skill runs execute's state script, extracted at runtime from `skills/execute/SKILL.md`, instead of a copy. The tests already extract it this way (`tests/scripts/test_scripts.py:21-27`). | §4.1, §6.2 |
