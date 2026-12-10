# Changelog

## Unreleased

Pipeline view: what is running, how long each phase took, what is left (item item-pipeline-view).

- **`item_state.py --timeline`** returns each phase's start, end, duration and actor. Agent phases also get their agent time and wait time, plus execute's per-lane counts. It is computed from git author times and a new `Started: <epoch>` trailer. It is read-only and costs nothing without the flag.
- **`item_records.py --started N`** on `write`, `finalize` and `handoff-record` adds that trailer. Execute's bookkeeping commit, finalize and init's lead mode pass it.
- **`/speclane:status` with an item** shows a `### Timeline` block, an HTML pipeline strip and a live Progress column per lane (committed / in progress / left). It also shows a run line from the run marker `${TMPDIR}/speclane-run/<item>.json`, which execute writes at the start of a run and removes after bookkeeping.
- **`/workflows` panel:** execute creates every lane's sections up front, before any agent runs, as `Lane X · implement · <titles>` and `Lane X · converge`, with an optional `pipelineHeader` section first. The panel shows the whole plan from the start, not only the agents that have begun.
- **`item.state` snapshots** carry a compact, time-independent timeline. It is dropped when the rendered body would exceed 8,000 characters.

- **Execute's pre-flight asks git once for its in-progress checks.** The state script resolved `MERGE_HEAD`, `CHERRY_PICK_HEAD`, `REVERT_HEAD`, `rebase-merge` and `rebase-apply` with five `git rev-parse --git-path` calls. It now makes one call with five `--git-path` arguments. Errors are unchanged, and a test now covers each operation.

Faster converge for long lanes (plan converge-parallel).

- **The project's suite runs once per converge round, not once per grader.** Before grading at a new HEAD (when converge starts and after each fix round), the new read-only `speclane:suite` agent runs `commands.test` and `commands.analyze` once. It skips commands with `{files}` and honours `when`. Each output goes to a log in the repository's git directory (untracked), and the shell appends `SPECLANE_EXIT=<n>`. Graders read those logs for criteria that run the same command, instead of running the suite again. `speclane:suite` is pinned to `claude-opus-4-6`, and `graderModel` overrides it, as for converge.
- **Graders run in parallel when the shared run passes.** New config key `maxParallelGraders` (default `4`): graders run in chunks of that size, in lane order. Results are still handled in lane order with the same code, so the first failure gets the fix round, `introducedBy` routes as before, and later results in its chunk are dropped (logged) and graded again after the fix. A failing shared run, an unusable one (no result, a dirty tree, a skipped command, a log not named after this HEAD, a HEAD that isn't the latest fix commit), a worker that stopped mid-lane, or `maxParallelGraders: 1` grades one spec at a time. `1` also skips the suite agent, so it is the original converge exactly. The workflow's return is unchanged.
- Estimate for a 13-spec lane (adr-0005-bridge run): converge from about 124 minutes to about 30-45 with the default of 4.

Faster offline test suite (`tests/run.sh`); no test dropped or changed.

- **Each section runs once.** `tests/run.sh` used to run every section twice (once for the output, once for the exit code). It now captures both from one run, prints the same tail, and lists the failing test names on failure.
- **Script tests run in parallel.** New `tests/run_scripts.py` runs each `tests/scripts` test class in its own process, in a pool the size of the CPU count (`SPECLANE_TEST_JOBS` overrides it). It prints in discovery order and fails if any class fails or the test count differs from discovery. `SPECLANE_TEST_TIMES=1` prints the time each class took.
- **Shared fixtures.** `test_scripts.cached` builds a scratch-repo fixture once per process and gives each test its own `copytree` copy. `lead_item` (and with it `approvable_item`) and `Finalize`'s setup use it. The test `sh()` helper runs git without system config and with auto gc and maintenance off.

- **`item_state.py <item>` runs about half the git commands, with the same output.** The item was reconciled twice: once for its own row and again when the branch scan behind `elsewhere` reached the current checkout. The scan now reuses the row it already has; `item_records.py` and `board_answers.py`, which check `elsewhere` before they write, reuse it the same way. Within one evaluation, the decide commit (`git log -1 -- …/phases/decide.md`, asked three times) and each spec's history (`git log --branches --remotes -p`, asked twice per spec under lead mode) are read once. On a small lead-mode item this goes from 46 to 21 git commands; `--inbox` goes from 25 to 21. `/speclane:next`, `/speclane:status` and `/speclane:execute` all run this script.

Rewritten spec commits and main-tree commits during a wave (bug item lane-rewrite-reconcile).

- **A rewritten spec commit no longer sends a `done` spec back to `approved`.** When a recorded sha left every ref (a rebase of a lane branch or of the item branch, or an amend) but its object still exists, execute's reconcile replaces it with the spec's reachable trailer commit it became: by `git patch-id --stable` first, then by subject against commits not recorded before, one to one. The status is kept, the state script's output gains `rewritten` (`{specId: {oldSha: newSha}}`, only when non-empty), and `changes` says so. Unmatched or pruned shas are cleared as before.
- **A commit on the main tree's branch during a wave stops the wave.** The §9 lane helper's `baseline` also records `head`, `head_branch` and `own`; `compare A,B` reports `moved: [{commit, path, lane}]` and a `message` for commits since then (or a rewind) that touch a path one of those lanes owns, and `merge X` refuses with the new result `main-moved` before `dirty-overlap`. Execute's wave loop stops every lane of the wave with `main-moved` and merges nothing. The helper's state file is now written atomically.

Board bridge (ADR-0005), opt-in with the new `board` config key.

- **Outbox.** `scripts/outbox.py` owns a local event outbox under the git common dir (`speclane/outbox.jsonl`, locked by `speclane/outbox.lock`). With `board` set, `/speclane:next` and `/speclane:status` append `item.state` snapshots (`outbox.py snapshot`), `item_records.py` appends `item.phase.recorded` after each record commit, and `outbox.py lane` is ready for parallel-lanes SPEC-009. Appends are best effort: one warning, never a failed command. Without `board`, nothing is written.
- **Shipper.** `scripts/board_ship.py` sends the outbox to the board's `POST /v1/ingest` in batches under its limits, applies each response by id, emits `branch.gone` for deleted branches, and resumes safely after a crash. `--backfill <item>` rebuilds an in-flight item's events. It runs non-fatally at the end of `/speclane:next` and `/speclane:execute`.
- **Answer import.** `scripts/board_answers.py` imports board answers to open questions into `questions.md` (new `/speclane:next` step §3b2), only from a granted user in the question's open thread, never for a human gate, sanitised and committed; the pass then stops so you see them. `item_records.py human` refuses a manual finalize pass from a board answer.
- **Credentials** come only from `SPECLANE_BOARD_URL`, `SPECLANE_BOARD_CLIENT_ID` and `SPECLANE_BOARD_CLIENT_SECRET`, and are sent only to the configured origin; redirects are never followed (`scripts/board_http.py`).
- `item_state.py` passes `board` through after a type check and reports `open_questions` with their text. Docs: ADR-0005 amendment with the contract rulings (question ids, lock file, `branch.gone` ids, dirty snapshots), runbook "Board" section, config and design §5.

## 0.4.0 (2026-12-09)

Lead mode (ADR-0006), opt-in per type.

- **Opt in with `flows.<type>.lead`.** New config key `flows.<type>.lead` (`true`/`false`, default `false`), allowed only for types with a `leadable` list in `flows.json` (`feature`, `refactor`); elsewhere it is a pre-flight error. The schema gains `$defs.flowLead` for those types. Projects that don't set it see no change.
- **Acceptance is a record.** The `decide` record takes two optional keys, `accepted_by` (only `human`, and only with `--by human`) and `accepted_files` (comma-separated paths and ADR ids, each resolved; accepted ADRs must be `Accepted`). `item_records.py write` refuses anything else with nothing written. Lead mode is on only with full acceptance, a single accepted plan with a Specification Breakdown, a real `review` record for features, and README `type` and `waivers` unchanged since the acceptance.
- **The lead owns spec (feature, refactor) and approve (feature).** `item_state.py` reports those phases `active` with `actor: lead`, and says why lead mode is off when it is. New `item_records.py` commands:
  - `lead-check <item>`: prints lead mode's status; exit 0 when on.
  - `approve --lead <item> <SPEC-NNN>...`: all-or-nothing approval of drafts that trace to the accepted plan, passed the hand-off check at their current hash and cite no ask-tier ADR. Sets `approved_by: lead`; a spec without `approved_by` was approved by you.
  - `handoff-record <item> --json FILE`: in lead mode, writes `reports/handoff-check.md` with a `**Round**` and a `**Checked**` hash of every draft, committed with the drafts.
  - `decision <item> --tier fits|extends|ask --adr ADR-NNNN|none --text TEXT`: logs a lead decision in the item's `decisions.md`; `ask` opens a question so the phase waits on you.
  - `decisions <item>`: prints the "Decisions made" list for a PR body.
- **`/speclane:init --lead` and the lead path in `/speclane:next`.** `next` runs `lead-check`, follows init's `--lead` mode (drafts from the accepted plan; the lead may update its own drafts, each round re-checked, up to three rounds), then `approve --lead`. The lead never edits an approved spec or a draft waiting on you.
- **`/speclane:next <item> --until finalize`** loops a lead-mode item and stops before finalize, at any gate of yours, on a board-imported answer it hasn't shown you (`board_answers`), on an ask-tier ADR, or when a pass makes no progress. It never pushes, opens a PR or merges.
- Guards: a spec you approved by hand that changes after its approval commit is a reconcile error; a lead approval without a current acceptance waits on you. Inbox copies of other branches now include `docs/adr/`.
- Docs: runbook "Lead mode" section; design §3.2, §3.4, §3.5, §4.2 and §5 updated.

ADR-0006 follow-ups.

- **A committed edit to a spec you approved by hand is now caught.** With lead mode on, the hand-approval guard compares the spec with the first hand-approved version of its current approval run (walked with `--first-parent`), not the latest committed `approved` version, so an edit committed with `status: approved` kept is a reconcile error too. `approved_by: human` is checked as well. Execute's `committed`, `done` and `skipped` moves don't reset the baseline, and its `### Converge Checklist` section is ignored; `draft`, `blocked`, `deferred` and a lead approval do. The error now says how to clear it: revert the edit, or set the spec to draft and approve it again.
- **The lead can write the Proposed ADR that `decision --tier ask` needs.** `/speclane:init --lead` step 4 and `/speclane:next` "Lead decisions" give the path: number it after the repo's `docs/adr/` and the item's `docs/`, copy the ADR template to `docs/adr/NNNN-<slug>.md`, keep `Proposed`, run `decision`, and delete the file if it refuses. Both next allow-lists permit that new ADR. You accept or reject it by its status.
- **The ADR template parses.** `skills/init/adr-template.md` now uses a four-digit `ADR-{NNNN}` id and `- **Key:** value` header lines, with the other statuses and the optional `- **Tier:** ask` line in a comment. `decision --tier ask` on an ADR with no `- **Status:**` header line now says so instead of "is not a file".
- **An accepted ask-tier ADR no longer stops `--until finalize` on every pass.** `item_state.py` reports a new `lead.ask_tier_open`: the ask-tier ADRs except those you accepted (in `accepted_files`) that are unchanged since the decide record's commit, committed or not. `/speclane:next --until finalize` stop 4 reads it and says how to clear it (`--redo decide`). `lead.ask_tier` is unchanged, and specs that cite an ask-tier ADR still wait for your approval.

Deferred specs (plan Decision 18).

- **New spec status `deferred`**, yours only: a parked spec that never runs. It holds its dependents and later lane-mates like a draft, counts as finished for lane order, and lets the item reach finalize once at least one spec is `done`. Execute's pre-flight rejects a `deferred` status that `defer` didn't set. `item_state` waits on you when deferred specs leave nothing runnable; `/speclane:status` shows the reason.
- **`item_records.py defer <item> <SPEC-NNN> --by human --reason TEXT`** parks a draft or approved spec (refused once its code landed, while a lane branch exists, or for `bug`/`chore` items) and removes `approved_by`. **`item_records.py undefer <item> <SPEC-NNN> --by human`** returns it to `draft`; refused once finalize passed.
- Finalize's gate passes deferred specs without trailer commits, fails one with commits, and the validation report gains a `## Deferred specs` table. The lead never runs `defer` or `undefer`.
- Docs: runbook "Deferring a spec" section, with the migration of the parallel-lanes item's SPEC-009.

## 0.3.1 (2026-12-09)

Lane groups in `/workflows` name their specs.

- execute-lanes: each lane's group in `/workflows` now says what the lane is for, built from its spec titles: `Lane A · Config keys → Lane helper` instead of `Lane A`. Labels are cut at 60 characters. A lane whose specs have no titles still shows `Lane A`. The execute skill now sends each spec's `title` in the workflow input, in both full and single-spec runs.

## 0.3.0 (2026-12-09)

Parallel lanes (opt-in) and the flows file.

- **Parallel lanes (opt-in).** New config key `maxParallelLanes` (default 1) lets `/speclane:execute` run independent lanes at the same time, in waves: each lane in its own git worktree under `worktreeDir` (default `.speclane/worktrees`) on a branch `speclane/<item>/<lane>`. Between waves the skill merges each finished lane (never rebases), runs the project's checks after every real merge commit, and records state; a lane is `done` only once it merged and its check passed. Lanes that share a `## Files` path never share a wave (lane rule 6). A merge conflict, dirty overlap, branch switch or failed check stops the run and adds a `questions.md` entry; the summary prints the recovery (`git revert -m 1` for a failed check, `lane prune <item> --force` to drop lane work). New `commands.setup` runs once in each new worktree. The default (1) keeps today's behaviour: serial lanes in the main tree, same dry-run output. Schema: the new keys (`maxParallelLanes`, `worktreeDir`, `commands.setup`) are in the current schema; a config pinned to an older schema URL rejects them (`additionalProperties: false`), so move a tagged `$schema` URL to a release that has them before adding them. Runbook: new "Parallel runs" section.

- **The phase library and flows are one file, `flows.json`** (ADR-0007). `scripts/item_state.py` loads and validates it at start; exit checks and type rules stay in Python behind registered names. No behaviour changes. `/speclane:status`'s HTML view labels `provisional` types (`refactor`, `spike`). `docs/config.md` no longer says that nothing reads `flows`.

## 0.2.0 (2026-12-08)

Work-item flows, phases 2 and 3, plus the status view (plan phase 5, shipped early).

- **New `/speclane:next`.** `/speclane:next <item>` works out the item's phase and runs it (`/speclane:execute`) or tells you the one step that's yours (`/speclane:init`, approval, `/speclane:finalize`, a question). `/speclane:next` alone is an inbox of every item on every local branch, waiting on you first; items in other worktrees include their uncommitted approvals. `--redo <phase>` reruns a recorded phase. Existing items work unchanged: without a `type` they follow spec → approve → execute → finalize.
- **New `/speclane:status`.** A read-only status view of every work item on every local branch: one column per phase in canonical order, waived phases struck through with their reason, items waiting on you first, plus a self-contained HTML copy at `${TMPDIR}/speclane-status.html`. `/speclane:status <item>` adds the item's lanes and specs by status. It reads the same scan as the inbox, so the two always agree (`scripts/item_status.py`; `item_state.py` output now also carries titles and the lanes table).
- `scripts/item_records.py` writes and commits phase records; `scripts/item_state.py --inbox` reads every local branch.
- **Typed items, finalize and init.** `/speclane:finalize` commits its reports together with a `phases/finalize.md` record (`item_records.py finalize`). The verdict comes from the gate commands alone: `pass`, `fail`, or `unverified` when no gate commands are configured. `unverified` asks in `questions.md` and burns no retry; answer `→ accept` for a manual pass. Reviewer and verifier findings stay advisory and show on the report's new **Verdict** line. `/speclane:init <slug>` accepts an existing item folder with no specs, keeping its README frontmatter. Legacy items are unchanged.
- Groundwork for work-item flows, used by `/speclane:next` and `/speclane:status`:
  - `scripts/item_state.py` works out a work item's phase and state (read-only) from its README frontmatter, `phases/` records and the spec statuses reconciled from `Spec:` trailers. Items without a `type` (every item today) follow the built-in `legacy` flow.
  - execute's state script now also outputs every spec (`specs`) and the lanes table (`laneTable`).
  - New `flows` config key (`waive`, `run`), checked by the schema and by `item_state.py`.
- Design: ADR-0005 (an optional board fed from a local event outbox; only answers come back) and ADR-0006 (opt-in lead ownership of spec and approve after a recorded doc-set acceptance) are accepted. Neither is built yet.

## 0.1.4 (2026-12-07)

- execute-lanes: `/workflows` now groups agents by lane (`Lane A`, `Lane B`, …) instead of by kind (Converge, Implement, Fix), and the run log has a line for each spec event: committed, converge pass/fail/untestable, fix committed, blocked, lane stopped. `meta.phases` is gone, since a static list can't name lanes.

## 0.1.3 (2026-11-17)

- review-plan: reviewers take an optional `name`, so two reviewers on the same agent type (like the two built-ins) are told apart in labels and the report. Found in the first live run of `/speclane:plan` and `/speclane:review-plan`.
- `graderModel` config: overrides the `claude-opus-4-6` pin for converge, the hand-off check and the finalize verifier (default unchanged). The skills always pass it when set and print a one-line warning when it equals the session model (a live run first showed a session silently swapping it back to the pin).

## 0.1.2 (2026-11-17)

Fixes from an independent review:
- Frontmatter `# comments` (as in the spec template) no longer break pre-flight (`rounds` crashed) or turn into extra reviewer groups in finalize. Quoted values keep their `#`.
- A `draft` spec now holds the specs that depend on it and its later lane-mates; before, a dependent lane could run on top of an unapproved spec.
- A spec without `id:` is a pre-flight error, not a crash after the run.
- The workflow return file is resolved explicitly (`${TMPDIR:-/tmp}`, which Linux often leaves unset) and named per item.
- Single-spec refusal commits any reconcile it wrote instead of leaving item files dirty.
- Docs: lane names are single capital letters; shell, git (2.22+) and model requirements; v4/v5 explained; config copy steps; Python example; stale internal references removed.

## 0.1.1 (2026-11-17)

- Holding is now transitive: a spec behind a held (not just blocked) dependency or lane-mate is held too. Before, such a spec flipped `skipped → approved` on every reconcile and back again after the run.
- Single-spec mode: the skill always runs its check script (a live run decided the refusal by itself instead).
- Docs: finalize's report writes are also hit by the `.claude/` sensitive-path prompt; what is live-verified is listed under Known limits.

## 0.1.0 (2026-11-17)

First release: an in-house planner/worker spec system (v5), packaged as a project-neutral plugin.

- Skills `/speclane:plan`, `:review-plan`, `:init`, `:execute`, `:finalize`.
- Agents `speclane:converge` and `speclane:handoff-check`, pinned to `claude-opus-4-6`.
- Workflows `speclane:execute-lanes`, `:finalize-agents`, `:review-plan-agents`.
- Per-project config `.claude/speclane.json` with a JSON schema; fictional examples for a Flutter app, a pnpm monorepo and a docs-only repo.
- Offline test suite (`tests/run.sh`), run in CI.
