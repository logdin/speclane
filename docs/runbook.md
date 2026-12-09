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
- `/speclane:status` shows every item on every local branch, one column per phase, waiting on you first, and writes an HTML copy to `${TMPDIR}/speclane-status.html`. `/speclane:status {item}` adds its lanes and specs. It reads what the inbox reads and changes nothing.
- For an item whose README sets `type`, `/speclane:init {item}` fills the existing folder: it keeps the README frontmatter and anything already in the folder. Then `/speclane:finalize` commits its reports with a `phases/finalize.md` record. The verdict comes from the gate commands alone: `pass`, `fail`, or `unverified` when none are configured. `unverified` asks you in `questions.md`; answer `→ accept` for a manual pass. Reviewer and verifier findings are advisory and show on the report's Verdict line.
- Typed flows (`bug`, `chore`, `feature` …) and their phases are in `docs/work-item-flows/`. Their own phases (intake, diagnose, the spec drafter, decide, review, deploy) arrive over the next releases; until then `next` says which release brings them.

## State

- **Authority**: the `Spec:` commit trailers in git. Spec frontmatter (`status`, `commits`, `converge`) is a cache that `/speclane:execute` reconciles forward and is its only writer. Workers write code and commits only.
- **Statuses**: `draft` → `approved` (you) → `committed` (a trailer commit exists) → `done` (converge pass, or `manual`). `blocked` (3 failed converge rounds, or the worker failed before committing) and `skipped` (behind a blocked spec) are set by the skill.
- **Held**: a spec is held while any `depends_on` spec or earlier lane-mate is `blocked`, or is itself held (holding is transitive). Held specs never reach the workflow, not even `committed` ones.
- **Reconcile is forward-only**: it fills `commits` from exact `<slug>/SPEC-NNN` trailer values, moves `approved` → `committed`, returns `skipped` → `approved` once no longer held, and never touches `done`, `blocked` or `committed`.
- **Resume** is just re-running `/speclane:execute <slug>` after a crash, block or unblock.
- **Untestable is not a pass.** A converge of `untestable (n/m)` keeps the spec `committed`, runs no fix round, and skips lanes that depend on it. Either check the criterion yourself and set `status: done`, `converge: manual`, or rewrite it so it can be checked and re-run.
- **Unblock**: fix the cause, then set `status: approved`, `rounds: 0` and clear `blocked_reason`.
- **Single spec**: `/speclane:execute <slug> SPEC-NNN` runs one spec as a one-spec lane; it refuses unless every dependency and earlier lane-mate is `done`.
- **README**: the work-item README's Specifications Status column is rewritten from frontmatter after every run. Frontmatter stays the source.

## Lanes

A lane is the specs one worker implements in sequence, keeping its context. Lanes are named with single capital letters (`A`–`Z`). By default (`maxParallelLanes` unset or `1`) lanes run **serially**: every worker edits the session's working tree, so two lanes there at once would see each other's half-written files. With `maxParallelLanes` ≥ 2, independent lanes run in waves, each in its own worktree; see "Parallel runs". `/speclane:init` derives lanes from `depends_on`; pre-flight re-checks the rules:

1. Within a lane, specs are ordered so each `depends_on` comes first.
2. A lane depends on every lane holding a dependency of one of its specs.
3. A spec that another lane depends on is the **last** spec in its lane.
4. The lane graph is acyclic.
5. `worker: sonnet` only when every spec in the lane is mechanical.
6. Two lanes whose specs share a `## Files` path never run in the same wave (parallel runs only).

While `/speclane:execute` runs, `/workflows` shows one group per lane, named by the titles of the specs it is running (`Lane A · Config keys → Lane helper`, cut at 60 characters; plain `Lane A` when the specs have no titles), holding that lane's worker, converge and fix agents. The run log has a line for each spec event: committed, converge pass or fail, fix committed, blocked. A converge pass is not yet `done`: the skill decides that when it records the results.

## Parallel runs

Off by default. Set `maxParallelLanes` in `.claude/speclane.json` to 2 or more ([config](config.md#maxparallellanes)) to let `/speclane:execute` run independent lanes at the same time. What makes this safe where the serial explanation above says it isn't:

- **Separate worktrees.** Each lane gets its own git worktree under `.speclane/worktrees/<item>/<lane>` (the [`worktreeDir`](config.md#worktreedir) default) on a branch `speclane/<item>/<lane>`, so no worker sees another's half-written files. `commands.setup` runs once in each new worktree. The folder is added to `.git/info/exclude`; `speclane/` is a reserved branch namespace.
- **Merges between waves.** A wave holds lanes whose dependency lanes are already merged, at most `maxParallelLanes` of them, and never two lanes that share a `## Files` path (lane rule 6). After a wave, the skill merges each finished lane into the main tree's branch with a fast-forward or a `--no-ff` merge commit, never a rebase, removes its worktree, and only then plans the next wave from real state. `--dry-run` prints the planned waves.
- **A check after each real merge.** After a real merge commit (not a fast-forward, whose tree is what converge graded), the skill runs `commands.test` then `commands.analyze` on the whole project in the main tree. A lane is `done` only once converge passed, its branch merged, and this check passed or wasn't needed.

**Don't edit the main tree during a parallel run.** The skill snapshots the main tree before each wave and compares after it; a change no single lane's `## Files` accounts for stops every lane of the wave (`ambiguous`) and nothing merges. The paths are printed, never discarded.

### Stops

A stop ends the run after the current wave: no later wave starts. The stopped lane keeps its worktree and branch (except after a failed check, whose merge is already in HEAD), and its specs stay `committed` with `blocked_reason` set to the result. Each stop adds one open entry to the item's `questions.md`, `- [ ] Q<n>: Lane X stopped: <result>. Resolve it (see the run summary), tick this entry, then run /speclane:next <item>.`, so `/speclane:next` and the inbox show the item as waiting on you. The run summary prints the recovery for each:

| Result | Meaning | What to do |
|--------|---------|------------|
| `conflict` | The lane's branch doesn't merge cleanly (the merge was aborted) | `git merge --no-ff speclane/<item>/<lane>`, resolve, commit; or fix the lane in its worktree |
| `dirty-overlap` | Uncommitted main-tree changes touch the lane's files (no merge tried) | Commit or discard the listed paths |
| `wrong-branch` | The main tree left the branch the run merges into | `git switch <target>` |
| `check-failed` | The post-merge check failed; the merge is in HEAD | Fix forward, or undo with `git revert -m 1 <merge sha>`. The skill prints this command and never runs it |
| `ambiguous` | The main tree changed outside every worktree | Sort out the printed paths |
| `setup-failed` | `commands.setup` failed in a new worktree | Fix the setup command or the checkout, then re-run |

Then tick the `questions.md` entry and re-run (`/speclane:next <item>`). The next run merges any finished, unmerged lane before its first wave.

### Recovery and rollback

- **Unmerged lane branches** are found from their `Spec:` trailers (`git log HEAD --branches='speclane/<item>/*'`). Merge one by hand with `git merge --no-ff speclane/<item>/<lane>`, or let the next run merge it.
- **Throw lane work away** with the lane helper's `lane prune <item> --force` (§9 of the execute skill): it deletes the item's lane worktrees and branches. Without `--force` it refuses any branch holding commits not in HEAD. With it, it names the specs whose recorded commits are lost; the next reconcile clears those shas and moves the specs back to `approved`.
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
| `speclane:converge` | `claude-opus-4-6` (pinned; `graderModel` overrides), effort `high` | Grades each spec independently of the model that wrote it |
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
