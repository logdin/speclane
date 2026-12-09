# Work-item flows: design docs

- **Status:** Draft for review (revision 4: rules settled by the prototype)
- **Date:** 2026-12-07

speclane today has one path, built for features that need several specs. This proposal gives each kind of work (feature, bug, refactor, chore, spike) a flow of phases sized to it. Each phase is checked by something other than the agent that did it. `/speclane:next` runs the next phase, and an inbox lists what is waiting on you. The idea came from whiteboarding "a Jira workflow for agents" that a small team, or one person, can run without anyone to manage it.

| Document | Question it answers |
|---|---|
| [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) | Are types profiles over one set of phases, or separate pipelines? |
| [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) | How much of a flow can a project configure? |
| [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) | Where does work-item state live: the repo, GitHub, or a hosted board? |
| [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md) | What proves a bug is fixed? |
| [ADR-0005](../adr/0005-board-is-a-view-and-an-answer-source.md) | Can an outside board see item events, and can answers to questions come back from it? |
| [ADR-0006](../adr/0006-lead-owns-delivery-after-doc-set-acceptance.md) | After you accept a doc set (recorded, opt-in), can a lead session run spec and approve? |
| [ADR-0007](../adr/0007-flows-file.md) | Where are the phase library and the flows written down? |
| [PRD](prd.md) | What problem, for whom, and what counts as done? |
| [Design spec](design.md) | Phase library, flows, reconcile, `/speclane:next`, status view, config, open questions |
| [Plan](plan.md) | In what order it ships, what blocks each phase, how to roll it back |

These docs follow a docs-first format used on another project (design §2.5), as a first test of it. One deliberate difference: the feature-level document is `design.md`, not `spec.md`, because "spec" already means a one-commit task in speclane (design O1).

## Relationship to other work

- Builds on the v5 state model: spec statuses, `Spec:` trailers, and reconcile in `skills/execute/SKILL.md`. None of these change.
- Plan phase 1 (grouping the run display by lane) and phase 5 (the status view, first called the board) come from an earlier plan in the same session. Phase 1 doesn't depend on any ADR here.
- The docs are on branch `claude/workflows-speclane-research-7f05b3`, based on `main` at `8ccbf40`. No code has changed.

## Key findings so far

- **speclane has no notion of type.** Every change takes the feature path, or skips speclane. Verified by searching `skills/`, `docs/` and `schema/` (design §2.1).
- **The `/workflows` display can't show the work-item lifecycle.** It only has phase groups, labels and log lines, and it lasts for one session. It can show lanes within one run, which is plan phase 1 (design §2.2).
- **Agent-to-human communication is speclane's weak spot.** Approvals, blocked specs and untestable criteria exist, but nothing gathers them across items. The LangChain essay on ticketing for agents names this "blockers and approvals" channel (design §2.4). The inbox and `questions.md` fill it.
- **Vercel Board provides coordination, not process.** It has claims, leases, dependencies and schemas with versions. It has no phases, gates or approvals. Schemas for phase outputs are worth borrowing. A hosted store is not (design §2.3, ADR-0003).
- **Stable IDs make readiness checkable by a script.** Q and ADR IDs in a plan's "Blocked on" table let `/speclane:next` decide whether a phase can start without reading prose (design §3.6).
- **A bug fix is proven by ordering, not machinery.** Checking "fails before" after the fix lands needed ever more machinery, and kept failing review. Writing the test first makes "before" simply HEAD at an earlier point (ADR-0004).
- **Phases must only move forward.** Spec statuses work because they are recorded and never recomputed. Item phases need the same rule (design §4.1).

## What revision 4 changed

A [prototype](https://github.com/logdin/speclane/tree/claude/prototype-item-flows/prototype/item-flows) ran the state rules instead of reasoning about them on paper. It has 12 scenarios in scratch git repos, plus 4 harness scenarios against today's `execute-lanes`. Its `FINDINGS.md` has the details.

- **`spec`, `approve` and `execute` keep no record.** They are worked out from the spec files, which already move forward only. That alone fixed the "human phases never recorded" blocker and the stuck legacy items.
- **`implement` and `converge` are one `execute` phase.** A bug now takes four `next` calls; a chore takes two.
- **Each gap in design §10 is settled** by a rule a scenario confirmed: retry and redo (redo also unblocks), `next` refusing items whose furthest copy is on another branch, and finalize writing a record through a script.
- **Found:** chores need a per-lane grader setting in `execute-lanes` (plan phase 4).
- **Verified:** test-first bugs run on today's `execute-lanes` unchanged.
- **Plan phase 1 shipped for review as PR #2.** Its live run closed Q1.

**Q12 closed by a live run:** a lane A worker committed a regression test that was meant to fail. The grader passed it at that commit, and lane B fixed the code without touching the test (design §9).

## What revision 3 changed

A second independent review found two more blockers and several major gaps.

- **The bug check is now test-first** (ADR-0004). SPEC-001 commits a failing test, and SPEC-002 makes it pass. The existing grader checks each one at HEAD. This removed revision 2's runner agent, file swap and failure-text matching, along with five findings that came with them.
- **Chores converge on Sonnet** with the existing grader agent. There is no new agent.
- **The other state-logic gaps are listed in [design §10](design.md#10-gaps-from-the-second-review-settled-by-the-prototype),** each with a candidate rule. A prototype will settle them before the next revision: recording human phases, legacy items, redo and unblock, finalize as a recorded phase, and the inbox's handling of other worktrees.

## What revision 2 changed

An independent review of revision 1 against the code found four blockers. All four are fixed here.

- **Reconcile could move items backwards.** It re-ran exit checks that stop holding once later phases succeed; for example, "the bug reproduces" turns false after the fix. Now each exit result is a committed record, written once (design §4.1, ADR-0003).
- **`/speclane:next` couldn't start `/speclane:init`,** which only you can start. The `feature` spec phase is now your step. Bugs and chores get their own one-spec drafter (design §4.5).
- **"Fails before the fix" passed for free,** because the test didn't exist at the parent commit. Now HEAD's test runs against the old source and must fail with the failure text diagnose recorded (ADR-0004).
- **Reconcile broke on items without specs.** It now runs the state script only once `specs/` exists.

Other fixes:

- **The command-based checks had nowhere to run.** Revision 2 added a Sonnet runner agent. Revision 3 removed it again.
- **v5 items got stuck at intake.** They now use a `legacy` profile that starts at `spec`.
- **The inbox missed work on other branches.** It now reads every local branch with `git show`.
- **The chore claims contradicted each other.** Chores now have no hand-off check and run until they wait on you.
- **Writes under `.claude/` ask for approval.** Every write now goes through a script.
- **Budgets and success measures were wrong or unmeasurable.** Both are corrected.
- **Two states didn't exist.** `dropped` and `untestable` are now defined.
- **Two claims were oversold.** The phase-output "schemas" are now described as required frontmatter keys. Checking the public API in refactors is labelled a model's judgement.

## How to review

The four ADRs were decided on 2026-12-07:
- ADR-0001, ADR-0002 and ADR-0003 are Accepted;
- ADR-0004 is Accepted (provisional).

Plan phase 1 shipped in speclane 0.1.4. What is left to review is a leaning on Q4, Q7 and Q10 in the [design spec](design.md#9-open-questions). Comment on the pull request, or edit the docs directly. The [plan](plan.md) lists what blocks each later phase.
