# speclane runbook

For plan-driven, multi-spec work. The main session plans; workers implement one commit per spec; an independent grader on a different model checks each one.

## The flow

```
0. .claude/speclane.json                  — project config (docs/config.md); optional
1. /speclane:plan <feature | --from doc>  — optional: write {workDir}/plans/<slug>.md
2. /speclane:review-plan <plan-file>      — optional: multi-agent review of the plan
3. /speclane:init <plan-file>             — draft specs + lanes in {workDir}/items/<slug>/,
                                            then the cross-model speclane:handoff-check (reports/handoff-check.md)
4. Approve                                — you set `status: approved` in each spec you accept; only approved specs run
5. /speclane:execute <slug> --dry-run     — pre-flight + reconcile + guard; prints the run order
                                            (and the waves, with maxParallelLanes ≥ 2)
6. /speclane:execute <slug>               — lanes run in order (by default) or in parallel waves
                                            (see "Parallel runs"); each worker makes one commit per spec
                                            (`Spec: <slug>/SPEC-NNN` trailer), then speclane:converge grades the lane
                                            (pinned claude-opus-4-6, 3-round cap)
7. /speclane:finalize <slug>              — gates on reconciled state, reviewers, cross-model verify for
                                            highRisk paths, one serial analyze/test pass, validation report
8. Merge                                  — see "Merging spec branches"
```

`/speclane:init` and `/speclane:plan` are `disable-model-invocation: true`: only you can start them.

### Driving an item with `/speclane:next`

`/speclane:next {item}` works out where an item is and does the next thing: it runs `/speclane:execute` itself, or tells you the one step that's yours (run `/speclane:init`, approve the drafts, run `/speclane:finalize`, answer a question). Finalize stays yours to start because its Sonnet pin applies only then. `/speclane:next` alone is the inbox: every item on every local branch, waiting on you first. Items read from another worktree include that worktree's uncommitted approvals.

- The phase comes from `scripts/item_state.py`, never from memory. Items without a `type` (all items today) follow the legacy flow: spec → approve → execute → finalize. A finalized legacy item counts as done once `reports/validation-*.md` exists.
- `/speclane:next {item} --redo {phase}` deletes a recorded phase's result and every later one, so it runs again. Derived phases (`spec`, `approve`, `execute`) keep no record; a blocked spec unblocks as in "State" below.
- If the item has got further on another branch, `next` refuses and names that branch: run it there.
- `/speclane:status` shows every item on every local branch, one column per phase, waiting on you first, and writes an HTML copy to `${TMPDIR}/speclane-status.html`. `/speclane:status {item}` adds its lanes and specs. It reads what the inbox reads and changes nothing in the repo or git state. Snapshots go to the outbox only with a board configured (ADR-0005): then it appends `item.state` snapshots to the outbox under the git dir (`.git/speclane/`), as the inbox does, and makes no network call. Without a board, nothing is written.
- **Timeline and live progress** (`/speclane:status {item}`). The one-item view adds a timeline: each phase with its start and end, how long it took, how much of that was agent time and how much was waiting on you. Its lanes table gets a Progress column per spec (committed, with the time of its `Spec:` commit; in progress; left), read from the trailer commits on the item's branch and its `speclane/{item}/*` lane branches. While `/speclane:execute` runs, a run line shows how long it has run and each running lane's count (`lane A 1/3 · next SPEC-002`). It comes from execute's run marker, `${TMPDIR}/speclane-run/{item}.json` (`started` and `lanes`), which execute writes before each run or wave and removes after its bookkeeping commit; a marker over 6 hours old only says a run may still be active. `/speclane:execute` also shows the item's pipeline as the first section of its run in /workflows (`item_status.py {item} --pipeline-header`).
- **`≈`** marks a time that is an estimate or unknown: a phase still running, or a start or end the history doesn't show. On its own, `≈` means unknown, e.g. agent and waiting time for a phase with no `Started:` trailer.
- **`Started: <epoch>`** is a commit trailer on execute's bookkeeping commit, finalize's record and lead-mode `handoff-record` (`item_records.py … --started N`). It says when the agent run that commit closes began, so the timeline can split agent time from waiting. It's timing metadata only: nothing derives state from it, and without it the phase's split shows as `≈`.
- For an item whose README sets `type`, `/speclane:init {item}` fills the existing folder: it keeps the README frontmatter and anything already in the folder. Then `/speclane:finalize` commits its reports with a `phases/finalize.md` record. The verdict comes from the gate commands alone: `pass`, `fail`, or `unverified` when none are configured. `unverified` asks you in `questions.md`; answer `→ accept` for a manual pass. Reviewer and verifier findings are advisory and show on the report's Verdict line.
- Typed flows (`bug`, `chore`, `feature` …) and their phases are in `docs/work-item-flows/`. Their own phases (intake, diagnose, the spec drafter, decide, review, deploy) arrive over the next releases; until then `next` says which release brings them.

## Lead mode

Opt-in, per type (ADR-0006). After you accept an item's doc set, the lead (the session running `/speclane:next`) owns `spec`, and for a feature also `approve`. Projects that don't opt in see no change.

- **Opt in**: set `flows.<type>.lead: true` in `.claude/speclane.json`, for example `"flows": {"feature": {"lead": true}}` ([config](config.md)). Only types with leadable phases accept it: `feature` (spec and approve) and `refactor` (spec only). Anything else is a pre-flight error.
- **Accept the doc set** by writing the decide record yourself, with `--by human` and both acceptance keys (comma-separated; paths relative to the item folder, ADRs by id). `scripts/` here is the plugin's folder (`${CLAUDE_PLUGIN_ROOT}/scripts/` in a skill):

  ```bash
  python3 -I scripts/item_records.py write {workDir}/items/{item} decide --by human \
    files=docs/prd.md,docs/design.md,docs/plan.md,ADR-0012 \
    accepted_by=human accepted_files=docs/prd.md,docs/design.md,docs/plan.md,ADR-0012
  ```

  Every entry must resolve and every accepted ADR must be `Accepted`, or nothing is written. Lead mode needs full acceptance (every `files` entry in `accepted_files`) and exactly one accepted plan with a `## Specification Breakdown`. The lead never writes `accepted_by`.
- **An existing decide record** is written once. To add the acceptance keys to it, run `/speclane:next {item} --redo decide` and write it again. Redo deletes the decide record **and every later record** (review, finalize, …), so those phases run again.
- **A feature needs a review record.** Lead mode is off while `review` is waived for the item (config or README). Until the review phase is built, write its record by hand (`item_records.py write {workDir}/items/{item} review --by human report=…`).
- **Check it**: `python3 -I scripts/item_records.py lead-check {workDir}/items/{item}` exits 0 when lead mode is on, else names why. Changing README `type` or `waivers` after your acceptance turns it off.
- **What the lead does**: `/speclane:next {item}` runs `lead-check`, then follows `/speclane:init`'s `--lead` mode: it drafts from the accepted plan (keeping its spec ids and titles) and records each `speclane:handoff-check` round with `item_records.py handoff-record`, which commits `reports/handoff-check.md` with the drafts. For a feature it then approves each draft that traces to the plan and passed the check with `item_records.py approve --lead`, which sets `approved_by: lead`. A spec without `approved_by` was approved by you. `/speclane:next {item} --until finalize` loops these steps and stops before finalize, at any gate of yours, at a new board answer, or when the item touches an ask-tier ADR you haven't accepted, or one that changed since you accepted it.
- **The lead updates drafts only.** It may edit its own drafts, each round re-checked; after three rounds with blockers left, the item waits on you. It never edits a spec it approved or a draft waiting on you: a needed change comes to you as a `decision --tier ask` entry and an open question in `questions.md`. You set the spec back to `draft` by hand (removing `approved_by`), or put the change in a new spec or item.
- **The drafts prompt under `.claude/`.** The lead writes drafts, the README tables and `context/PLAN.md` with `Write`/`Edit`, so under the default `workDir` you see the same approval prompts as when you run init yourself, unless your session allows them.
- **Your hand approval covers the checked text.** When you approve a draft by hand (every refactor draft, or a feature draft held for you), you approve the version whose hash is on the `**Checked**:` line of `reports/handoff-check.md` (`git hash-object --no-filters <spec>`); check it matches before approving.
- **Commit your hand approvals.** A spec you approved that changes afterwards is a reconcile error ("SPEC-003 changed after you approved it"), whether the edit is committed or not, but only against a committed approval: an uncommitted one isn't protected. The baseline is the first committed version of your current approval; execute's own status moves (`committed`, `done`, `skipped`) don't reset it. To clear the error, revert the edit (recommended). To keep the edit, it needs a fresh approval: commit the spec at `draft`, then at `approved`, back to back, before running `/speclane:next`.
- **Unblocking a lead-approved spec**: set `status: approved`, `rounds: 0` and clear `blocked_reason` as usual (see "State"), and keep its `approved_by: lead` line. Removing it would turn it into your approval.
- **Decisions**: the lead logs each decision with `item_records.py decision {workDir}/items/{item} --tier fits|extends|ask --adr ADR-NNNN|none --text "…"`, one dated line in `{item}/decisions.md`, committed. `extends` and `--adr none` are flagged `[review]`; `ask` needs a Proposed ADR, is flagged `[yours]` and opens a question, so only that phase waits. `item_records.py decisions {workDir}/items/{item}` prints the "Decisions made" list that every PR body carries. Read it at merge.
- **The ask path**: for a `--tier ask` decision the lead writes a new Proposed ADR first. It numbers it one more than the highest `NNNN-*.md` in the repo's `docs/adr/` or under the item's `docs/`, copies the bundled `skills/init/adr-template.md` to `docs/adr/NNNN-<slug>.md` at the repo root, fills it in keeping `- **Status:** Proposed`, and runs `decision … --tier ask --adr ADR-NNNN`, which commits the ADR with the decision and the open question. If `decision` refuses, the lead deletes the file. It never edits an existing ADR. **You answer** by setting the ADR's status to `Accepted` or `Rejected`, then closing the question. Numbers are picked per branch, so two items on different branches can pick the same `NNNN`: check for a clash before merging, and renumber the later one.
- **Run `decision` (and every lead writer) from the session worktree**, on the item's branch. They refuse on a `speclane/` lane branch and when the item has got further on another branch.
- **What stays yours**: `/speclane:finalize` (its Sonnet pin applies only when you start it), merging (and pushing, PRs, deploy), anything under an ask-tier ADR (an ADR whose header says `- **Tier:** ask`), approving `refactor` specs, and the decide record itself.

## Board

Opt-in ([ADR-0005](adr/0005-board-is-a-view-and-an-answer-source.md)). With `board` set in `.claude/speclane.json`, speclane feeds an agent board through a local outbox and imports answers to open questions from it. Without it, nothing is written and no network call is made.

- **What is sent, and when.** `/speclane:next` and `/speclane:status` append an `item.state` snapshot per item and branch (unchanged ones are not appended again); every record `item_records.py` writes appends `item.phase.recorded`; imported answers append `question.answered`; lane events come through `scripts/outbox.py lane`. `scripts/board_ship.py` sends the outbox to the board's `POST /v1/ingest` at the end of `/speclane:next` (inbox and item), at the end of `/speclane:execute`, or by hand. It also sends `branch.gone` for a branch deleted locally and on `origin`. Shipping is non-fatal: on a failure everything stays queued for the next run.
- **Answers.** `/speclane:next {item}` imports board answers to the item's open questions (step §3b2) into `questions.md`, committed, then stops so you see them before any phase acts on them. Only a user who holds the post grant, in the question's current open thread, counts; a human gate (finalize's no-gate question, `decision --tier ask`) is never settled from the board.
- **Board side (you, as board owner).** Create a Cloudflare Access service token, map it to a person on the board (otherwise every request gets 403 `unmapped_principal`), and grant it `ingest` on `<repo>/` (for example `github.com/logdin/speclane/`).
- **Your environment (you).** Export three variables from your shell profile or a secrets manager, never in the repo or in `.claude/speclane.json`:
  - `SPECLANE_BOARD_URL`: the board origin you trust;
  - `SPECLANE_BOARD_CLIENT_ID` and `SPECLANE_BOARD_CLIENT_SECRET`: the service token.

  They are sent only when `SPECLANE_BOARD_URL` equals the origin of `board.url`. Without them, shipping and import say so in one line and skip; the outbox keeps filling.
- **The config key.** `"board": {"url": "https://<your board>", "redactAnswers": false}` ([config](config.md#board-default-unset)). `redactAnswers: true` keeps answer text out of `question.answered` events.
- **Items already in flight.** `python3 -I scripts/board_ship.py --backfill <item>` (`scripts/` is the plugin's folder) appends a current snapshot, the item's phase records and its board answers for every local branch that holds it, then ships. It can't rebuild `question.asked`, `lane.*` or `run.summary`.
- **Files.** Under the git common dir (`$(git rev-parse --git-common-dir)/speclane/`): `outbox.jsonl` (events not yet accepted), `outbox.rejected.jsonl` (events the board refused for good, with the reason), `outbox.state` (what was shipped, the last snapshot digests, the last run) and `outbox.lock`. They never enter the repo.
- **Rollback.** Remove `board` from `.claude/speclane.json`, or unset `SPECLANE_BOARD_URL`: every network call stops at once. To remove the code, `git revert -m 1 <merge commit>`; the files under `.git/speclane/` are inert without it and can be deleted.

## State

- **Authority**: the `Spec:` commit trailers in git. Spec frontmatter (`status`, `commits`, `converge`) is a cache that `/speclane:execute` reconciles forward and is its only writer. Workers write code and commits only.
- **Statuses**: `draft` → `approved` (you) → `committed` (a trailer commit exists) → `done` (converge pass, or `manual`). `blocked` (3 failed converge rounds, or the worker failed before committing) and `skipped` (behind a blocked spec) are set by the skill. `deferred` (parked on purpose, with a `deferred_reason`) is yours only, set with `item_records.py defer`; see "Deferring a spec".
- **Held**: a spec is held while any `depends_on` spec or earlier lane-mate is `blocked`, still `draft` or `deferred`, or is itself held (holding is transitive). Held specs never reach the workflow, not even `committed` ones.
- **Reconcile is forward-only**: it fills `commits` from exact `<slug>/SPEC-NNN` trailer values, moves `approved` → `committed`, returns `skipped` → `approved` once no longer held, and never touches `done`, `blocked` or `committed`.
- **Resume** is just re-running `/speclane:execute <slug>` after a crash, block or unblock.
- **Untestable is not a pass.** A converge of `untestable (n/m)` keeps the spec `committed`, runs no fix round, and skips lanes that depend on it. Either check the criterion yourself and set `status: done`, `converge: manual`, or rewrite it so it can be checked and re-run.
- **Unblock**: fix the cause, then set `status: approved`, `rounds: 0` and clear `blocked_reason`.
- **Single spec**: `/speclane:execute <slug> SPEC-NNN` runs one spec as a one-spec lane; it refuses unless every dependency and earlier lane-mate is `done`.
- **README**: the work-item README's Specifications Status column is rewritten from frontmatter after every run. Frontmatter stays the source.

### Deferring a spec

Park a spec you don't want built now (for example one waiting on work in another item), so the rest of the item can reach finalize. Deferring is yours: the lead never runs these commands. `scripts/` here is the plugin's folder:

```bash
python3 -I scripts/item_records.py defer {workDir}/items/{item} SPEC-NNN --by human --reason "why it is parked"
python3 -I scripts/item_records.py undefer {workDir}/items/{item} SPEC-NNN --by human
```

- **What `defer` does**: `status: deferred`, a one-line `deferred_reason` after it, any `approved_by` line removed (an undeferred spec needs approval again), the README Specifications row updated, both committed as `chore(items): {item} defer SPEC-NNN`. `undefer` sets `status: draft`, removes `deferred_reason`, updates the row and commits `chore(items): {item} undefer SPEC-NNN`.
- **Which specs can be deferred**: a `draft` or `approved` spec with no `Spec:` trailer commit on any branch (its code hasn't landed), while the item has no lane branch (`speclane/{item}/*`), on the branch where the item is furthest, and not in a type with a fixed spec shape (`bug`, `chore`). Anything else is refused with the reason, and nothing changes.
- **Don't defer while `/speclane:execute` runs on that tree.** Defer between runs.
- **Undefer is refused once finalize passed.** Put the work in a new spec or item instead.
- **Execute**: a deferred spec never runs. It holds its dependents and later lane-mates, as a draft does (the state script's `heldBy` names it), and counts as finished for lane order, so later lanes run their unheld specs. Pre-flight rejects a `deferred` status that `defer` didn't set (no reason, uncommitted, or set by another commit). A trailer commit on a deferred spec isn't recorded.
- **`item_state`**: `all-approved` and `all-done` pass deferred specs, but at least one spec must be `done`. Every spec deferred, or nothing left to run except specs held behind deferred ones, waits on you, and `why` names the deferred spec, its reason and the ways out (defer the held spec too, or undefer). An item whose only unfinished specs are deferred goes to finalize.
- **Finalize**: the gate passes a deferred spec without trailer commits and fails one with commits ("undefer it, approve it, then execute"). Deferred specs get no reviewers and no changed-file collection; the validation report lists them under `## Deferred specs`.
- **Migration**: the parallel-lanes item's parked outbox spec is deferred with
  `python3 -I scripts/item_records.py defer .claude/work/items/parallel-lanes SPEC-009 --by human --reason "outbox writer not built (ADR-0005)"`.
- **Rollback**: undefer every deferred spec first (`undefer … --by human`), then downgrade. An older speclane reads `deferred` as an unknown status and refuses the item.

## Lanes

A lane is the specs one worker implements in sequence, keeping its context. Lanes are named with single capital letters (`A`–`Z`). By default (`maxParallelLanes` unset or `1`) lanes run **serially**: every worker edits the session's working tree, so two lanes there at once would see each other's half-written files. With `maxParallelLanes` ≥ 2, independent lanes run in waves, each in its own worktree; see "Parallel runs". `/speclane:init` derives lanes from `depends_on`; pre-flight re-checks the rules:

1. Within a lane, specs are ordered so each `depends_on` comes first.
2. A lane depends on every lane holding a dependency of one of its specs.
3. A spec that another lane depends on is the **last** spec in its lane.
4. The lane graph is acyclic.
5. `worker: sonnet` only when every spec in the lane is mechanical.
6. Two lanes whose specs share a `## Files` path never run in the same wave (parallel runs only).

While `/speclane:execute` runs, `/workflows` shows two sections per lane, all created before the first agent starts, in the order the lanes will run (serial: dependency order, first ready lane in input order; a wave: its lanes in input order). `Lane A · implement · Config keys → Lane helper` holds the lane's worker; it is named by the titles of the specs the lane is running, cut at 60 characters, and is plain `Lane A · implement` when the specs have no titles. `Lane A · converge` holds its shared-suite (`suite:<lane>:<n>`, one per converge round), converge and fix agents. A lane that never runs (a dependency lane blocked) keeps its empty sections; a lane skipped up front for a missing dependency lane gets none. When the skill passes a pipeline header (the item's phases), it is the first section, cut at 80 characters. The run log has a line for each spec event: committed, converge pass or fail, fix committed, blocked, plus, when a converge round runs the shared suite, one line on it (green, red or unavailable, with why), a line when a stopped worker rules the shared run out, and one per grader result dropped because an earlier spec's fix moved HEAD or the lane stopped. A converge pass is not yet `done`: the skill decides that when it records the results.

## Parallel runs

Off by default. Set `maxParallelLanes` in `.claude/speclane.json` to 2 or more ([config](config.md#maxparallellanes)) to let `/speclane:execute` run independent lanes at the same time. What makes this safe where the serial explanation above says it isn't:

- **Separate worktrees.** Each lane gets its own git worktree under `.speclane/worktrees/<item>/<lane>` (the [`worktreeDir`](config.md#worktreedir) default) on a branch `speclane/<item>/<lane>`, so no worker sees another's half-written files. `commands.setup` runs once in each new worktree. The folder is added to `.git/info/exclude`; `speclane/` is a reserved branch namespace.
- **Merges between waves.** A wave holds lanes whose dependency lanes are already merged, at most `maxParallelLanes` of them, and never two lanes that share a `## Files` path (lane rule 6). After a wave, the skill merges each finished lane into the main tree's branch with a fast-forward or a `--no-ff` merge commit, never a rebase, removes its worktree, and only then plans the next wave from real state. `--dry-run` prints the planned waves.
- **A check after each real merge.** After a real merge commit (not a fast-forward, whose tree is what converge graded), the skill runs `commands.test` then `commands.analyze` on the whole project in the main tree. A lane is `done` only once converge passed, its branch merged, and this check passed or wasn't needed.

**Don't edit the main tree during a parallel run.** The skill snapshots the main tree before each wave and compares after it; a change no single lane's `## Files` accounts for stops every lane of the wave (`ambiguous`) and nothing merges. The paths are printed, never discarded.

**Don't commit on the main tree's branch during a wave either.** The snapshot also records the branch's HEAD. Before merging, the skill checks the commits made on that branch since then (leaving out its own merges): one that touches a path a lane of the wave owns (its specs' `## Files`, or a path its branch changed) stops every lane of the wave with `main-moved`, and nothing merges. A commit that lands between two merges stops the later lane. A rewound or rewritten branch (a reset, amend or rebase of the target) counts too. The message names each path, its lane and the commit. Commits made between runs, before the next run's snapshot, aren't checked.

### Stops

A stop ends the run after the current wave: no later wave starts. The stopped lane keeps its worktree and branch (except after a failed check, whose merge is already in HEAD), and its specs stay `committed` with `blocked_reason` set to the result. Each stop adds one open entry to the item's `questions.md`, `- [ ] Q<n>: Lane X stopped: <result>. Resolve it (see the run summary), tick this entry, then run /speclane:next <item>.`, so `/speclane:next` and the inbox show the item as waiting on you. The run summary prints the recovery for each:

| Result | Meaning | What to do |
|--------|---------|------------|
| `conflict` | The lane's branch doesn't merge cleanly (the merge was aborted) | `git merge --no-ff speclane/<item>/<lane>`, resolve, commit; or fix the lane in its worktree |
| `dirty-overlap` | Uncommitted main-tree changes touch the lane's files (no merge tried) | Commit or discard the listed paths |
| `wrong-branch` | The main tree left the branch the run merges into | `git switch <target>` |
| `check-failed` | The post-merge check failed; the merge is in HEAD | Fix forward, or undo with `git revert -m 1 <merge sha>`. The skill prints this command and never runs it |
| `ambiguous` | The main tree changed outside every worktree | Sort out the printed paths |
| `main-moved` | A commit on the main tree's branch during the wave touched a path the lane owns (nothing merged) | Look at the printed commit. If the lane's work still holds, tick the question and re-run: that accepts the lane as graded (the next run merges it first as a real merge commit and runs the post-merge check, but converge doesn't grade it again). Otherwise revert the outside commit, or fix the lane in its worktree, first |
| `setup-failed` | `commands.setup` failed in a new worktree | Fix the setup command or the checkout, then re-run |

Then tick the `questions.md` entry and re-run (`/speclane:next <item>`). The next run merges any finished, unmerged lane before its first wave.

### Recovery and rollback

- **Unmerged lane branches** are found from their `Spec:` trailers (`git log HEAD --branches='speclane/<item>/*'`). Merge one by hand with `git merge --no-ff speclane/<item>/<lane>`, or let the next run merge it.
- **Throw lane work away** with the lane helper's `lane prune <item> --force` (§9 of the execute skill): it deletes the item's lane worktrees and branches. Without `--force` it refuses any branch holding commits not in HEAD. With it, it names the specs whose recorded commits are lost; the next reconcile clears those shas and moves the specs back to `approved`, unless a rewritten copy of the commit (same patch-id or subject, same `Spec:` trailer) is still reachable.
- **Rewritten spec commits** (a rebase of a lane branch or of the item branch, or an amend) keep their specs' status: reconcile replaces each recorded sha with the commit it became, matched by patch-id or else by subject, and lists the pair in `rewritten`. Only a sha with no match, or whose old object `git gc` already pruned, sends its spec back to `approved`.
- **Undo a merged lane** with `git revert -m 1 <merge sha>` (it doesn't rewrite history), then re-run.
- **Rollback (turn parallel runs off)**: set `maxParallelLanes` to 1 (or remove it) only once no lane branch holds unmerged work: merge them (re-run with parallel on) or prune them first. Otherwise pre-flight refuses with `maxParallelLanes` at 1 and names the merge-or-prune commands (re-run with parallel lanes on, or `lane prune <item> --force`). After that, runs are serial in the main tree exactly as before.

## Workers

- One commit per spec: `git commit --only -F <msgfile> -- <paths>`, message file outside the repo, exactly one `Spec: <slug>/SPEC-NNN` trailer, `Refs: #N` when the README names an issue. Never `fixes`/`closes` in a spec commit.
- Never edit `{workDir}/items/`, except a path the spec's `## Files` lists explicitly (e.g. moving another item into `archive/`). Even then, never this item's spec frontmatter, README or `reports/`.
- On failure, stop and leave partial edits in place. The skill prints both recovery commands (commit, or `git restore --source=HEAD --staged --worktree -- <paths>`). Never use `git stash`: the stash is shared across worktrees and sessions.

## Merging spec branches

- Merge a work item's branch with `git merge --no-ff <branch>`. **Never squash or rebase-merge**: that rewrites or erases the per-spec commits and their `Spec:` trailers, which are the record of what's done.
- Spec commits reference the issue with `Refs: #N`. The closing keyword goes only in the `--no-ff` merge commit (or PR body), once the whole item is done:

```bash
git merge --no-ff <branch> -m "Merge <branch>: <work item title>, fixes #N"
```

## Model routing

Each agent's frontmatter owns its model. Dispatch without a `model` argument.

| Agent | Model | Why |
|-------|-------|-----|
| `speclane:handoff-check` | `claude-opus-4-6` (pinned; `graderModel` overrides) | Cross-model check of the planner's specs before approval (generator/verifier split) |
| `speclane:converge` | `claude-opus-4-6` (pinned; `graderModel` overrides), effort `high` | Grades each spec independently of the model that wrote it; up to `maxParallelGraders` (default 4) at once in a lane |
| `speclane:suite` | `claude-opus-4-6` (pinned; `graderModel` overrides), effort `low` | Runs the shared test/analyze commands once per converge round; the shell writes each log's `SPECLANE_EXIT` line, and graders read the logs themselves |
| finalize verifier (`highRisk` only) | `claude-opus-4-6`, set by the workflow (`graderModel` overrides) | Strict completeness pass |
| lane worker / fix worker | session model; `sonnet` on a sonnet lane | — |
| `/speclane:plan` skill | `opus`, effort `xhigh`, forked context (skill frontmatter) | Planning is the most consequential step; needs Opus access |
| `/speclane:finalize` skill | `sonnet` (skill frontmatter) | It orchestrates and writes reports; the reviewers and verifier do the judging |
| `/speclane:init`, `:execute`, `:review-plan` | session model | init plans in your main session on purpose |
| project reviewers | their own frontmatter | — |

The pin is deliberate and does not track "latest opus". If a run's journal ever shows converge on another model, pass `model: 'claude-opus-4-6'` in that `agent()` call in `workflows/execute.js` and record why in its header.

Plugin agents ignore `permissionMode`, `hooks` and `mcpServers` in their frontmatter. speclane's agents use none of them.

## Acceptance criteria that work

- Commands run in the session's shell: zsh on macOS, usually bash on Linux. Write POSIX-compatible commands, and on macOS remember BSD tools (`sed -i ''`, no GNU-only flags).
- **Greps**: `.claude/worktrees/` holds other sessions' untracked checkouts. Every recursive grep over `.` or `.claude` needs `--exclude-dir=worktrees`, or use `git grep` (tracked files only). `converge` marks a grep whose only extra hits are under worktrees `untestable`, not `fail`.
- Criteria must still hold after later lane-mates land: converge grades at the lane's final HEAD.

## Testing changes to speclane itself

- **Where tooling loads from**: Claude Code loads skills, agents and named workflows when a session starts, from the folder the session was **opened on** plus installed plugins. A session opened on a main checkout that works in `.claude/worktrees/<name>/` still runs the main checkout's tooling. To test a change live, install the plugin (or the branch's copy of it) and open a **new** session.
- **Offline**: `tests/run.sh` runs the stub workflow harness (scripted `agent()` replies) and the scratch-repo tests of every Python script embedded in the skills. Live runs have found bugs the stubs missed, so do both before a release.
