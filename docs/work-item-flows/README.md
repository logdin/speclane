# Work-item flows: design docs

- **Status:** Draft for review
- **Date:** 2026-12-07

speclane today has one path, built for features that need several specs. This proposal gives each kind of work (feature, bug, refactor, chore, spike) a flow of phases sized to it. Each phase is checked by something other than the agent that did it. `/speclane:next` runs the next phase, and an inbox lists what is waiting on you. The idea came from whiteboarding "a Jira workflow for agents" that a small team, or one person, can run without anyone to manage it.

| Document | Question it answers |
|---|---|
| [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) | Are types profiles over one set of phases, or separate pipelines? |
| [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) | How much of a flow can a project configure? |
| [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) | Where does work-item state live: the repo, GitHub, or a hosted board? |
| [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md) | What proves a bug is fixed? |
| [PRD](prd.md) | What problem, for whom, and what counts as done? |
| [Design spec](design.md) | Phase library, flows, reconcile, `/speclane:next`, board, config, open questions |
| [Plan](plan.md) | In what order it ships, what blocks each phase, how to roll it back |

These docs follow a docs-first format used on another project (design §2.5), as a first test of it. One deliberate difference: the feature-level document is `design.md`, not `spec.md`, because "spec" already means a one-commit task in speclane (design O1).

## Relationship to other work

- Builds on the v5 state model: spec statuses, `Spec:` trailers, and reconcile in `skills/execute/SKILL.md`. None of these change.
- Plan phase 1 (grouping the run display by lane) and phase 5 (board) come from an earlier plan in the same session. Phase 1 doesn't depend on any ADR here.
- The docs are on branch `claude/workflows-speclane-research-7f05b3`, based on `main` at `8ccbf40`. No code has changed.

## Key findings so far

- **speclane has no notion of type.** Every change takes the feature path, or skips speclane. Verified by searching `skills/`, `docs/` and `schema/` (design §2.1).
- **The `/workflows` display can't show the work-item lifecycle.** It only has phase groups, labels and log lines, and it lasts for one session. It can show lanes within one run, which is plan phase 1 (design §2.2).
- **Agent-to-human communication is speclane's weak spot.** Approvals, blocked specs and untestable criteria exist, but nothing gathers them across items. The LangChain essay on ticketing for agents names this "blockers and approvals" channel (design §2.4). The inbox and `questions.md` fill it.
- **Vercel Board provides coordination, not process.** It has claims, leases, dependencies and schemas with versions. It has no phases, gates or approvals. Schemas for phase outputs are worth borrowing. A hosted store is not (design §2.3, ADR-0003).
- **Stable IDs make readiness checkable by a script.** Q and ADR IDs in a plan's "Blocked on" table let `/speclane:next` decide whether a phase can start without reading prose (design §3.6).
- **A bug fix can be proven mechanically.** A regression test that fails before the fix and passes after replaces a model's judgement (ADR-0004).

## How to review

Comment on the pull request, or edit the docs directly. Decide ADR-0001 first: the other three ADRs assume it. Then give a leaning on Q4, Q6 and Q7 in the [design spec](design.md#9-open-questions). The [plan](plan.md) lists what blocks each later phase.
