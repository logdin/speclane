# PRD: Work-item flows in speclane

- **Status:** Draft for review (revision 4: rules settled by the prototype)
- **Date:** 2026-12-07
- **Decisions:** [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) (types as profiles) · [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) (built-in phases) · [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) (repo is the record) · [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md) (bug acceptance)
- **Design:** [Design spec](design.md) · **Delivery:** [Plan](plan.md)

## Problem

speclane has one path, built for a feature that needs several specs. A bug, a dependency bump or a question doesn't fit it. Today you either push small work through the whole path, which costs Opus calls and several commands, or you skip speclane and type an ad-hoc prompt.

Ad-hoc prompts fail in known ways:

- the agent fixes a bug it never reproduced;
- "done" means the agent stopped;
- the agent grades its own work;
- context is lost between sessions;
- nothing records what happened.

speclane also gives no view of where an item stands. You find out that you are the blocker by re-running a command. `/workflows` shows a run's agents grouped by kind of work, not by lane, and only for the length of the session.

## Goals

| ID | Goal |
|---|---|
| G1 | Each kind of work follows a flow sized to it. |
| G2 | Small work costs less through speclane than around it. |
| G3 | Any session, and you, can see an item's phase and who it is waiting on. |
| G4 | It runs without anyone whose job is to manage it. A project's config is a few lines. |
| G5 | Something other than the agent that did a phase checks its exit. |

## Non-goals

- A hosted store, a sync service, or two-way sync with a tracker (ADR-0003).
- Phases defined in project config (ADR-0002).
- Claiming and leases for parallel sessions. Lanes stay serial (Design §9, Q8).
- Custom fields. A phase's output file is its field.
- Replacing GitHub Issues as where people file work.

## Users

- **Primary:** an engineer running Claude Code in a terminal or the desktop app, alone or in a small team, on a repo with speclane installed.
- **Secondary:** agents acting in a phase: workers, the converge grader, reviewers. They read the flow to know what to do and what counts as done.

## User stories

1. Issue #42 says search results ignore the date filter. You run `/speclane:new #42`. Intake reads the `bug` label and asks you to confirm the type.
   - `/speclane:next 42-search-date-filter` runs diagnose, which records the root cause and a test plan.
   - The next call drafts two specs and runs the hand-off check: SPEC-001 adds a regression test that must fail, and SPEC-002 makes it pass. You approve them.
   - Execute runs lane A: the grader confirms the new test fails at HEAD and exercises the root cause. Lane B commits the fix, and the grader confirms the same test passes.
2. You need to bump a lint dependency. `/speclane:new "bump eslint to 9.x" --type chore` creates an item.
   - `/speclane:next` drafts one spec and stops for your approval. Chores run until they wait on you.
   - After you approve, a second `/speclane:next` runs a Sonnet worker and the gate commands.
   - No grader-model call is made.
3. You come back after a week and run `/speclane:next`. It lists two items waiting on you, from two different branches: a spec to approve, and a question from diagnose about which time zone the filter should use. You answer the question in the item's `questions.md`. The next call resumes from your answer.
4. A new data source needs a design. The `feature` flow's decide phase writes the doc set: README, ADR, PRD, design spec and plan.
   - At the spec phase, `/speclane:next` tells you to run `/speclane:init`. Init is yours to start.
   - Later, `/speclane:next` refuses to start delivery phase 2 while Q3, which it is blocked on, is still open.
5. During `/speclane:execute`, `/workflows` shows Lane A and Lane B as separate groups, with lines such as `SPEC-002 converge pass`.

## Requirements

### Functional

| ID | Requirement | Goal |
|---|---|---|
| R1 | Every item has one of five types: `feature`, `bug`, `refactor`, `chore`, `spike`. Intake proposes it, and you confirm. | G1 |
| R2 | Each type follows its flow from [Design §3.3](design.md#33-flows). | G1 |
| R3 | A project can waive a phase with a reason, set phase parameters, and set a phase's actor where the library allows it. | G4 |
| R4 | `/speclane:next <item>` runs the item's current phase and its exit check once, then commits the result as a record. If the phase's actor is you, it says exactly what to do. It runs one phase per call, or until the item waits on you for types set that way. | G3 |
| R5 | `/speclane:next` without an item lists the inbox across every local branch: items waiting on you, then items ready to run. | G3 |
| R6 | A `bug` item is fixed test-first: SPEC-001 commits a regression test that the grader confirms fails at HEAD, and SPEC-002 makes the grader confirm it passes (ADR-0004). | G5 |
| R7 | Each phase's record carries required frontmatter keys, which a script checks before the exit check runs. | G5 |
| R8 | An agent can ask a question in the item's `questions.md`. The item then waits on you, and your answer resumes it. | G3 |
| R9 | A board shows every item, with one column per phase. It highlights items waiting on you and shows waived phases with their reasons. | G3 |
| R10 | The `execute-lanes` run display groups agents by lane, with a log line for each spec status change. | G3 |
| R11 | The `chore` flow makes no grader-model call and no hand-off check. Its acceptance is the project's gate commands, checked by the converge agent on Sonnet. | G2 |
| R12 | `/speclane:new` takes a GitHub issue number or a plain request. A label map in config sets the type for issues. | G1 |
| R13 | The `feature` decide phase writes the design-doc set with stable IDs. A delivery phase is ready only when everything it is blocked on is closed. | G5 |
| R14 | The `deploy` and `verify-deployed` phases record evidence: what was deployed, where, and what was checked. | G5 |

### Non-functional

| ID | Requirement |
|---|---|
| N1 | No new service, credential or store. State lives in repo files and git (ADR-0003). |
| N2 | Existing v5 work items run unchanged under `/speclane:execute` and `/speclane:finalize`. Items with no type use the `legacy` profile, which starts at `spec`, and nothing is written to them until you advance them with `/speclane:next`. |
| N3 | Existing tests pass unchanged, apart from tests that assert display phase names (plan phase 1). |
| N4 | A script computes an item's phase from committed records. No skill works it out from memory, and no past exit check is re-run. |
| N5 | Each release updates `CHANGELOG.md` and the plugin version under semver. |
| N6 | Every write that `/speclane:next` makes to an item goes through a script, not the Write or Edit tools, so the default `workDir` under `.claude/` doesn't ask for approval or fail headless. init, finalize and decide keep their existing writes. |

## Success measures

All of these come from items and git history. Exit records are commits, so their dates give phase timings. No telemetry is needed.

- **Bug fixes are proven.** Every `bug` item has a SPEC-001 whose converge confirmed a failing test, and a SPEC-002 whose converge confirmed it passing, except items on the escape hatch. Escape-hatch items stay under a third.
- **Chores are cheap.** A `chore` item takes `/speclane:new`, two `/speclane:next` calls and one approval, with no grader-model call. The prototype measured this.
- **Bugs are short.** A `bug` item with deploy waived takes four `/speclane:next` calls and one approval. The prototype measured this, once `implement` and `converge` were merged into `execute`.
- **You aren't the hidden blocker.** Measure the time between the record before a human phase and the human phase's record.
- **Fix rounds per type.** If a type averages near the cap, its flow is missing a phase.
- **Follow-up fixes, between types only.** A later item that links the same issue as an earlier item counts against the earlier one. A comparison with ad-hoc work isn't planned: ad-hoc commits rarely carry `Refs:`, so the history gives no fair baseline (Q9).

## Open questions

The design spec tracks them in [§9](design.md#9-open-questions). In short:
- Q12 (will a worker commit a test that is meant to fail?) blocks the bug flow and needs a live run.
- Q4 (are a feature's delivery phases child items or folders?) blocks the feature doc set.
- Q10 (where do records go after the merge?) blocks the deploy phases.
