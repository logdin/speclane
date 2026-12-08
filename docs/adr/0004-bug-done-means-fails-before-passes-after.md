# ADR-0004: A bug is fixed test-first: one spec commits a failing test, the next makes it pass

- **Status:** Accepted, provisional (2026-12-07). Revisit after the first five real bug items (see "Revisit when").
- **Erratum (2026-12-07):** "`--no-ff` or squash" under Consequences is wrong: squash would erase the `Spec:` trailers, which are the record (runbook, "Merging spec branches"). Bug items merge with `--no-ff` only, like every item. The decision itself is unchanged.
- **Date:** 2026-12-07
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [PRD R6](../work-item-flows/prd.md#functional), [Design §3.3, §4.3](../work-item-flows/design.md#43-converge-modes-and-where-commands-run)

## Context

Today the converge grader (`agents/converge.md`) reads each acceptance criterion and judges it pass, fail or untestable. For a bug, the stronger evidence is a regression test that fails before the fix and passes after it.

Two earlier drafts of this ADR tried to check "fails before" *after* the fix had landed, by running the test against older code. Both reviews of PR #1 broke them:

- **Revision 1** ran the test at the parent commit. The test usually doesn't exist there, so "fails" came for free.
- **Revision 2** put the parent's source back in the working tree and matched a failure text recorded by diagnose. That needed a runner agent and a file swap, and the review still found holes:
  - the restore step fails on deleted files;
  - after fix rounds, the parent commit already contains the fix;
  - the agent that chose the failure text could game it;
  - diagnose needed a test that didn't exist yet.

Each fix added machinery, and the machinery brought new ways to fail.

The underlying problem is the order of events. "Fails before" is easy to check while "before" is still HEAD.

## Decision

1. **A bug item has two specs in two lanes.**
   - **Lane A, SPEC-001: the regression test only.** Its acceptance criteria say the test command exits non-zero, with the assertion that shows the bug. Another criterion says the test exercises the root cause that diagnose recorded.
   - **Lane B, SPEC-002: the fix,** depending on lane A. Its acceptance criteria say the same test command exits 0, plus whatever else the fix needs.
2. **The existing grader checks both, at HEAD, with no new machinery.** Lanes run serially (`workflows/execute.js`). Lane A converges while HEAD holds the test without the fix, so "fails" is checked while it is true. Lane B converges after the fix lands.
3. **The grader is on a different model from the worker** (today's pin, or `graderModel`). It judges whether the test asserts the bug's behaviour. So the agent that wrote the test doesn't grade it (G5).
4. **Diagnose records the root cause only:** observed and expected behaviour, root cause, and confidence. It writes no test, and its record feeds SPEC-001's criteria.
5. **Escape hatch:** when the bug can't be reproduced in a test (timing, infrastructure, an outside service), SPEC-001 is waived with a reason. SPEC-002's test criterion is `untestable`, the item waits on you, and you can set `converge: manual` as today.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Test-first in two lanes, checked by the existing grader (chosen)** | Two specs per bug, and a commit with a failing test on the item branch until lane B lands | "Fails before" is checked at HEAD, when it is true. No new agent or swap. | If the lane A worker treats the failing test as its own failure and won't commit (the prototype's harness can't show this; it needs a live run) |
| Put the parent's source back and match the failure text (revision 2) | Runner agent, file swap, failure-text plumbing | A step that briefly rewrites the session's tree | Second review: wrong baseline after fix rounds, restore fails on deletes, gameable text |
| Run the test at the parent commit (revision 1) | Small | Nothing: it passes for free | Immediately |
| Grader reads criteria only (today) | None | A model judges whether the bug is fixed | When the grader accepts a plausible fix that doesn't reproduce |

**The deciding reason:** ordering the work makes the check trivial, and it reuses converge as it is. Switch only if live runs show workers won't commit a failing test, even when its acceptance requires it.

## Consequences

- **A failing test sits on the item branch** between lane A and lane B. A run that stops after lane A leaves the branch red, and the item shows as blocked or waiting.
- **Bug items merge with `--no-ff` or squash, never rebase.** SPEC-001's commit fails on purpose. The runbook's `--no-ff` merge keeps `main`'s first-parent history green, so CI and `git bisect --first-parent` are unaffected. A squash merge removes the commit. A rebase merge would put the failing commit directly on `main`'s history.
- **No runner agent and no new converge mode for bugs.** Plan phase 4 shrinks.
- **The bug flow drafts two specs, not one.** The spec drafter writes a two-lane table: `A | SPEC-001`, `B | SPEC-002 | depends on A`.

**Revisit when**
- the first five real bug items are done: check fix rounds, escape-hatch use, grader calls and whether any worker hesitated over the failing test. Then drop "provisional" or amend;
- workers refuse or "fix" the failing test in lane A. A live run on 2026-12-07 (design Q12) saw the worker commit it as asked, but that was a single run;
- more than about a third of bug items use the escape hatch.
