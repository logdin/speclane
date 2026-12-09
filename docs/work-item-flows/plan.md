# Plan: delivering work-item flows

- **Status:** Draft for review (revision 4: rules settled by the prototype)
- **Date:** 2026-12-07
- **Inputs:** [PRD](prd.md) · [Design spec](design.md) · [ADR-0001](../adr/0001-types-are-profiles-over-one-phase-library.md) · [ADR-0002](../adr/0002-built-in-phases-configurable-flows.md) · [ADR-0003](../adr/0003-repo-is-the-system-of-record.md) · [ADR-0004](../adr/0004-bug-done-means-fails-before-passes-after.md)

Each phase is one pull request and ships on its own. The [prototype](https://github.com/logdin/speclane/tree/claude/prototype-item-flows/prototype/item-flows) holds the state engine and its scenario tests; phases 2–4 start from them. After every phase:

- existing work items still run;
- `tests/run.sh` passes;
- `claude plugin validate .` passes.

speclane is a plugin, so each phase also updates `CHANGELOG.md` and the version in `.claude-plugin/plugin.json`. Sizes are relative: S, M, L.

**Base branch:** `main`.

**What blocks each phase.** The [design spec's open questions](design.md#9-open-questions) are the source of truth.

| Phase | Blocked on |
|---|---|
| 1 | — (shipped in 0.1.4) |
| 2 | — (shipped in 0.2.0) |
| 3 | — (shipped in 0.2.0) |
| 4 | Phase 3, Q5, Q7 (ADR-0004 accepted, provisional) |
| 5 | — (shipped in 0.2.0) |
| 6 | Phase 3, Q4 |
| 7 | Phase 3, Q10 |

## Phase 0: Decide (this review)

- Accept or amend ADR-0001 to ADR-0004.
- Give a leaning on Q4, Q7 and Q10.

**Exit:** the four ADRs are marked Accepted or Rejected.

**Done 2026-12-07:** ADR-0001, ADR-0002 and ADR-0003 are Accepted. ADR-0004 is Accepted (provisional), to be revisited after five real bug items. Q4, Q7 and Q10 still need a leaning; they block phases 6, 4 and 7.

## Phase 1: Group the run display by lane (S) — shipped in 0.1.4 (PR #2, release PR #3)

- `workflows/execute.js:329`, `:381`, `:426`: set `opts.phase` to `` `Lane ${l.lane}` ``. Remove `meta.phases` (`:100-104`).
- Add `log()` lines for each spec event (design §6.1). Say `converge pass`, not `done`.
- `tests/workflow/execute.test.mjs`:
  - rewrite the meta test (`:10-12`);
  - assert `opts.phase` for each lane;
  - assert the log lines on pass, fix round and blocked.
- `CHANGELOG.md`, `docs/runbook.md`: one line each.

**Exit:**
- Tests pass. Labels are unchanged.
- In a live run in a scratch project with two lanes and a forced fix round, `/workflows` shows Lane A and Lane B groups in run order, with the fix agent inside its lane. This also answers Q1.
- **Done 2026-12-07:** tests pass, and the live run confirmed both (PR #2).

## Phase 2: Item model, exit records and reconcile (M) — shipped in 0.2.0

- Define the README frontmatter (design §3.5) and the exit record format for `phases/<phase>.md`. `/speclane:init` and its README template stay unchanged: items that init creates stay `legacy` until `/speclane:new` exists (phase 4). Writing `type: feature` from init would leave every new item stuck at intake (plan review, 2026-12-07).
- Add a phase library definition: the canonical order, kind (record or derived), actors, output keys and exit checks (design §3.2), as data the scripts read. `implement` and `converge` are one `execute` phase.
- Add the `legacy` profile for items with no `type` (design §3.7).
- Add the item reconcile script as a plugin file, `scripts/item_state.py`, which skills call through `${CLAUDE_PLUGIN_ROOT}`. It is not a heredoc, because `next`, `status` and later `init` all call it (design §4.1, O4; plan review, 2026-12-07):
  - it is read-only and runs no exit checks;
  - it runs the state script only once `specs/` exists;
  - it reads the state script from `${CLAUDE_PLUGIN_ROOT}` and passes execute's folder;
  - it reads `converge: untestable` from spec frontmatter.
- The state script gains `specs` and `lanes` fields in its output, added alongside the existing ones.
- Add `flows` to `schema/speclane.schema.json` and `docs/config.md`. `flows.<type>` supports only `waive` and `run` for now (ADR-0002, decision 5). `intake` (the label map) moves to phase 4 with `/speclane:new`, which is its only reader (plan review, 2026-12-07).
- Scratch-repo tests:
  - each type's phase order;
  - a later pass never re-opens a recorded phase, while derived phases follow the spec files;
  - waivers, including config and item waivers together;
  - legacy items read without any write;
  - an item with no `specs/` reconciles without error.

**Exit:**
- Tests pass.
- An existing v5 item runs through `/speclane:execute` and `/speclane:finalize` unchanged, and its files stay byte-identical after a reconcile (N2).
- Reconcile prints the right phase for one fixture item per type.

## Phase 3: `/speclane:next`, the inbox and questions (L) — shipped in 0.2.0 (3a PR #5, 3b PR #7)

Split in plan review (2026-12-07): **3a** is `/speclane:next`, `scripts/item_records.py`, the inbox across worktrees and branches, the `questions.md` format and redo; its live check uses a legacy item. **3b** is `/speclane:init` accepting an existing item folder and `/speclane:finalize` committing its reports with a `phases/finalize.md` record; its live check uses a hand-made `feature` item. Both ship as 0.2.0. **3a live check (2026-12-07):** `/speclane:finalize` invoked from `/speclane:next` through the Skill tool ran on the session model, not its `model: sonnet` pin (a direct run used Sonnet), so `next` hands finalize to you (plan review F1 fallback). **3b plan review (2026-12-07):** finalize's verdict is `pass`, `fail` or `unverified` (no gate commands; asks a question, burns no retry), from the gate alone (design §3.2).

- New skill `skills/next/SKILL.md` (design §4.2):
  - with an item, it runs the phase, checks its output keys, runs its exit check once, and writes and commits the record through a script (N6);
  - for a human phase, it first checks what you already did and records it; otherwise it prints exactly what to do, for example "run `/speclane:init <slug>`";
  - retry, redo (`--redo <phase>`, which also unblocks), and refusing an item whose furthest copy is on another branch (design §4.2);
  - without an item, it prints the inbox across local branches (design §6.3).
- The `questions.md` format and handling (design §4.4).
- `skills/init/SKILL.md`: accept an existing item folder that has README frontmatter and no `specs/` yet.
- `skills/finalize/SKILL.md`: write the `finalize` record (verdict and report path) through a script, and commit it (design §3.2).

**Exit:**
- Tests pass, including the inbox finding an item that exists only on another branch.
- In a scratch project, a feature item goes from `spec` to `done` using `/speclane:next` plus the human steps it names: `/speclane:init` and approval. The item waives `decide`, `review`, `deploy` and `verify-deployed`, which ship in later phases. It is created by hand, since `/speclane:new` ships in phase 4.
- A question puts the item in the inbox, and answering it resumes the item.

## Phase 4: Bug and chore flows (L) — 0.4.0

- `/speclane:new` intake, from an issue or a plain request, with the label map (design §6.4). Add `intake.labels` to the schema and `docs/config.md` here.
- The `diagnose` phase and its record (design §3.2).
- The spec drafter: two specs in two lanes for bugs, one spec for chores, with the hand-off check for bugs only (design §4.5, ADR-0004).
- A per-lane `grader` setting in `execute-lanes`, read by `convergeSpecs`, so chore lanes converge on Sonnet (design §4.3). The state script's lane input carries it. The prototype's harness confirmed it is missing today.
- `run: until-waiting` for chores (design §4.2).

**Exit:**
- Tests pass, including a two-lane bug where a SPEC-001 test that passes is a converge `fail`, and a chore lane that never uses the grader model.
- Live: a lane A worker commits a test that fails as its acceptance requires. **Already seen once** in the Q12 live run (2026-12-07). Repeat it with a spec written by the drafter.
- Live: a bug from a real issue goes from intake to `done` in four `/speclane:next` calls and one approval, with `deploy` and `verify-deployed` waived (they ship in phase 7).
- Live: a chore takes `/speclane:new`, two `/speclane:next` calls and one approval, with no grader-model call.

## Phase 5: Status view (M) — shipped early in 0.2.0 (PR #9)

Renamed from "Board" (2026-12-07): "board" now means the agent board of ADR-0005. Built on 3a, before phase 4; it shipped in 0.2.0 with phases 2 and 3.

- New skill `skills/status/SKILL.md`: a terminal table plus HTML in `${TMPDIR}`, over all local branches (design §6.2).

**Exit:**
- Tests pass, including escaping and an unchanged working tree.
- Live: the status view matches `/speclane:next`'s inbox for the same items.

## Phase 6: Feature doc set and ID-based readiness (L) — 0.6.0

- The `decide` phase writes the doc set into `docs/`, using templates under `skills/` (design §3.6).
- `/speclane:next` reads the plan's "Blocked on" table, the Q statuses and the ADR headers before it starts a delivery phase.
- Delivery-phase items, per Q4.
- Use the name "design spec" for the feature-level document throughout (O1).
- The `review` phase: `/speclane:next` runs `/speclane:review-plan` on the doc set and records the result (design §3.2).

**Exit:**
- Tests pass.
- Live: `/speclane:next` refuses a delivery phase while its Q is open, and allows it once the Q is closed.
- A Q added after a phase started doesn't move that phase back.

## Phase 7: Deploy and verify-deployed phases (M) — 0.7.0

- `deploy` and `verify-deployed` phases, with records placed as Q10 decides. The actor is you by default, or a configured command.

**Exit:**
- Tests pass.
- Live: a bug item stays `waiting-on-human` at deploy until its record exists.

## Later, not planned

- `refactor` and `spike` flows. Both reuse phase 4's machinery, plus the `behaviour-unchanged` mode and the `investigate` and `report` phases.
- An opt-in one-way copy of phase to GitHub Projects or Vercel Board (ADR-0003).
- Claims with leases for parallel sessions (Q8).

## Risks

| Risk | Effect | Mitigation |
|---|---|---|
| Ceremony creeps back into small flows | People skip speclane for small work again (G2 lost) | Success measure: a chore takes two calls and one approval. Review any phase added to `chore` or `bug`. |
| A wrong exit record sticks, because records are never re-checked | An item moves on from a bad diagnose | Records carry the sha and who checked. To redo a phase, delete its record in a commit. The bug's before/after check catches a wrong diagnose later. |
| Item reconcile and spec reconcile disagree | The status view and `/speclane:next` show different states | One script for both. Item reconcile calls the spec state script and never re-parses specs itself. |
| A lane A worker won't commit a failing test, or "fixes" it | The bug flow stalls at lane A | Q12 live run: the worker committed the failing test as asked. Keep the drafter's wording explicit, and repeat the check in phase 4. |
| A run stops between lanes A and B | The item branch has a failing test | The item shows blocked or waiting. Finalize's gate keeps `main` clean. |
| Agents mark facts "verified" by habit | The decide phase's exit check means nothing | The grader re-checks one verified fact per document in phase 6. |
| Removing `meta.phases` renders badly | The run display gets worse, not better | Phase 1's live exit check. Revert if the groups are out of order. |
| The inbox reads many branches slowly | `/speclane:next` feels slow in big repos | Read only branches whose tip changed since the last run; cache in `${TMPDIR}`. |

## Rollback

- **Phase 1:** revert the PR. It only changes the display.
- **Phase 2:** revert the PR. Today's skills ignore README frontmatter and `phases/`. The new state-script fields only add to its output.
- **Phase 3:** revert the PR. The existing commands keep working. Committed exit records stay as inert files.
- **Phase 4:** revert the PR. Bug items fall back to converge mode `criteria`. `/speclane:new` disappears, and items it created run as features.
- **Phase 5:** revert the PR. Nothing else depends on the status view.
- **Phase 6:** revert the PR. Feature items without the doc set still run through the `plans/` path.
- **Phase 7:** revert the PR, or waive `deploy` and `verify-deployed` in config.
