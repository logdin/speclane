# PRD: Work-item flows in speclane

- **Status:** Draft for review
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

1. Issue #42 says search results ignore the date filter. You run `/speclane:new #42`. Intake reads the `bug` label and asks you to confirm the type. `/speclane:next 42-search-date-filter` runs diagnose, which writes a reproduction command that fails. The next call drafts one spec with a regression test. You approve it. Execute commits the fix, and converge shows the test failing before the fix and passing after.
2. You need to bump a lint dependency. `/speclane:new "bump eslint to 9.x" --type chore` creates an item. One `/speclane:next` drafts a single spec. With `approve: auto` set for chores, the same call runs a Sonnet worker and the gate commands. No Opus call is made.
3. You come back after a week and run `/speclane:next`. It lists two items waiting on you: a spec to approve, and a question from diagnose about which time zone the filter should use. You answer the question in the item's `questions.md`. The next call resumes from your answer.
4. A new data source needs a design. The `feature` flow's decide phase writes the doc set: README, ADR, PRD, design spec and plan. `/speclane:next` refuses to start delivery phase 2 while Q3, which it is blocked on, is still open.
5. During `/speclane:execute`, `/workflows` shows Lane A and Lane B as separate groups, with lines such as `SPEC-002 converge pass → done`.

## Requirements

### Functional

| ID | Requirement | Goal |
|---|---|---|
| R1 | Every item has one of five types: `feature`, `bug`, `refactor`, `chore`, `spike`. Intake proposes it, and you confirm. | G1 |
| R2 | Each type follows its flow from [Design §3.3](design.md#33-flows). | G1 |
| R3 | A project can waive a phase with a reason, set phase parameters, and set a phase's actor where the library allows it. | G4 |
| R4 | `/speclane:next <item>` runs the item's current phase, then its exit check. If the phase's actor is you, it says what it is waiting on. It runs one phase per call. | G3 |
| R5 | `/speclane:next` without an item lists the inbox: items waiting on you, then items ready to run. | G3 |
| R6 | A `bug` item's converge runs its regression test before and after the fix (ADR-0004). | G5 |
| R7 | Each phase's output is checked against its schema before its exit check runs. | G5 |
| R8 | An agent can ask a question in the item's `questions.md`. The item then waits on you, and your answer resumes it. | G3 |
| R9 | A board shows every item, with one column per phase. It highlights items waiting on you and shows waived phases with their reasons. | G3 |
| R10 | The `execute-lanes` run display groups agents by lane, with a log line for each spec status change. | G3 |
| R11 | The `chore` flow makes no Opus call. Its acceptance is the project's gate commands. | G2 |
| R12 | `/speclane:new` takes a GitHub issue number or a plain request. A label map in config sets the type for issues. | G1 |
| R13 | The `feature` decide phase writes the design-doc set with stable IDs. A delivery phase is ready only when everything it is blocked on is closed. | G5 |
| R14 | The `deploy` and `verify-deployed` phases record evidence: what was deployed, where, and what was checked. | G5 |

### Non-functional

| ID | Requirement |
|---|---|
| N1 | No new service, credential or store. State lives in repo files and git (ADR-0003). |
| N2 | Existing v5 work items run unchanged. An item with no type is a `feature`. |
| N3 | Existing tests pass unchanged, apart from tests that assert display phase names (plan phase 1). |
| N4 | A script computes an item's phase. No skill works it out from memory. |
| N5 | Each release updates `CHANGELOG.md` and the plugin version under semver. |

## Success measures

All of these come from items and git history. No telemetry is needed.

- **Bug fixes are proven.** Every `bug` item shows a test failing before and passing after, except items on the escape hatch. Escape-hatch items stay under a third.
- **Fewer follow-up fixes.** Count commits that reference the same issue within 14 days of the item closing. Compare flow items with ad-hoc fixes from the prior history (Q9).
- **Chores are cheap.** A `chore` item finishes in one or two `/speclane:next` calls, with no Opus call.
- **You aren't the hidden blocker.** Measure how long items wait on you, from the inbox history.
- **Fix rounds per type.** If a type averages near the cap, its flow is missing a phase.

## Open questions

The design spec tracks them in [§9](design.md#9-open-questions). In short:
- Q3 (can converge run a test at an older commit safely?) blocks the bug flow.
- Q4 (are a feature's delivery phases child items or folders?) blocks the feature doc set.
- Q6 (do existing v5 items need any migration?) blocks the item model.
