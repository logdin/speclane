# Hand-off check: item-pipeline-view

**Date**: 2026-12-09 · **Agent**: speclane:handoff-check (its frontmatter pins claude-opus-4-6; no `graderModel` override)
**Summary**: There are seven draft specs and no blockers. Every spec stands alone, and its interface references match the repo. The one exception is SPEC-005, which targets code from logdin/speclane#23; that PR was unmerged when the check read the repo, and the spec and README flag this. Sizes are within limits, the acceptance criteria are concrete and checkable, and the lane rules hold. The three notes below don't affect approval.

## Notes
| Spec | Check | Detail | Ref |
|------|-------|--------|-----|
| SPEC-005 | interfaces-match-code | When this check ran, `convergePhase()` and the `suite:` labels weren't in the repo; they arrive with #23, which the spec and README flag. **Resolved since**: #23 merged (main 0528590) and was merged into this branch. `convergePhase` is now at `workflows/execute.js:323`, used at :486, :541 and :617. | workflows/execute.js |
| SPEC-005 | standalone | The harness row says "if #23 didn't already". #23 didn't add it: the harness passes only `(args, agent, log, parallel)`. The spec doesn't give the shape of the `phase` mock or how its calls are recorded. The existing `calls` recording pattern lets a worker infer it. | tests/workflow/harness.mjs:14 |
| SPEC-004 | standalone | The plan (Decision 3) defines "in progress" as the first approved spec with `dirty` files, else the first approved spec. The spec simplifies this to "the first spec without a trailer commit". The spec's rule is the authoritative one, and its acceptance tests it, but a worker reading `context/PLAN.md` may wonder which rule applies. | specs/SPEC-004-live-lane-progress.md:51 |

**Clean**: SPEC-001, SPEC-002, SPEC-003, SPEC-006, SPEC-007
