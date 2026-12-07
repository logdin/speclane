# ADR-0004: A bug is done when a regression test fails before the fix and passes after it

- **Status:** Proposed (revision 2: fixes from the PR #1 review)
- **Date:** 2026-12-07
- **Related:** [ADR-0001](0001-types-are-profiles-over-one-phase-library.md), [PRD R6](../work-item-flows/prd.md#functional), [Design §4.3](../work-item-flows/design.md#43-converge-modes-and-where-commands-run), [Design Q3, Q11](../work-item-flows/design.md#9-open-questions)

## Context

Today the converge grader (`agents/converge.md`) reads each acceptance criterion and judges it pass, fail or untestable. That is a judgement call made by a model.

A bug offers something stronger: a regression test that reproduces the bug should fail on the code before the fix and pass on the code after.

The obvious way to check that is gameable, and the first draft of this ADR used it. "Run the test at the parent of the fix commit" passes for free:

- the test is usually added in the fix commit, so at the parent it doesn't exist and the command fails anyway;
- a fresh checkout at the parent lacks installed dependencies and generated code, so it fails for unrelated reasons;
- "the command exits non-zero" also accepts a typo.

The check also needs somewhere to run. Workflow scripts can't run commands, and the converge agent is read-only: it must never check out or reset (`agents/converge.md:17-21`).

## Decision

1. **Diagnose records the failure before any fix.** The `diagnose` phase writes `repro_cmd` and `expected_failure`. `expected_failure` is text copied from the real failing output, such as an assertion message. Its exit check runs `repro_cmd` once and requires a non-zero exit *and* `expected_failure` in the output. The result is recorded with the sha (design §3.2).
2. **The fix spec names the regression test** and its command in its acceptance criteria.
3. **A runner agent does the before/after check inside `execute-lanes`** (design §4.3):
   - **after:** the test passes at HEAD;
   - **before:** it puts the parent commit's versions of the spec's non-test `## Files` back in place, keeping HEAD's tests and the installed dependencies. It runs the test and requires `expected_failure` in the output. Then it restores HEAD's versions with `git checkout HEAD -- <files>`.
   - Either result being wrong is a converge `fail`, and the normal fix rounds apply.
4. **The grader still reads the other criteria,** as it does today.
5. **Escape hatch:** when the bug can't be reproduced in a test (timing, infrastructure, an outside service), the spec marks the criterion `untestable` with the reason. The item waits on you, and you can set `converge: manual` as today.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **HEAD's test against the parent's source, with the failure text matched (chosen)** | A runner agent. A short window when the session's tree holds old source (Q3). | Bug fixes come with a test that fails for the recorded reason | When the swap is interrupted. HEAD is committed, so `git checkout HEAD -- <files>` recovers. |
| Run the test at the parent commit as-is | Small | Nothing: it passes for free (see Context) | Immediately |
| Run it in a temporary worktree at the parent | Worktree setup | Isolation from the session's tree | When dependencies and generated files are missing there, which is most projects |
| Require a test, check only that it passes at HEAD | Small | Nothing proves the test catches the bug | When a test that passes before and after looks the same as a real one |
| Grader reads criteria only (today) | None | A model judges whether the bug is fixed | When the grader accepts a plausible fix that doesn't reproduce |

**The deciding reason:** matching the recorded failure text is the smallest check that can't be passed by a missing file, a broken environment or a typo. Switch to a temporary worktree if Q3 finds the swap unsafe, and accept that the project must say how to install dependencies there.

## Consequences

- **Diagnose comes first.** The bug flow needs a recorded reproduction before the spec (design §3.3).
- **A new agent role.** The Sonnet runner adds one call per converge round (design §7).
- **The runner writes, briefly.** It is the one agent in converge that changes files, and only the spec's own non-test files. Execute's clean-tree guard must hold before it runs.
- **Matching text depends on the test runner's output.** Q11 tracks whether that is stable enough.

**Revisit when**
- more than about a third of bug items use the escape hatch;
- Q3 or Q11 comes back negative;
- a swap is ever left unrestored.
