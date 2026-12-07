# Plan: delivering work-item flows

- **Status:** Draft for review
- **Date:** 2026-12-07
- **Inputs:** [PRD](prd.md) · [Design spec](design.md) · [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) · [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) · [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) · [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md)

Each phase is one pull request and ships on its own. After every phase:

- existing work items still run;
- `tests/run.sh` passes;
- `claude plugin validate .` passes.

speclane is a plugin, so each phase also updates `CHANGELOG.md` and the version in `.claude-plugin/plugin.json`. Sizes are relative: S, M, L.

**Base branch:** `main`.

**What blocks each phase.** The [design spec's open questions](design.md#9-open-questions) are the source of truth.

| Phase | Blocked on |
|---|---|
| 1 | — (Q1 is checked during the phase) |
| 2 | ADR-0001, ADR-0002, ADR-0003, Q6 |
| 3 | Phase 2 |
| 4 | Phase 3, ADR-0004, Q3, Q5, Q7 |
| 5 | Phase 2, Q2 |
| 6 | Phase 3, Q4 |
| 7 | Phase 3 |

## Phase 0: Decide (this review)

- Accept or amend ADR-0001 to ADR-0004.
- Give a leaning on Q4, Q6 and Q7.

**Exit:** the four ADRs are marked Accepted or Rejected.

## Phase 1: Group the run display by lane (S) — 0.1.4

- `workflows/execute.js:329`, `:381`, `:426`: set `opts.phase` to `` `Lane ${l.lane}` ``. Remove `meta.phases` (`:100-104`).
- Add `log()` lines for each spec status change (design §6.1).
- `tests/workflow/execute.test.mjs`:
  - rewrite the meta test (`:10-12`);
  - assert `opts.phase` for each lane;
  - assert the log lines on pass, fix round and blocked.
- `CHANGELOG.md`, `docs/runbook.md`: one line each.

**Exit:**
- Tests pass. Labels are unchanged.
- In a live run in a scratch project with two lanes and a forced fix round, `/workflows` shows Lane A and Lane B groups in run order, with the fix agent inside its lane. This also answers Q1.

## Phase 2: Item model and reconcile (M) — 0.2.0

- Add README frontmatter (design §3.5) to `skills/init/readme-template.md`.
- Add a phase library definition: the canonical order, actors, output schemas and exit checks (design §3.2), as data the scripts read.
- Add an item reconcile script (design §4.1). It calls the existing state script, which gains `specs` and `lanes` fields in its output.
- Add `flows` and `intake` to `schema/speclane.schema.json` and `docs/config.md`.
- Add scratch-repo tests: each type's phase order, waivers, no type means `feature`, and a v5 item running unchanged.

**Exit:**
- Tests pass, and an existing v5 item runs through `/speclane:execute` unchanged (N2).
- Reconcile prints the right phase for one fixture item per type.

## Phase 3: `/speclane:next`, the inbox and questions (M) — 0.3.0

- New skill `skills/next/SKILL.md`:
  - with an item, it runs one phase, validates its schema and runs its exit check (design §4.2);
  - without an item, it prints the inbox.
- `questions.md` format and handling (design §4.4).
- `feature` items route the phases that already exist (spec, approve, implement, converge, finalize) to today's skills.

**Exit:**
- Tests pass.
- In a scratch project, a feature item reaches `done` using only `/speclane:next`.
- A question puts the item in the inbox, and answering it resumes the item.

## Phase 4: Bug and chore flows (L) — 0.4.0

- `/speclane:new` intake, from an issue or a plain request, with the label map (design §6.4).
- `diagnose` phase, with its schema and `repro_cmd` exit check.
- Converge modes `fail-before-pass-after` and `gate` (design §4.3). This touches `agents/converge.md` and `workflows/execute.js`.
- The `chore` flow, with a Sonnet worker and no Opus call.

**Exit:**
- Tests pass, including a regression test that passes at the parent commit being rejected.
- Live: a bug from a real issue goes from intake to `done`, with converge showing the test failing before and passing after.
- Live: a chore finishes in two calls or fewer, with no grader call.

## Phase 5: Board (M) — 0.5.0

- New skill `skills/status/SKILL.md`: a terminal table plus HTML in `${TMPDIR}` (design §6.2).

**Exit:**
- Tests pass, including escaping and an unchanged working tree.
- Live: the board matches `/speclane:next`'s inbox for the same items.

## Phase 6: Feature doc set and ID-based readiness (L) — 0.6.0

- The `decide` phase writes the doc set into `docs/` using templates under `skills/` (design §3.6).
- Reconcile reads the plan's "Blocked on" table, the Q statuses and the ADR headers.
- Delivery-phase items, per Q4.
- Rename the feature-level document to "design spec" across the docs (O1).

**Exit:**
- Tests pass.
- Live: `/speclane:next` refuses a delivery phase while its Q is open, and allows it once the Q is closed.

## Phase 7: Deploy and verify-deployed phases (M) — 0.7.0

- `deploy` and `verify-deployed` phases with their schemas (design §3.2). The actor is you by default, or a configured command.

**Exit:**
- Tests pass.
- Live: a bug item stays `waiting-on-human` at deploy until its record exists.

## Later, not planned

- `refactor` and `spike` flows. Both reuse phase 4's machinery, plus the `behaviour-unchanged` mode and the `investigate` and `report` phases.
- Opt-in one-way copy of phase to GitHub Projects or Vercel Board (ADR-0003).
- Claims with leases for parallel sessions (Q8).

## Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Ceremony creeps back into small flows | People skip speclane for small work again (G2 lost) | Success measure: chores finish in two calls or fewer. Review any phase added to `chore` or `bug`. |
| Item reconcile and spec reconcile disagree | The board and `/speclane:next` show different states | One script for both. Item reconcile calls the spec state script and never re-parses specs itself. |
| The test before the fix runs in the session's tree | Uncommitted work is lost or mixed up | Q3 decides isolation before phase 4. The run refuses to start on a dirty tree. |
| Agents mark facts "verified" by habit | The decide phase's exit check means nothing | The grader re-checks one verified fact per document in phase 6. |
| Removing `meta.phases` renders badly | The run display gets worse, not better | Phase 1's live exit check. Revert if the groups are out of order. |

## Rollback

- **Phase 1:** revert the PR. It only changes the display.
- **Phase 2:** revert the PR. The frontmatter cache fields are ignored by today's skills. The new state-script fields only add to its output.
- **Phase 3:** revert the PR. The existing commands keep working, since `/speclane:next` only calls them.
- **Phase 4:** revert the PR. Bug items fall back to converge mode `criteria`. `/speclane:new` disappears, and items it created still run as features.
- **Phase 5:** revert the PR. Nothing else depends on the board.
- **Phase 6:** revert the PR. Feature items without the doc set still run through the `plans/` path.
- **Phase 7:** revert the PR, or waive `deploy` and `verify-deployed` in config.
