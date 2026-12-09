
## 2026-12-08 · lane A

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-001 | Moved the module-level example validation in tests/check_examples.py into main() guarded by __name__ == '__main__'. | This makes check() importable, so tests/scripts/test_scripts.py can call it as the acceptance criterion requires. `python3 tests/check_examples.py` behaves the same. | tests/check_examples.py |
| SPEC-002 | The lane helper has a few behaviours and output keys the interface does not list. It refuses to run when the main tree is on a speclane/ branch (plan Decision 14). It records a per-lane base in the state file so that a fresh lane branch with no commits is reported as reused rather than merged. It records target again on a create when no lane branches exist. Without --force, remove also refuses a worktree with uncommitted tracked changes. prune adds `refused: [{lane, error}]`, status adds `target`, and failures carry `error`. baseline's `entries` is the sorted list of snapshot paths. compare gives `lane: null` when several lanes list a path as well as when none does. | The interface leaves these cases open. The choices keep `merged` meaningful, avoid losing uncommitted worktree edits, and make ambiguous attribution block merges as plan Decision 8 intends. | skills/execute/SKILL.md |
| SPEC-003 | When --write clears unreachable shas, it moves the spec back to approved only if the spec is not draft or blocked; those two keep their status and only lose the shas. The in-progress refusal also covers a revert in progress (REVERT_HEAD), as well as merge, rebase and cherry-pick. | Moving a blocked spec to approved would unblock it silently, skipping the documented unblock procedure (approved, rounds 0, cleared blocked_reason). A revert in progress leaves the main tree in the same unsafe state as a cherry-pick. | skills/execute/SKILL.md |
| SPEC-004 | Rule 6 compares the `## Files` paths of only the specs each lane sends to the workflow (input.lanes[].specs), not every spec in the lane. | Specs that are done or held are not sent and are not edited in that wave, so their files cannot collide. | skills/execute/SKILL.md |

## 2026-12-08 · lane B

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-006 | When settings.maxParallelLanes is unset or invalid in wave mode, the whole wave runs at once (no cap). A lane whose runLane comes back null from parallel() gets a synthesized unfinished result (failedAt = first spec, its pre-existing commits kept) so results still list every lane in input order. The harness takes delays as a 4th options argument: run(body, args, replies, { delays }). | The spec does not define the unset-cap default, the behaviour of a lane that throws inside parallel(), or where delays are passed. The skill already plans each wave to at most maxParallelLanes lanes. | workflows/execute.js, tests/workflow/harness.mjs |

## 2026-12-08 · lane C

| Spec | What | Why | Paths |
|------|------|-----|-------|
| SPEC-007 | The wave loop treats a lane whose `lane create` fails (setup failed or no worktree) as a stop with result `setup-failed`. That value is not in the spec's result list (conflict, dirty-overlap, wrong-branch, check-failed, ambiguous). The §8 script accepts any result text, so it works without code changes. | The spec's §4 says to skip a lane whose setup failed 'as a stop' but names no result for it. Calling it check-failed or conflict would be misleading. | skills/execute/SKILL.md |
| SPEC-007 | Additions beyond the spec text: (1) in a wave run, a lane listed in --merged that is not in this return (a pending unmerged lane merged before the first wave) has its committed specs with converge: pass made done; (2) passing --stopped without --merged also counts as a wave run, and a stopped lane never counts as merged; (3) a malformed option prints a JSON error and exits 1 without writing anything; (4) the wave-mode output adds a `stopped` key listing each stopped lane's result and new Q id; (5) after a failed post-merge check, no more lanes in that wave are merged, and they are merged first on the next run. | Decision 10 merges pending lanes before the first wave, and §8 needs a way to mark them done. The other points close gaps the spec left open without changing serial behaviour. | skills/execute/SKILL.md |

## 2026-12-08 · decisions

| Spec | Deviation | Decision | By |
|------|-----------|----------|----|
| SPEC-007 | Stop result `setup-failed` for a lane whose `lane create` fails | Accepted. A worktree-setup failure needs its own stop result, and the change is additive. The approved spec stays as written. For user review in the PR. | lead session |
