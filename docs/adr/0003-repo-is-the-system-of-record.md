# ADR-0003: The repo is the system of record; trackers are intake sources or one-way views

- **Status:** Accepted (2026-12-07)
- **Erratum (2026-12-07):** "The board" under Consequences, and in ADR-0001/0002, is the local **status view** (`/speclane:status`, design §6.2); "board" now means ADR-0005's agent board. The inbox and status view read other branches in worktrees, not with `git show`, and uncommitted work in a branch's own worktree counts (design §6.3, O7). The decision itself is unchanged.
- **Date:** 2026-12-07
- **Amended by:** [ADR-0005](0005-board-is-a-view-and-an-answer-source.md), decision 4
- **Amended by:** [ADR-0006](0006-lead-owns-delivery-after-doc-set-acceptance.md), decision 2: under a per-type opt-in, the lead approves specs too
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [PRD G3, N1](../work-item-flows/prd.md#goals), [Design §4.1, §6.3](../work-item-flows/design.md#41-reconcile-an-item)

## Context

speclane already treats git as the record. `Spec:` commit trailers say what landed. Spec frontmatter is a cache that only `/speclane:execute` writes (`docs/runbook.md:27`).

A work-item flow adds item-level state: type, current phase, and who the item is waiting on. Several places could hold that state:

- **GitHub Issues and Projects.** Work often starts as an issue.
- **Vercel Board**, a hosted store where agents claim tasks and post updates (Design §2.3). It has no phases, gates or approval step.
- **A Claude artifact with a database.**
- **A local SQLite file.**

A docs-first process used on another project keeps phase checkboxes on a GitHub issue that people tick by hand (Design §2.5). That works when people keep the issue honest. Agents mark work done generously, so a hand-ticked list would be the first thing to drift.

## Decision

1. **Item state lives in repo files and git.** That means each item's README frontmatter, its phase outputs, and the `Spec:` trailers.
2. **Item phase is computed from records that only move forward.**
   - **Recorded phases** (`intake`, `diagnose`, `decide`, `review`, `finalize`, `deploy`, …): the exit check runs once, when the phase ends. Its result is committed as a record in `phases/<phase>.md`, and is never re-checked. Re-running past checks moves items backwards: once a bug is fixed, "the reproduction fails" is no longer true.
   - **Derived phases** (`spec`, `approve`, `execute`): keep no record. They are worked out from the spec files, whose statuses are already reconciled from git and move forward only (design §3.2, §4.1).
   - You edit only two things by hand: spec approval, as today, and `state: dropped`.
3. **Trackers are intake sources.** `/speclane:new <issue>` reads a GitHub issue to fill the type, title and ask. The issue doesn't hold speclane state.
4. **A view outside the repo is a one-way copy, and opt-in.** If a project later wants phase shown on a Projects board or in Vercel Board, a skill writes it on each change and never reads it back.
   - *Amendment:* [ADR-0005 decision 5](0005-board-is-a-view-and-an-answer-source.md#decision) lets `/speclane:next` import answers to open questions from a board.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Repo files + git trailers (chosen)** | None new; speclane works this way | State is tied to a branch, and you can diff it | People who don't use git need to watch the board |
| GitHub Issues/Projects as the store | `gh` auth, `project` scope, API calls per change | An outside service holds state | It drifts from git, or the team changes trackers |
| Vercel Board as the store | Hosted, early access, tied to Vercel | Coordination without gates | Offline or headless runs, and phases still need building on top |
| A Claude artifact with its database | Low | A dependency on artifact tools, which a plugin can't count on | Headless or CI runs |
| A local SQLite file | Medium | A hidden store outside git | Moving between machines, and merging branches |

**The deciding reason:** an agent reads and writes files natively, and git already gives history, review and branching. Switch only if people outside engineering need the live board. Then publish a read-only copy rather than moving the state.

## Consequences

- **No new service or credential.** Speclane keeps working offline and in headless runs.
- **The board is generated.** It reads items and git, so it can't disagree with them (design §6.2).
- **A commit per recorded phase.** `/speclane:next` commits each exit record, as execute already commits its bookkeeping. Derived phases add no commits.
- **An item lives and dies with its branch.** If a branch is deleted without being merged, its items vanish from the inbox. That is intended: unmerged work that is thrown away is not pending work.
- **Branches hold different states.** Items live on the branch where their work happens, including other sessions' worktrees. The inbox and board read every local branch with `git show`, without checking anything out. Uncommitted work in other worktrees stays invisible (design §6.3).
- **Records made after a merge have no obvious branch.** `deploy` and `verify-deployed` happen after the merge, so where their records go is open (design Q10).

**Revisit when**
- a stakeholder who doesn't use git needs to watch progress;
- parallel sessions need to claim items (Design §9, Q8).
