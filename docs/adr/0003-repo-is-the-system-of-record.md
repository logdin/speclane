# ADR-0003: The repo is the system of record; trackers are intake sources or one-way views

- **Status:** Proposed
- **Date:** 2026-12-07
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [PRD G3, N1](../work-item-flows/prd.md#goals), [Design §2, §6](../work-item-flows/design.md#2-verified-source-facts)

## Context

speclane already treats git as the record. `Spec:` commit trailers say what landed. Spec frontmatter is a cache that only `/speclane:execute` writes (`docs/runbook.md:27`).

A work-item flow adds item-level state: type, current phase, and who the item is waiting on. Several places could hold that state:

- **GitHub Issues and Projects.** Work often starts as an issue.
- **Vercel Board**, a hosted store where agents claim tasks and post updates (Design §2.3). It has no phases, gates or approval step.
- **A Claude artifact with a database.**
- **A local SQLite file.**

A docs-first process used on another project keeps phase checkboxes on a GitHub issue that people tick by hand (Design §2.4). That works when people keep the issue honest. Agents mark work done generously, so a hand-ticked list would be the first thing to drift.

## Decision

1. **Item state lives in repo files and git.** That means each item's README frontmatter, its phase outputs, and the `Spec:` trailers.
2. **Item phase is computed, not edited.** A reconcile step works it out from outputs present, exit checks, spec statuses and merged commits. Frontmatter only caches the result, as spec frontmatter does today.
3. **Trackers are intake sources.** `/speclane:new <issue>` reads a GitHub issue to fill the type, title and ask. The issue doesn't hold speclane state.
4. **A view outside the repo is a one-way copy, and opt-in.** If a project later wants phase shown on a Projects board or in Vercel Board, a skill writes it on each change and never reads it back.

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
- **The board is generated.** It reads items and git, so it can't disagree with them (Design §6.2).
- **Branches hold different states.** An item on a feature branch shows that branch's phase. The board reads the current checkout only.

**Revisit when**
- a stakeholder who doesn't use git needs to watch progress;
- parallel sessions need to claim items (Design §9, Q8).
