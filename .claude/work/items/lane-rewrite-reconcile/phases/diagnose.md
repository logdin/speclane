---
phase: diagnose
exit: pass
at: 6e087b2
checked_by: "agent"
attempt: 1
observed: "(1) After a rebase or amend of the commits a done spec recorded, execute's reconcile reports the old sha in unreachable and sets the spec to approved; the next run grades it again without rebuilding it. (2) A commit on the main tree's branch to a lane-owned path during a wave: lane compare returns changed: [] and lane merge fast-forwards or fails as a plain conflict."
expected: "(1) The spec keeps its status and commits: names the rewritten sha. (2) The wave stops with main-moved, naming the commit, path and lane; nothing merges."
root_cause: "(1) skills/execute/SKILL.md state script §2: the backward move clears any recorded sha on no ref without looking for the same work under a new sha (same Spec: trailer, patch-id or subject). (2) §9 lane helper: baseline snapshots only dirty paths and records no HEAD, so committed changes on the target branch are invisible to compare and merge."
confidence: "confirmed"
test_plan: "tests/scripts/test_lane_rewrites.py (from context/repro_test_lane_rewrites.py): 18 tests; on f359159 the 11 regression tests fail (RewrittenShas: rebased lane, reworded/patch-id, changed patch/subject, item-branch rebase, recorded-earlier copy, same-subject pairing; MainMovesDuringWave: compare commit, compare merge-on-main, compare rewound, merge refusal, commit between merges) and the 7 controls pass."
---
