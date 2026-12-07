# ADR-0001: Work-item types are profiles over one phase library, and the spec lifecycle stays shared

- **Status:** Accepted (2026-12-07)
- **Date:** 2026-12-07
- **Related:** [ADR-0002](0002-built-in-phases-configurable-flows.md), [PRD G1, G2](../work-item-flows/prd.md#goals), [Design §3](../work-item-flows/design.md#3-domain-model)

## Context

speclane has one path today: plan → review-plan → init → approve → execute → finalize (`docs/runbook.md:7-20`). It is tuned for a feature that needs several specs. Nothing in the plugin has a notion of type (checked 2026-12-07 with a search of `skills/`, `docs/runbook.md` and `schema/`).

Most day-to-day work is smaller: a bug, a dependency bump, a refactor, a question to answer. Through the full path, that work costs an Opus plan, an Opus hand-off check and a finalize pass. People route around a process that costs that much, and the record in git stops matching what happened (PRD G2).

Two lifecycles already exist. The **spec lifecycle** (`draft → approved → committed → done`, plus `blocked` and `skipped`) is enforced by the reconcile script in `skills/execute/SKILL.md:130-163` and is the most tested part of speclane. The **work-item lifecycle** is implicit: it is whichever commands you have run.

## Decision

1. **A type is a profile.** It picks an ordered subset of phases from one shared library, the parameters of their exit checks, and the templates they use. A type adds no new state machine.
2. **The spec lifecycle stays the same for every type that produces commits.** Reconcile, `Spec:` trailers, the 3-round fix cap and `execute-lanes` do not change per type.
3. **Five built-in types:** `feature`, `bug`, `refactor`, `chore`, `spike`. A hotfix is a `bug` with a flag, not a type. `refactor` and `spike` are **provisional** until they are built and run. Neither has been exercised, and `refactor`'s `behaviour-unchanged` check partly rests on a model's judgement. `feature`, `bug` and `chore` were run in the prototype; a v5 item with no type uses an internal `legacy` profile.
4. **A type exists only if it changes the phases or the acceptance check.** "Enhancement" runs the same as `feature`, so it is not a type.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Profiles over one phase library (chosen)** | One library of phases; each type is a short list | Every type shares one item model and one reconcile | If a type needs a phase no other type has, the library grows |
| A separate pipeline per type | Each type gets its own skills and state rules | Nothing shared between types | Reconcile and state logic get copied per type and drift apart |
| No types; one flow with optional steps | Least code | The person or agent decides at each step what to skip | The choice moves back into the prompt, which is the ad-hoc behaviour this replaces |

**The deciding reason:** the reconcile and spec state machine are speclane's most valuable and most tested parts. Profiles reuse them unchanged. Switch to separate pipelines only if two types turn out to need different spec lifecycles.

## Consequences

- **Small work gets a fast path.** A `chore` skips plan, review and the hand-off check (see [Design §3.3](../work-item-flows/design.md#33-flows)).
- **Each new type is cheap. Each new phase is expensive.** A phase needs a prompt contract, an output schema, an exit check and tests.
- **Every type multiplies the test matrix** for reconcile and the board. Five is about the limit.

**Revisit when**
- a sixth type is proposed: check that it changes phases or acceptance;
- a type needs its own spec statuses;
- `refactor` or `spike` is built: confirm it still fits the library without new phases.
