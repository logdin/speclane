# ADR-0004: A bug is done when a regression test fails before the fix and passes after it

- **Status:** Proposed
- **Date:** 2026-12-07
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [PRD R6](../work-item-flows/prd.md#functional), [Design §4.3](../work-item-flows/design.md#43-converge-modes)

## Context

Today the converge grader (`agents/converge.md`) reads each acceptance criterion and judges it pass, fail or untestable. That is a judgement call made by a model.

A bug offers something stronger. A regression test that reproduces it should fail on the code before the fix and pass on the code after. Running the test twice checks this mechanically.

The most common way an agent "fixes" a bug without fixing it is a test that passes in both states. A fix for a bug that was never reproduced is the second most common.

## Decision

1. **Every `bug` item's fix spec names a regression test** in its acceptance criteria, with the command to run it.
2. **Converge runs that test twice:** at the parent of the spec's first `Spec:` commit, where it must fail, and at HEAD, where it must pass. Either result being wrong is a converge `fail`, and the normal fix rounds apply.
3. **The grader still reads the other criteria** as it does today.
4. **Escape hatch:** when the bug can't be reproduced in a test (timing, infrastructure, an outside service), the spec marks the criterion `untestable` with the reason. The item goes to `waiting-on-human`, and you can set `converge: manual` as today.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Run the test before and after (chosen)** | Converge must run a test against an older commit safely (Q3) | Bug fixes always come with a reproducing test | Bugs that can't be tested become frequent, and the escape hatch becomes the norm |
| Require a test, but only check it passes at HEAD | Small | Nothing proves the test catches the bug | A test that passes both before and after looks the same as a real one |
| The grader reads the criteria only (today) | None | A model judges whether the bug is fixed | When the grader accepts a plausible fix that doesn't reproduce |

**The deciding reason:** it is the one place in speclane where a model's judgement can be replaced by a check that can't be talked around. Switch if Q3 shows that running at the parent commit is unsafe in the session's working tree.

## Consequences

- **Diagnose comes first.** The bug flow needs a reproduction before the spec, so `diagnose` is a required phase (Design §3.3).
- **Converge gets a mode.** The `bug` profile sets converge to `fail-before-pass-after`. Other types keep today's mode.
- **More converge time for bugs:** one extra test run on an older commit.

**Revisit when**
- more than about a third of bug items use the escape hatch;
- Q3 finds the before-run can't be isolated from the working tree.
