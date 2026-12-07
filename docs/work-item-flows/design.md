# Design spec: Work-item flows

- **Status:** Draft for review (revision 3: test-first bugs and open gaps, after the second PR #1 review)
- **Date:** 2026-12-07
- **Implements:** [PRD](prd.md) · **Decisions:** [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) · [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) · [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) · [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md) · **Delivery:** [Plan](plan.md)

This document is the feature-level **design spec**. It is not a speclane spec, which is a thin task for one commit (O1).

Facts marked **(verified)** were checked on 2026-12-07 against this repository at `8ccbf40`, or against the source named. Facts marked **(unverified)** still need checking before the plan phase that depends on them.

**Revision 3** responds to the second review of PR #1:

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
 /speclane:new   README frontmatter: type, issue      phase · actor · output keys · exit check
 #issue | ask    phases/<phase>.md = exit records     flows = subsets, per type (§3.3)
                        │
         /speclane:next <item>                        /speclane:next   (no item)
           1. reconcile: current phase = first phase   → inbox over all local branches:
              with no pass record (never re-checks)       waiting on you, then ready
           2. actor is you? → say what to do
           3. else run phase → check output keys → run exit check once → write record → commit
                        │
     implement/converge reuse /speclane:execute + execute-lanes (spec lifecycle unchanged)
                        │
     board: all items × phases, from the same reconcile (§6.2)
```

- **Exit results are recorded, not recomputed.** A phase's exit check runs once, when the phase ends. Its result is committed as a record. Reconcile only reads records. This is the same rule speclane uses for spec statuses: they move forward only (§4.1).
- **One reconcile, three readers.** `/speclane:next`, the inbox and the board all read the same computed state (ADR-0003).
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
- **The state script prints only the specs that will run.** Its output has `input.lanes`, `held`, `awaiting`, `order` and `wouldSkip` (`skills/execute/SKILL.md:67`, `:171-188`). A board needs every spec, so it needs new fields (plan phase 2).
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
| Spec | `draft → approved → committed → done`, `blocked`, `skipped` | The state script, from `Spec:` trailers, plus you for `approved` | No |

An item is **`waiting-on-human`** when any of these holds:
- the current phase's actor is you;
- `questions.md` has an unanswered entry;
- a `committed` spec has `converge: untestable (n/m)`. Reconcile reads the `converge` field for this; the state script doesn't today.

An item is **`blocked`** when any of these holds:
- a spec is `blocked`;
- the current phase has a `fail` record and its retries are used up (two for agent phases).

An item is **`dropped`** only when you set `state: dropped` and a `dropped_reason` in its README. This is the one item field you edit by hand. Reconcile never overwrites it.

### 3.2 Phase library

The library has one canonical order (ADR-0002). A flow is a subset of it, in this order. "Output keys" are the frontmatter keys that the phase's record must carry. A script checks they are present and of the right kind. That is the extent of the "schema"; there is no schema language for markdown.

| # | Phase | Actor | Output keys (in `phases/<phase>.md`) | Exit check (run once, when the phase ends) |
|---|---|---|---|---|
| 1 | `intake` | agent drafts; you confirm the type | `type`, `ask`, `source` | You confirmed the type |
| 2 | `diagnose` | agent | `observed`, `expected`, `root_cause`, `confidence` (`confirmed` \| `inferred`), `test_plan` | Keys present. This check is weak on purpose: the real check of diagnose is SPEC-001's converge, which needs a test that fails at HEAD and exercises `root_cause` (ADR-0004). |
| 3 | `investigate` | agent | `question`, `answer`, `facts` (each `verified` \| `unverified`) | Every fact is marked; `answer` is present or the question is marked unanswerable |
| 4 | `decide` | agent writes; you accept ADRs | doc set (§3.6); the record lists the files | ADRs `Accepted`; no open Q blocks delivery phase 1 |
| 5 | `review` | reviewer agents | the report path | You dismissed or resolved each blocker |
| 6 | `spec` | `feature` and `refactor`: **you**, by running `/speclane:init`. `bug` and `chore`: agent (§4.5) | `specs` (list), `handoff` (`run` \| `skipped`) | Spec files and lanes table pass the state script's checks. For `feature` and `refactor`, the hand-off report exists. |
| 7 | `approve` | you (or `auto` where allowed) | — | Every spec is `approved` or later |
| 8 | `implement` | workers | — | Every spec is `committed` or later (from trailers) |
| 9 | `converge` | grader agent (§4.3) | — | Every spec is `done` |
| 10 | `finalize` | reviewers | report path | Today's done gate and validation report |
| 11 | `deploy` | you or a configured command | `sha`, `env`, `at`, `how` | Record exists (Q10) |
| 12 | `verify-deployed` | agent or you | `checks`, `result` | `result: pass` |
| 13 | `report` | agent | an ADR or plan draft path | The file exists with status `Proposed` |

- **Phases 8–10 are recomputed, not recorded.** Their checks read spec statuses, which already move forward only. So they can't go backwards.
- **Phases 6–10 call today's commands.** The flow doesn't replace them.

### 3.3 Flows

| Type | Phases | What differs |
|---|---|---|
| `feature` | intake · decide · review · spec · approve · implement · converge · finalize · deploy · verify-deployed | Today's path, with the doc set and the deploy checks added |
| `bug` | intake · diagnose · spec · approve · implement · converge · finalize · deploy · verify-deployed | Diagnose first. The agent drafts two specs in two lanes: SPEC-001 commits a failing regression test, and SPEC-002 (lane B, depends on A) makes it pass (ADR-0004). Then it runs the hand-off check. `hotfix: true` waives finalize's reviewers but keeps the high-risk verify. |
| `refactor` | intake · decide · spec · approve · implement · converge · finalize | Converge mode `behaviour-unchanged`. Decide needs only the ADR; the other docs are waived by default. |
| `chore` | intake · spec · approve · implement · converge | The agent drafts one spec, with no hand-off check. Sonnet worker. Converge mode `gate`. No grader-model call (R11). Runs until it waits on you (O2). |
| `spike` | intake · investigate · report | No commits under `Spec:`. The report can seed a `feature` with `/speclane:plan --from`. |

### 3.4 Item layout

```
{workDir}/items/<slug>/
  README.md            frontmatter: type, issue, parent, hotfix, waivers, state (dropped only); then today's README
  questions.md         Q&A between agents and you (§4.4)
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
# …other output keys…
---
<the phase's notes>
```

### 3.6 Feature doc set and IDs

The decide phase writes the document set from §2.5 into `docs/`, with `design.md` for the design spec (O1). An unneeded document is waived with a reason.

- **IDs make readiness checkable by a script.** The plan's "Blocked on" table lists Q and ADR IDs for each delivery phase. A delivery phase is ready when every blocker is closed or `Accepted`. This check runs when `/speclane:next` is about to start that phase. It isn't re-run afterwards, so a new Q added later doesn't move a started phase backwards.
- **Converge criteria may cite R-IDs.** Each requirement can then be traced to a commit.

### 3.7 Legacy items (v5)

An item whose README has no `type` uses the internal **`legacy`** profile. It is not a sixth type.

- Its flow is: spec · approve · implement · converge · finalize.
- Earlier phases count as implicitly waived.
- Reconcile reads a legacy item without writing to it.
- `/speclane:next` adds `type: feature` and the implied waivers only when you advance the item with it.
- `/speclane:execute` and `/speclane:finalize` keep working on legacy items unchanged (N2).

## 4. Mechanics

### 4.1 Reconcile an item

Reconcile is a read-only script. It runs no exit checks and runs no commands except `git`.

1. Read the README frontmatter, the waivers (config and item), and `phases/*.md`.
2. Walk the flow in canonical order, skipping waived phases. The current phase is the first one that:
   - has no `exit: pass` record (for phases 1–7 and 11–13); or
   - fails its spec-status check (for phases 8–10).
3. Only once `specs/` exists, run today's state script without `--write`. Use `${CLAUDE_PLUGIN_ROOT}/skills/execute/SKILL.md` and pass execute's folder as the skill-folder argument (O4).
4. Work out the state (§3.1).

**Options considered for how exit results are kept:**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **A committed record per phase, written once (chosen)** | A commit per phase transition | Phases move forward only, as spec statuses do | When a record is wrong. Fix: delete it in a commit, and the phase runs again. |
| Recompute every exit check on each reconcile | Commands run on every inbox call | Nothing stored | At once. Diagnose's "repro fails" turns false after the fix, and the item drops back. |
| Cache the phase in README frontmatter | One field | Frontmatter becomes the source, against ADR-0003 | When the cache and git disagree with nothing to settle it |

**The deciding reason:** speclane's spec statuses work because they only move forward and are recorded. Item phases need the same property.

### 4.2 `/speclane:next`

- **With an item:**
  1. Reconcile.
  2. If the item is `waiting-on-human`, print exactly what to do and stop: "run `/speclane:init 42-…`", "approve SPEC-001", or "answer Q2 in questions.md".
  3. Otherwise run the current phase.
  4. Check the output keys. Run the exit check once, and write the record.
  5. Commit the record with `chore(items): <slug> <phase> <pass|fail>`, through a script (N6).
  6. Repeat for the next phase only if the type runs until waiting (O2).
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

- **`gate` needs one change in `execute-lanes`:** a per-lane grader model, like today's per-lane `worker`. The prototype checks this in the harness (§10).
- **For chores, the worker and grader are both on Sonnet.** That gives up the different-model split. It is acceptable because the verdict comes from commands, not judgement.

**Log line wording.** `execute-lanes` logs `converge pass`, not `→ done`. Only the skill's results step decides `done`, because a pass behind a blocked spec stays `committed` (§2.1).

### 4.4 Questions

`questions.md` is a list of entries, each with: id, phase, who asked, the question, an answer, and the date answered.

- **An agent asks** through a script that appends an entry. The item becomes `waiting-on-human`.
- **You answer** in the file, or in chat and the skill writes it.
- **The next `/speclane:next`** passes the answers to the phase that asked.

### 4.5 The spec phase for bug and chore

`/speclane:init` is yours to start (§2.1), and it is built for plans with several specs and lanes. For `bug` and `chore`, `/speclane:next` drafts the one spec itself:

- It uses `skills/init/spec-template.md`.
- It writes a one-lane table: `A | SPEC-001 | default or sonnet | —`.
- It writes both through a script, so nothing hits the `.claude/` approval prompt.
- For `bug`, it then dispatches `speclane:handoff-check` once, as init does.
- For `chore`, it skips the hand-off check.

The state script's pre-flight checks still apply.

### 4.6 Waivers

A waiver names a phase, or an output inside a phase, and gives a reason. Config waivers apply to every item of the type. Item waivers add to them. An item can't remove a config waiver.

Reconcile treats a waived phase as passed. The board shows it struck through, with its reason. A waiver without a reason is a pre-flight error.

## 5. Config

New keys in `.claude/speclane.json`, all optional:

```json
{
  "flows": {
    "chore": { "approve": { "actor": "auto" }, "run": "until-waiting" },
    "bug":   { "waive": { "deploy": "library", "verify-deployed": "library" } }
  },
  "intake": {
    "labels": { "bug": "bug", "enhancement": "feature", "documentation": "chore", "refactor": "refactor", "question": "spike" }
  }
}
```

- **`flows.<type>`** can only waive phases, set parameters (including `run`) and set actors where the library allows a choice (ADR-0002). An unknown phase or setting is a pre-flight error.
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

### 6.2 Board (plan phase 5)

- **`/speclane:status`** prints a terminal table. It also writes one self-contained HTML file to `${TMPDIR}/speclane-status.html`.
- **Rows** are items, from every local branch (§6.3). **Columns** are phases in canonical order. Waived cells are struck through, with the reason on hover. `waiting-on-human` items come first.
- **With an item,** it shows that item's lanes and specs, coloured by spec status.
- **It is read-only.**

**Options considered for where the HTML goes (O3):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **`${TMPDIR}` (chosen)** | None | A local file that you open | When you want a link to share |
| `reports/status.html` in the item | None | Execute's bookkeeping `git add` would commit a copy that goes stale | The first time the copy disagrees with git |
| Publish a Claude artifact | Depends on artifact tools | A plugin dependency it can't count on | Headless runs |

### 6.3 Inbox, across branches

Items and their exit records live on whichever branch the work happens on. That includes the worktrees of other sessions, which share the repository's branches. If the inbox read only the current checkout, it would miss most items.

- **Reading:** the inbox lists `refs/heads/*`. For each branch it reads `{workDir}/items/*/README.md` and `phases/*.md` with `git show <branch>:<path>`, without checking anything out.
- **One item on several branches:** the copy with the furthest phase wins, and the board shows its branch.
- **Spec statuses on other branches:** read from spec frontmatter as committed on that branch. Trailers are reconciled only for the current checkout. The board marks those rows "as of the last run".
- **Not covered:** uncommitted changes in other worktrees.

**Options considered (O7):**

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Read every local branch through git (chosen)** | One `git show` per file per branch | Committed state only | When most work sits uncommitted for long stretches |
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
- **Reconcile:**
  - the current phase follows the records, and a later pass never re-opens an earlier phase;
  - waivers pass a phase;
  - legacy items start at `spec` and nothing is written;
  - no state script runs before `specs/` exists.
- **Inbox:** finds items on another branch with `git show`; the furthest phase wins.
- **`/speclane:next`:**
  - one phase per call, or until waiting for `chore`;
  - stops on `waiting-on-human` with the right instruction;
  - every write goes through a script.
- **Converge modes, in the workflow harness:**
  - a chore lane converges on Sonnet, and no call uses the grader model;
  - a two-lane bug: lane B runs only after SPEC-001 converges, and a SPEC-001 whose test passes is a converge `fail`.
- **Board:** escapes spec text; writes nothing in the repo; leaves the working tree unchanged.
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
| Q12 | Will a lane A worker commit a test that fails, when its acceptance requires the failure? The worker contract says to commit "only after its checks pass" (`skills/execute/SKILL.md:240`). | Plan phase 4 | Open. Needs a live run; the harness can't show a model's reading of the contract. |

### Options decided inside this spec

| ID | Decision | Where |
|---|---|---|
| O1 | Call the feature-level document the **design spec** (`design.md`). A speclane **spec** stays the one-commit task. | Header, §3.6 |
| O2 | One phase per `/speclane:next` call by default; `chore` runs until it waits on you. | §4.2 |
| O3 | The board's HTML goes to `${TMPDIR}`. | §6.2 |
| O4 | Item reconcile runs execute's state script, extracted at runtime from `${CLAUDE_PLUGIN_ROOT}/skills/execute/SKILL.md`, and passes execute's folder. | §4.1 |
| O5 | Items with no `type` use an internal `legacy` profile. | §3.7 |
| O6 | No runner agent. Chores converge with the existing grader agent on Sonnet, set per lane. (Revision 2's runner was dropped in revision 3.) | §4.3 |
| O7 | The inbox and board read every local branch through `git show`. | §6.3 |
| O8 | Exit results are committed records, written once (§4.1). | §4.1 |

## 10. Known gaps, to settle with the prototype

The second review found these. They concern state semantics that a running prototype answers better than another paper revision. Each will be fixed here once the prototype has settled it.

| Gap | The problem | Prototype candidate |
|---|---|---|
| Human phases never get recorded | `next` stops when an item waits on you, so nothing writes the record for `approve`, `intake`, `decide` or the feature `spec` phase. The item waits forever. | Before saying an item waits on you, run the human phase's exit check. On a pass, write the record with `checked_by: human` and continue. |
| Legacy items look stuck at `spec` | They have no records, and reconcile won't write any | For legacy items, work out `spec` and `approve` from spec statuses instead of records |
| Finalize is mislabelled | Its check is a validation report, not spec statuses; the report may not be committed | Make finalize a recorded phase whose record keeps the verdict |
| Redo, retry and unblock are undefined | Deleting one record leaves later ones in place. "Written once" conflicts with `attempt`. There is no way to unblock an item. | Redo deletes the record for that phase and every later one, in one commit. A `fail` record is replaced by the next attempt's record. Unblock means deleting the `fail` record. |
| Phases 8–10 can go backwards | Unblocking a spec or adding a draft reopens implement or converge | Accept it: these phases mirror spec statuses on purpose, and going back is correct there |
| Inbox items checked out elsewhere | `next` can't act on an item whose branch is checked out in another worktree | `next` refuses an item whose winning copy isn't on the current branch, and names that branch |
| The plan's live exits use later phases | Phase 3's exit needs intake (phase 4) and decide (phase 6). Phase 4's needs deploy (phase 7). `review` has no phase. | Each live exit names the waivers it uses. `review` goes into phase 6. |
| N6 is overstated | init, finalize and decide still write with the Write tool | Limit N6 to the writes `next` makes |
