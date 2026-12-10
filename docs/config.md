# Project config: `.claude/speclane.json`

speclane keeps everything project-specific in one file at the repo root: `.claude/speclane.json`. Every key is optional. With no file at all, the defaults below apply and the skills say so once.

Schema: [`schema/speclane.schema.json`](../schema/speclane.schema.json). For editor completion, add `"$schema": "https://raw.githubusercontent.com/logdin/speclane/main/schema/speclane.schema.json"` (or a path to a local copy). Use a tagged URL (`…/speclane/v0.1.0/schema/…`) to stay on one version. Examples: [`examples/`](../examples/).

## Who reads it

Workflow scripts can't read files, so the skills read the config and pass what's needed on:

| Reader | Keys | How |
|--------|------|-----|
| `/speclane:execute` state script and single-spec script | `workDir`, `commands`, `derivedFiles`, `contextFiles`, `mcpTools`, `maxParallelLanes`, `maxParallelGraders`, `worktreeDir` | Read from `<repo root>/.claude/speclane.json` and embedded in the workflow input as `settings`. The workflow puts them in worker, fix and converge prompts. `maxParallelLanes`, `maxParallelGraders` and `worktreeDir` are passed only when the file sets them |
| `/speclane:finalize` gate script | `reviewers.default`, `reviewers.aliases`, `highRisk` | Read by the script itself |
| `/speclane:execute` workflow, `/speclane:init`, `/speclane:finalize` | `graderModel` | Passed as `model` to converge, the hand-off check and the verifier |
| `/speclane:finalize` skill | `workDir`, `commands`, `contextFiles`, `mcpTools` | Read at the start (fix/format, gate, reviewer prompts, verifier brief) |
| `/speclane:init` | `workDir`, `contextFiles`, `commands`, `reviewers.routes`, `derivedFiles` | Read at the start; routes each spec's `agents.review` |
| `/speclane:plan`, `/speclane:review-plan` | `workDir`, `contextFiles`, `planReviewers`, `reviewers` | Read at the start |
| `scripts/item_state.py`, `scripts/item_records.py` (work-item flows; used by `/speclane:next`) | `workDir`, `flows`, `board` | Read by the scripts themselves |
| `scripts/outbox.py`, `scripts/board_ship.py`, `scripts/board_answers.py` (ADR-0005) | `board` | Read by the scripts themselves, from the current worktree only |

The scripts look for the file at `git rev-parse --show-toplevel`. Run the skills from the repo root (the normal case).

## Keys

### `workDir` (default `.claude/work`)

Holds `plans/`, `items/<slug>/` and `reviews/`. Every item path in the skills is `{workDir}/items/{item}`, and the workers' "never edit the item folder" rule uses it.

Claude Code treats files under `.claude/` as sensitive: a `Write`/`Edit` tool call there asks for approval every time, and a headless (`claude -p`) run refuses it. `/speclane:execute` writes all its state through its Python scripts and git (Bash), so it isn't affected. `/speclane:init`, `/speclane:plan`, `/speclane:review-plan` and `/speclane:finalize` (its `reports/`) write files with the `Write` tool, so expect approval prompts with the default `workDir`. To avoid them, set `workDir` to a folder outside `.claude/`, e.g. `docs/work`.

### `contextFiles` (default `[]`)

Files read before anything else: by the planner (`init`, `plan`), by every worker and fix worker, by `converge` and `handoff-check` when a criterion depends on a project rule, and by finalize reviewers. Keep the list short: each file costs every agent tokens.

### `commands` (default `{}`)

| Key | Used by | `{files}` |
|-----|---------|-----------|
| `test` | workers (spec TEST rows), `init` (Acceptance lines), finalize gate | changed/test paths; removed for the gate |
| `analyze` | workers, `init`, finalize gate | changed paths; removed for the gate |
| `fix` | workers, finalize step 3 | changed paths |
| `format` | workers, finalize step 3 | changed paths |
| `codegen` | workers only. `converge` is told never to run it | not used |
| `setup` | `/speclane:execute` parallel runs: once in each new lane worktree (see [`commands.setup`](#commandssetup)) | not used |
| `gate` | finalize serial gate: a list run in order. Default: `analyze` then `test` | not used |

A command is a string, `null`, or `{ "run": "...", "when": "..." }`. `when` is shown to workers as a condition ("only when a spec touches @freezed models"). With no gate commands, finalize records the gate as **not run**, never as a pass.

Commands run in the session's shell (zsh on macOS, usually bash on Linux). Keep them POSIX-compatible, and avoid GNU-only flags if anyone runs speclane on a Mac.

### `commands.setup` (default unset)

A command run once in each new lane worktree when a parallel run creates it (`maxParallelLanes` ≥ 2), with the worktree as its working directory: for example `pnpm install` or `uv sync`, whatever a fresh checkout needs before tests can run. A string or `{ "run": "...", "when": "..." }`, like the other commands. A marker in the worktree's git dir records that it finished; a reused worktree without the marker runs it again. A failed setup blocks that lane before its agents start. With lanes running one at a time it is never run. See [Parallel runs](runbook.md#parallel-runs).

### `maxParallelLanes` (default `1`)

How many lanes `/speclane:execute` may run at the same time. An integer, at least `1`. At `1` (or unset) lanes run one at a time in the session's working tree, exactly as before, and the dry-run output is unchanged. At `2` or more, independent lanes run in waves, each lane in its own git worktree under [`worktreeDir`](#worktreedir) on a branch `speclane/<item>/<lane>`; between waves the skill merges each finished lane and runs the project's checks. Lanes whose specs share a `## Files` path never run in the same wave. This key is the feature's switch: set it back to `1` to turn parallel runs off, after merging or pruning any lane branches a parallel run left behind. See [Parallel runs](runbook.md#parallel-runs).

### `maxParallelGraders` (default `4`)

How many `speclane:converge` graders `/speclane:execute` runs at the same time within one lane. An integer, at least `1`.

Before grading at a new HEAD (when converge starts, and after each fix round), the read-only `speclane:suite` agent runs `commands.test` and `commands.analyze` once. Commands containing `{files}` are left to the graders, and a `when` condition is honoured. Each command's output goes to a log under `<git common dir>/speclane/suite/` (inside the project, never tracked), ending with a `SPECLANE_EXIT=<n>` line that the shell writes. When every shared command passes, graders run in chunks of this size, in lane order, and read those logs instead of each re-running the suite. The first failure in lane order gets the fix round, exactly as before. When a shared command fails, the run is unusable (no result, a dirty tree, a command skipped by its condition, a log not named after this HEAD, or a HEAD that isn't the latest fix commit), or the lane's worker stopped mid-lane, graders run one at a time. Each command runs grouped (`( <command> )`), so a compound command is logged and judged as a whole. The shared run needs git 2.31 or later (`rev-parse --path-format`). Logs are kept per item, lane and HEAD and not cleaned up: remove `<git common dir>/speclane/suite/` whenever you like.

At `1`, converge grades one spec at a time with no shared run, exactly as before: the switch for a project whose targeted tests share on-disk state (a build folder, a dev database) and can't run side by side. With parallel lanes (`maxParallelLanes` ≥ 2), up to lanes × this many graders can run at once; the Workflow runtime runs at most 12 agents at a time. See [Model routing](runbook.md#model-routing).

### `worktreeDir` (default `.speclane/worktrees`)

Folder, relative to the repo root, that holds lane worktrees during a parallel run, as `<worktreeDir>/<item>/<lane>`. Used only when `maxParallelLanes` is `2` or more. The default sits inside the project (so the file tools need no extra folder permission) and outside `.claude/` (so worker edits don't ask for approval each time). speclane adds the folder to `.git/info/exclude`, so git never shows it.

> **Warning**: each lane worktree is a full checkout of the repo. Test runners and linters that don't honour `.gitignore` will find a second copy of every file there: exclude the folder in their config. Recursive greps need `--exclude-dir=.speclane` (or the folder you set), or use `git grep`.

See [Parallel runs](runbook.md#parallel-runs).

### `mcpTools` (default `[]`)

MCP tool names workers should prefer for fix/format/analyze/test when they're available, e.g. the Dart MCP server's `mcp__dart__analyze_files`. Plugin skills can't pre-approve project-specific MCP tools in `allowed-tools`, so expect a permission prompt the first time, or add them to your project's `.claude/settings.json` allow list.

### `derivedFiles` (default `[]`)

Generated files a spec's commit may include without listing them in `## Files`: e.g. `**/*.g.dart`, `**/*.freezed.dart`. Test files for the changed code are always derived. Entries are shown verbatim to workers and to `converge`'s out-of-scope check, so a short description ("barrel exports (index files that only re-export)") also works.

### `reviewers`

```json
"reviewers": {
  "default": "general-purpose",
  "routes": [
    { "paths": ["lib/core/billing/", "**/payments/**"], "agent": "payments-reviewer" },
    { "paths": ["lib/**/presentation/**"], "agent": "ux-reviewer" }
  ],
  "aliases": { "ux-specialist": "ux-reviewer" }
}
```

- `init` sets each spec's `agents.review` from the **first** route whose pattern matches one of the spec's `## Files` paths (several routes may match: then it may list several). No match → `default`.
- `finalize` groups specs by `agents.review` (resolved through `aliases`) and dispatches one reviewer per group.
- Domain reviewer agents stay in the project's own `.claude/agents/`. speclane routes to them by name only. If a named agent isn't available, finalize falls back to `general-purpose` for that group and says so.
- Never route to `speclane:converge` or `speclane:handoff-check`: they are workflow agents.

Path patterns (also used by `highRisk`): a plain path is a prefix (`src/core/` matches everything under it; `CLAUDE.md` matches that file). With `*` or `?`, it's a glob: `*` stays within one segment, `**` crosses segments (`lib/features/*/domain/**`).

### `highRisk` (default `[]`)

When any file the item changed matches, `/speclane:finalize` adds a strict cross-model completeness pass (a `general-purpose` verifier pinned to `claude-opus-4-6`) and writes `reports/verify-<date>.md`.

### `planReviewers`

```json
"planReviewers": [
  { "agent": "architecture-specialist", "always": true, "brief": "Review for: 1. Data flow ..." },
  { "agent": "payments-reviewer", "keywords": ["payment", "billing", "refund"], "brief": "..." }
]
```

`/speclane:review-plan` includes entries with `always: true`, plus any whose `keywords` the plan actually discusses. If no entry matches, the first entry runs. Without the key, two generic `general-purpose` reviewers run (architecture, code quality).

### `graderModel` (default: the agents' pinned `claude-opus-4-6`)

The model for `speclane:converge` (per-spec grading), `speclane:handoff-check` (spec checks before approval) and the finalize verifier. Unset, speclane passes no `model` and the agents' frontmatter pin applies.

The grader exists to be a **different model from the one that wrote the code**. Lane workers run on your session model (or Sonnet on a `sonnet` lane), so pick a grader that differs from it: one model grading its own output tends to share its blind spots. The skills warn once when the grader equals the session model, then carry on.

Set it when `claude-opus-4-6` isn't available to you or has been retired, or when your sessions run on another model, e.g. `"graderModel": "claude-opus-5-5"` for a project whose sessions run on Fable.

### `flows` (default `{}`)

Per work-item type settings for work-item flows ([design](work-item-flows/design.md), [ADR-0002](adr/0002-built-in-phases-configurable-flows.md)). Keys are the types the plugin defines in [`flows.json`](../flows.json) (ADR-0007): today `feature`, `bug`, `refactor`, `chore`, `spike`. The file is plugin data: a project can't add or change types or phases. Each type takes these settings here:

| Setting | Value | Effect |
|---|---|---|
| `waive` | phase → reason | The phase counts as passed for every item of the type. A waiver without a text reason, or for a phase the type's flow doesn't have, is an error. Items can add their own waivers in their README frontmatter; they add to these, and can't remove one. Waivers name whole phases for now. |
| `run` | `one-phase` or `until-waiting` | How much one `/speclane:next` call does. Default: `until-waiting` for `chore`, `one-phase` for the rest. |
| `lead` | `true` or `false` (default `false`) | Lead mode ([ADR-0006](adr/0006-lead-owns-delivery-after-doc-set-acceptance.md)): once you accept the doc set in the `decide` record, the lead owns the type's `leadable` phases in `flows.json`. Only types with a non-empty `leadable` list take it (today `feature` and `refactor`); on any other type, or with a value that isn't `true` or `false`, it is an error. |

```json
"flows": {
  "bug": { "waive": { "deploy": "library: nothing to deploy", "verify-deployed": "library" } }
}
```

`/speclane:next` and `/speclane:status` read this through `scripts/item_state.py`, which checks it on every run: an unknown type, setting, `run` value, waived phase or misplaced `lead` is an error. Items without a `type`, which includes every item `/speclane:init` creates today, follow the built-in `legacy` flow, and `flows` doesn't apply to them.

### `board` (default unset)

An optional agent board ([ADR-0005](adr/0005-board-is-a-view-and-an-answer-source.md)). Unset, speclane writes no outbox and makes no network call.

```json
"board": { "url": "https://agent-board.example.workers.dev", "redactAnswers": false }
```

| Field | Value | Effect |
|---|---|---|
| `url` | `https://host[:port]` (required) | The board's origin. `http://localhost` and `http://127.0.0.1`, with any port, are accepted for tests. No user info, path, query or fragment; a trailing `/` is stripped. |
| `redactAnswers` | `true` or `false` (default `false`) | When `true`, `question.answered` events carry no answer text, only the thread link. The question text in `item.state` snapshots is still sent. |

With `board` set, `/speclane:next`, `/speclane:status` and the record writers append events to an outbox under the git common dir (`.git/speclane/`), and `scripts/board_ship.py` sends them. `/speclane:next` also imports board answers to open questions.

**Credentials come only from the environment**, never from this file or a `.env` file:

- `SPECLANE_BOARD_URL`: the board origin you trust;
- `SPECLANE_BOARD_CLIENT_ID` and `SPECLANE_BOARD_CLIENT_SECRET`: the Cloudflare Access service token.

They are sent only when `SPECLANE_BOARD_URL` equals the origin of `board.url`. If it is missing or doesn't match, nothing is sent and nothing is imported: shipping and import say so in one line and skip, and the outbox keeps filling. That stops a branch's committed config from sending your token to another host.

An invalid `board` (a bad `url`, an unknown field) only disables the board, with one warning; the inbox, reconcile and the record writers keep working. Only a `board` that isn't an object at all is a config error.

## Not in the config

- **Worker models.** Lane workers use the session model, or Sonnet on a `sonnet` lane (a lane property in the work-item README).
- **Branch names.** Merge targets are your call; the runbook only requires `--no-ff`.
