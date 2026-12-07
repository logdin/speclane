# Prototype findings: work-item flows

- **Date:** 2026-12-07
- **Settles:** the gaps in [design §10](../../docs/work-item-flows/design.md#10-known-gaps-to-settle-with-the-prototype), and checks [ADR-0004](../../docs/adr/0004-bug-done-means-fails-before-passes-after.md) (test-first bugs) against today's workflow.
- **Code:** `flowproto.py` (state engine), `test_flowproto.py` (12 scenarios in scratch git repos), `bug_lanes.test.mjs` (4 scenarios against `workflows/execute.js` in the stub harness).

```bash
python3 -m unittest prototype/item-flows/test_flowproto.py
```

```bash
node prototype/item-flows/bug_lanes.test.mjs
```

The prototype is throwaway. It isn't wired into the skills. It reads spec statuses from spec frontmatter, not from `Spec:` trailers through the real state script.

## What it settled

| Gap (design §10) | Rule that works | Shown by |
|---|---|---|
| Human phases never get recorded | **Most phases need no record at all.** `spec`, `approve`, `implement` and `converge` are worked out from the spec files, so you approving a spec *is* the record. Only `intake`, `diagnose`, `finalize`, `deploy` and `verify-deployed` keep records. For the human ones (`intake`, `deploy`), `next` evaluates the check before it reports waiting, and writes the record when it passes. Intake's confirmation happens inside `/speclane:new`. | `test_chore_takes_new_plus_two_calls`, `test_human_phase_recorded_when_done` |
| Legacy items look stuck | Solved by the rule above. A v5 item's phases all come from its spec files, so it reconciles to the right phase and nothing is written. | `test_legacy_item_reads_without_writing` |
| Reconcile went backwards | Records are never re-checked: diagnose stays `pass` after the fix. Phases worked out from spec files *can* go back, which is correct: a new draft spec reopens approval. | `test_bug_flow_and_monotonic_after_fix`, `test_new_draft_spec_reopens_approve` |
| Redo, retry and unblock | A failed attempt is replaced by the next one (`attempt` counts up). Two failures block the item. Redo deletes the record for that phase **and every later one** in one commit, and it doubles as unblock. A blocked spec unblocks the way the runbook already says. | `test_retry_block_and_redo`, `test_blocked_spec_blocks_item_and_unblock_resumes` |
| Inbox items checked out elsewhere | The inbox reads every local branch with `git show`, and the copy that is furthest along wins. `next` refuses an item whose furthest copy is on another branch, and names that branch. | `test_inbox_reads_other_branches_and_next_refuses_elsewhere` |
| Waiting on you | Open questions and `untestable` converge results both put the item in the inbox with the reason. `dropped` works as a hand-set state. | `test_open_question_and_untestable_wait_on_you`, `test_dropped` |
| Bug spec shape | The spec phase for a bug passes only with two specs (test-first). One spec keeps the item at `spec`. | `test_bug_spec_shape_requires_two_specs` |

## Test-first bugs run on today's `execute-lanes` unchanged

The test-first design (ADR-0004) runs on today's `execute-lanes` with no workflow change:

- **Order holds.** Lane A (the test) converges before lane B (the fix) starts.
- **A test that catches nothing stops the item.** When SPEC-001's test already passes, its converge fails. After the fix rounds, SPEC-001 is blocked and lane B is skipped. The fix never runs on top of a useless test.
- **SPEC-001 is never re-graded after the fix.** A fix round in lane B re-converges only lane B's specs. That matters, because SPEC-001's "the test fails" criterion is false once the fix lands.

## What it found that the design got wrong or missed

1. **Chores can't converge on Sonnet today.** A `sonnet` worker lane still converges on the global `graderModel` (`bug_lanes.test.mjs`, the GAP scenario). R11 needs a per-lane grader setting, read by `convergeSpecs` and carried by the state script. The change is small, but it is a real change to `execute-lanes`. The design called it out but understated it.
2. **`implement` and `converge` should be one phase.** In practice one `/speclane:execute` run does both, but as two phases they cost two `next` calls. Merging them into one `execute` phase (passing when every spec is `done`) cuts a bug from 5 calls to 4, and keeps chores at 2.
3. **Call counts, measured:**
   - a chore takes `/speclane:new`, 2 `next` calls and 1 approval;
   - a bug (deploy waived) takes `/speclane:new`, 5 `next` calls and 1 approval.
   - The call that drafts specs already reports "waiting on you to approve", so approval costs no extra `next` call. The PRD's chore measure holds.
4. **Finalize needs a record its script writes.** Today finalize writes its report with the Write tool and may not commit it. The prototype's `finalize` record (`verdict`) is what reconcile needs, so finalize must also write one through a script.
5. **The inbox scales with branches × items.** Each call reconciles every item on every local branch. That's fine in a scratch repo. A real repo with many merged branches needs either a cache keyed by branch tip, or skipping items that are `done` on the default branch.

## Still unproven (needs a live run)

- **Q12:** will a lane A worker commit a test that is *meant* to fail? The worker contract says to commit "only after its checks pass" (`skills/execute/SKILL.md:240`). The harness can't show how a model reads that.
- **The real state script reconciling a two-lane bug item** from `Spec:` trailers. The prototype uses frontmatter statuses.
- **Whether the inbox's `git show` reads see what other worktrees have committed.** They share refs, so they should; the prototype only tested branches in one checkout.

## Changes for revision 4 of the docs

- Design §3.2: mark which phases are recorded and which are worked out from spec files. Merge `implement` and `converge` into `execute`.
- Design §10: replace each gap with the rule above.
- Design §4.3 and the plan's phase 4: a per-lane grader setting for chores.
- PRD: call counts as measured. A bug takes 4 `next` calls once `execute` is one phase.
- Plan: finalize writes its record through a script; the inbox gets a cache, or skips `done` items.
