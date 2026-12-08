# ADR-0006: After a work item's doc set is accepted, the lead owns spec, approve and finalize

- **Status:** Proposed (2026-12-07)
- **Date:** 2026-12-07
- **Amends:** [Design §3.2](../work-item-flows/design.md#32-phase-library), the actors of phases 5, 6, 7 and 9
- **Related:** [ADR-0002](0002-built-in-phases-configurable-flows.md), [ADR-0004](0004-bug-done-means-fails-before-passes-after.md), [Design §3.6 Feature doc set](../work-item-flows/design.md#36-feature-doc-set-and-ids), [§4.2 `/speclane:next`](../work-item-flows/design.md#42-speclanenext), [§4.5 Spec phase for bug and chore](../work-item-flows/design.md#45-the-spec-phase-for-bug-and-chore); PR logdin/speclane#5 (`/speclane:next`), PR logdin/speclane#7 (finalize record, init on an existing item)

## Context

In design §3.2, you act at several points between accepting a feature's doc set and merging it:

- **5 `review`:** you dismiss or resolve each reviewer blocker.
- **6 `spec`:** you run `/speclane:init`. Both `/speclane:init` and `/speclane:plan` set `disable-model-invocation: true` (`skills/init/SKILL.md:5`, `skills/plan/SKILL.md:5`), so an agent can't start them.
- **7 `approve`:** you set each draft spec to `approved`.
- **9 `finalize`:** you start `/speclane:finalize`. It is pinned to Sonnet with `model: sonnet` in its frontmatter. PR #5's live run showed that the pin applies only when you start the skill: invoked from `/speclane:next` through the Skill tool, finalize ran on the session model. So `/speclane:next` hands finalize back to you.

In practice, these steps add waiting, not control:

- The judgement that matters goes in at two points: the doc set (PRD, design spec, ADRs, plan) and the merge.
- Typing `/speclane:init` or `/speclane:finalize` changes nothing about what gets built.
- Approving specs that trace one-to-one to an approved plan phase repeats a review you already did on the plan.
- A lead session already runs worker sessions end to end to pull requests with green CI. The user merges them in batches.

What must not change:

- **Specs still land as drafts and are graded by an agent that didn't write them.** `speclane:handoff-check` and the converge grader stay.
- **Nothing destructive or outward-facing happens without you.** Merge, deploy, delete and publish stay yours.

## Decision

1. **Once you accept a work item's doc set, a lead session and its workers run the phases between acceptance and merge.** For a feature, the doc set is the PRD, design spec, ADRs and plan (design §3.6). Your remaining step is the merge.

2. **Phase-library changes (design §3.2):**

   | # | Phase | Actor today | Actor under this ADR |
   |---|---|---|---|
   | 5 | `review` | you resolve each blocker | the lead resolves blockers; only a blocker that touches an ADR goes to you |
   | 6 | `spec` | you run `/speclane:init` (`feature`, `refactor`) | the lead or a worker; `/speclane:init` becomes model-invocable |
   | 7 | `approve` | you (or `auto` where allowed) | the lead, plus `speclane:handoff-check`, for specs that trace to an approved plan phase; you only for specs under an ask-tier ADR (Q15) |
   | 9 | `finalize` | you start `/speclane:finalize` | the lead or a worker, once finalize gets its model some other way than the frontmatter pin |

   - Bugs and chores already have agent-written specs (design §4.5). Their approval follows the same rule as phase 7.
   - `/speclane:plan` stays user-only. The plan is part of the doc set you accept.

3. **The lead decides by tier:**

   | Change | Who decides | What happens |
   |---|---|---|
   | Fits an accepted ADR and the approved plan | the lead | It decides and records the decision |
   | Extends behaviour in the spirit of an ADR | the lead | It decides, records the decision, and flags it for review |
   | Changes an accepted ADR, or adds a public interface, data model, security, auth or deploy change | you | The lead writes a new Proposed ADR. Only that phase waits |
   | Destructive or outward-facing: merge, deploy, delete, publish | you | Unchanged |

4. **Every lead decision is visible.** The lead keeps a decisions log. Every PR body has a "Decisions made" list, and each entry cites the ADR it rests on.

5. **Proposed: `/speclane:next --until pr`.** It loops `/speclane:next` on one item until a gate that is yours, or until a pull request exists with green CI.

6. **Finalize needs a model-selection change first.** Until finalize can run on its pinned model when an agent starts it, phase 9 stays yours, as today.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| Keep the user-only gates (design §3.2 today) | None | You type `/speclane:init`, approve specs and start finalize on every item | When items wait hours on steps that add no judgement |
| **The lead owns spec, approve and finalize after acceptance (chosen)** | `/speclane:init` model-invocable, a finalize model change, a decisions log, a PR body section | Your control sits at the doc set and the merge | When small lead decisions drift from what you meant, and the log isn't read |
| Fully autonomous, including merge | Branch protection or an auto-merge policy | No human step after the doc set | The first bad merge on a continuously deployed service |

**The deciding reason:** your judgement goes in at the doc set and at the merge. The steps between them only add waiting. The grader and the hand-off check, not your typing, are what keep specs honest.

## Consequences

- **`/speclane:init` drops `disable-model-invocation: true`.** It was user-only on purpose: init forms lanes from a plan. Under this ADR, the plan it reads is one you already accepted.
- **Small lead decisions can drift.** The decisions log and each PR's "Decisions made" list are the control. A PR whose list cites no ADR is a review flag.
- **Finalize needs a model-selection change.** The frontmatter `model:` pin is ignored for nested Skill calls. Finalize must select its model another way, for example by dispatching its work to agents that pin a model. Until then, decision 6 keeps phase 9 with you.
- **Design §3.2 changes once this ADR is accepted.** The actors of phases 5, 6, 7 and 9 change, along with the `/speclane:next` rows that hand those steps to you.
- **Ask-tier ADRs need a marker.** Phase 7 reaches you only for specs under them, so `/speclane:next` must be able to tell which ADRs they are (Q15).

## Open questions

- **Q15:** Which ADRs are ask-tier, so that specs under them still need your approval? How does an ADR say so?
- **Q16:** Can a doc set be accepted partially, for example the PRD and ADRs but not the plan? If so, which phases may the lead run?

**Revisit when**

- a lead decision recorded under decision 3's first two tiers turns out to need you;
- finalize can run on its pinned model when an agent starts it (decision 6 lapses);
- merges become frequent enough that the third option, a fully autonomous merge, is worth its cost.
