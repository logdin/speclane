---
name: init
description: Initialize a speclane work item from a plan file or feature name. Writes thin draft specs, forms lanes, and creates {workDir}/items/{slug}/ for you to review and approve before /speclane:execute.
argument-hint: [plan.md | feature-name]
disable-model-invocation: true
user-invocable: true
allowed-tools:
  - Read
  - Write
  - Edit
  - Glob
  - Grep
  - Bash
  - Agent
---

# Initialize Specification Work Item (speclane)

Generate specifications for: **$ARGUMENTS**

> **Runs in the main session, on purpose.** Breaking a plan into specs is the planner's most consequential call, so it uses the session's model and the context you've built with it. Do not add `context: fork` or `model:`.
>
> **Project config**: first `Read` `${CLAUDE_PROJECT_DIR}/.claude/speclane.json` (docs: `${CLAUDE_PLUGIN_ROOT}/docs/config.md`). Use:
> - `workDir` (default `.claude/work`); below, `{workDir}` means that value;
> - `contextFiles`: read each one now, before anything else (project patterns, rules, platform notes);
> - `commands`: the project's test / analyze commands, used in every spec's `## Acceptance`;
> - `reviewers`: routing for each spec's `agents.review` (step 3);
> - `derivedFiles`: generated files a commit may include (mention them in `## Files` comments, never list them as rows).
>
> If the file is missing, tell the user every default applies (no commands, `general-purpose` reviewer, `.claude/work`) and offer to draft one from the repo's build files (`package.json`, `pubspec.yaml`, `pyproject.toml`, `Makefile`, …) using `${CLAUDE_PLUGIN_ROOT}/examples/` as a model. Write it only after the user says yes.

Output is **drafts only**. Nothing here implements code, and nothing here sets `approved`. That's the user's call (step 6), except through `approve --lead` in lead mode (below).

## Input Modes

| Input | Mode |
|-------|------|
| A name with a folder `{workDir}/items/{name}/` that has a `README.md` | **Existing item** (see below): fill that folder, keep what's in it |
| `{item} --lead` on an existing item folder | **Lead mode** (see below): an existing item, drafted and approved by the lead |
| Path ending `.md`, starts with `@` or `{workDir}/plans/` | Plan file: extract structure, don't re-ask decided items |
| Anything else | Feature name: explore the codebase first; may ask questions |

### Existing item

An item folder can exist before init runs: you made it by hand, or (later) `/speclane:new` did, and `/speclane:next` sent you here to write its specs (design §6.4).

- **Specs already there** (`specs/` holds any `.md`): stop. Say the item already has specs: edit them, or remove `specs/` to draft them again. Change nothing.
- **Source**, the first that exists: `docs/design.md` or `context/PLAN.md` in the item → plan-file mode on that file. Otherwise feature-name mode, using the `ask` in `phases/intake.md`, else the README's title and text.
- **Slug**: the folder name. Never make a new folder.
- **Keep**: the README frontmatter (the block between the first two `---` lines) byte for byte, and `phases/`, `questions.md` and `docs/` untouched. Existing files in `reports/` stay as they are; step 5 adds `reports/handoff-check.md`. A README without frontmatter (a half-made legacy item) is accepted the same way.
- **README body**: add the template's sections below the frontmatter with `Edit`, never by rewriting the file with `Write`. Keep the existing title. Move any existing text into `## Overview`. `Issue:` comes from the frontmatter's `issue` when it's set. `Plan:` names the source file (`docs/design.md`, or `context/PLAN.md`), or "none" in feature-name mode; don't copy `docs/design.md` into `context/`.

Everything else (steps 3–6) runs as for a new item.

### Lead mode (`--lead`)

`/speclane:next` follows this skill with `{item} --lead` when the item's lead mode is on (ADR-0006). Only that form, `{item} --lead` on an existing item folder, enters lead mode; `--lead` with anything else is refused.

1. **Check first**: before anything else, run `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/item_records.py" lead-check "{workDir}/items/{item}"`. On exit 1, print its `why` and stop with nothing written.
2. **Source**: the accepted plan, the single plan in lead-check's `accepted` list, in plan-file mode. Keep its spec ids and titles exactly. The existing-item rules above apply otherwise.
3. **Rounds**: the lead may update its drafts in rounds. Each round ends with one `speclane:handoff-check` dispatch over all drafts (as in step 5). Save the agent's final JSON block to a temp file outside the repo and record it with `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/item_records.py" handoff-record "{workDir}/items/{item}" --json <file> --started <epoch>`, where `<epoch>` is the output of `date +%s` run just before that round's handoff-check `Agent` call (a `Started:` trailer, timing metadata only): it writes the report, rewrites its `**Checked**:` line and commits it with the drafts. Never write `reports/handoff-check.md` with `Write` or `Edit`. After three rounds that still have blockers, stop: the item is waiting on you. In lead mode only, this overrides step 5's "don't fix the specs yourself".
4. **Hands off**: the lead never changes a spec it approved, or a draft waiting on you. When one needs a change, log it as a `--tier ask` decision, which needs a new Proposed ADR:
   1. Pick `NNNN`: one more than the highest four-digit number of any `NNNN-*.md` in the repo's `docs/adr/` or anywhere under the item's `docs/`.
   2. Copy `${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md` to `docs/adr/NNNN-<slug>.md` at the repo root, creating the folder if it's missing. Fill it in, keeping `- **Status:** Proposed`.
   3. Run `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/item_records.py" decision "{workDir}/items/{item}" --tier ask --adr ADR-NNNN --text "<the change>"`. It commits the ADR with the decision and the question.
   4. Stop. If `decision` refuses, delete the ADR file you just wrote, print the refusal and stop.
   5. Never edit an existing ADR.

   You answer by setting the ADR's status to `Accepted` or `Rejected`.
5. **Step 6**: when `approve` is in lead-check's `leadable`, run `python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/item_records.py" approve --lead "{workDir}/items/{item}" <approvable drafts>` and print any refusals. Otherwise stop at drafts: you approve them.

Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself. Never run `item_records.py defer` or `undefer`: deferring a spec is yours.

## 1. Detect Mode & Load Context

**Plan file**: read the plan. Extract the feature name, decisions, spec breakdown, interfaces, and any lanes it suggests. Plan lanes are **advisory**: step 4 re-derives them by the rules.

**Feature name**: explore the codebase:
- `Glob` for similar features and the modules they live in
- `Grep` for related types, entities and functions
- Follow the conventions the `contextFiles` describe
- Gather: similar features, domain types, data-access and wiring patterns, worked examples a worker can copy

## 2. Create the Work Item

```
{workDir}/items/{slug}/
├── README.md        # from readme-template.md (issue:, plan:, lanes table, specs table)
├── context/
│   └── PLAN.md      # copy of the plan
├── specs/
│   └── SPEC-NNN-{name}.md
└── reports/         # handoff-check.md (step 5), deviations.md + validation (later)
```

Templates live next to this skill: `${CLAUDE_SKILL_DIR}/readme-template.md`, `${CLAUDE_SKILL_DIR}/spec-template.md`, `${CLAUDE_SKILL_DIR}/adr-template.md` (for a decision worth its own record).

Fill `Issue:` in the README if the plan or the user names an issue. Otherwise write "none filed"; spec commits then carry no `Refs:` line.

## 3. Generate Specs

Write each spec from `${CLAUDE_SKILL_DIR}/spec-template.md`. **Thin specs**: decisions, interfaces, acceptance. Never implementation code.

**Frontmatter** (every spec):

```yaml
status: draft        # always draft here
lane: {X}            # assigned in step 4
commits: []
converge: null
rounds: 0
blocked_reason: null
```

**Sections**:
- `## Files`: the worker's allowed paths.
- `## Interfaces`: signatures and data shapes only, in the project's language. Delete the section if the spec adds no API.
- `## Validation`: required for money, calculation or other domain logic with concrete expected outputs.
- `## Acceptance`: Given/When/Then plus runnable commands. Use the project's configured `commands.test` / `commands.analyze` (with `{files}` replaced by the spec's paths). Criteria must still hold after later lane-mates land, and commands must work in zsh with macOS (BSD) tools. Every recursive grep over `.` or `.claude` adds `--exclude-dir=worktrees`: `.claude/worktrees/` holds other sessions' checkouts, which would otherwise match (or use `git grep`, which only searches tracked files).

**Size check** (apply to every spec before step 4):

| Too big: split it | Too small: fold into a neighbour |
|---|---|
| Crosses layers, touches more than ~5 non-test files, or has more than ~6 functional criteria | Can't be checked on its own (a rename, a barrel export) |

Mechanical sweeps (comment-only or rename-only edits across many files) may exceed the file count; say why in the spec's Context.

One spec = one commit, so a spec should be something you'd want as a single commit in history.

**Review agent routing** (`agents.review`, chosen by the spec's `## Files` paths): walk `reviewers.routes` in `.claude/speclane.json` in order; the first route with a pattern matching any of the spec's paths gives the agent. A spec may list several reviewers when its files match several routes (`review: [a, b]`). With no match, use `reviewers.default` (default `general-purpose`). Resolve names through `reviewers.aliases`. Never route to `speclane:converge` or `speclane:handoff-check`: those are workflow agents, not reviewers.

**Layer breakdown** (feature-name mode): follow the project's layering from its `contextFiles`; otherwise order specs from the innermost types outward (domain types → storage/data access → wiring/state → UI or API surface).

## 4. Form Lanes

A lane is the specs **one worker implements in sequence**, keeping its context. Lanes run one at a time, in dependency order. Assign every spec a `lane:` and write the README lanes table. **Lane names are single capital letters** (`A`–`Z`): the scripts parse the lanes table by that pattern, so `api` or `L1` would make pre-flight fail.

**Rules** (all must hold; `/speclane:execute` pre-flight re-checks them):
1. Within a lane, specs are ordered so each spec's `depends_on` comes earlier in the lane or in another lane.
2. A lane depends on every other lane that holds a dependency of one of its specs.
3. **A spec that a spec in another lane depends on must be the LAST spec in its lane.** If it isn't, move the specs after it into a new lane.
4. **The lane graph must be acyclic.** If it has a cycle, split lanes (rule 3 usually does it) until it doesn't. Never write the README with a cycle in it.
5. Worker model is a lane property. Use `sonnet` only when every spec in the lane is mechanical (moves, renames, config); otherwise use `default`. If a lane mixes the two, split it.

**Rule 6 (advisory; pre-flight doesn't fail on it)**: lanes whose specs share a `## Files` path never run in the same wave. With `maxParallelLanes` ≥ 2 in `.claude/speclane.json`, `/speclane:execute` runs independent lanes at the same time, in waves, and a lane waits for the next wave when one of its `## Files` paths (compared after normalising, so `./src/x.py` and `src/x.py` are the same path) is already in a lane of the current wave. Two independent lanes that both touch one file therefore run one after the other anyway: if you want them in parallel, move the shared change into its own spec that both depend on, or merge the two lanes. Derived files (lockfiles, snapshots, generated code) aren't listed, so their collisions show up as merge conflicts between waves instead.

Prefer fewer, longer lanes for chains that touch the same area. Use separate lanes for independent work.

**Check before writing the README**. Run this, or an equivalent, and fix any output except the final `acyclic OK` line:

```bash
python3 -I - "{workDir}/items/{slug}" <<'EOF'
import re,glob,sys,os
d=sys.argv[1]; specs={}
for f in glob.glob(os.path.join(d,'specs','*.md')):
    t=open(f).read()
    i=re.search(r'^id: (\S+)',t,re.M).group(1); l=re.search(r'^lane: (\S+)',t,re.M).group(1)
    specs[i]=(l,re.findall(r'SPEC-\d+',re.search(r'^depends_on: (.*)$',t,re.M).group(1)))
lanes={}
for m in re.finditer(r'^\| ([A-Z]) \| (SPEC[^|]*)\|',open(os.path.join(d,'README.md')).read(),re.M):
    lanes[m.group(1)]=re.findall(r'SPEC-\d+',m.group(2))
ok=sorted(sum(lanes.values(),[]))==sorted(specs)
if not ok: print('README and spec files list different specs')
for s,(L,ds) in specs.items():
    if s not in lanes.get(L,[]): print('lane mismatch',s); ok=False
    for x in ds:
        xl=specs[x][0]
        if xl!=L and lanes[xl][-1]!=x: print('rule 3:',s,'depends on mid-lane',x); ok=False
        if xl==L and lanes[L].index(x)>lanes[L].index(s): print('rule 1: order',s,x); ok=False
g={L:{specs[x][0] for s in ss for x in specs[s][1] if specs[x][0]!=L} for L,ss in lanes.items()}
seen,st=set(),set()
def cyc(n):
    if n in st: return True
    if n in seen: return False
    seen.add(n); st.add(n); r=any(cyc(m) for m in g[n]); st.discard(n); return r
c=any(cyc(n) for n in g)
print('cycle' if c else 'acyclic', 'OK' if ok and not c else 'FAIL')
EOF
```

## 5. Hand-off Check

Dispatch the read-only `speclane:handoff-check` agent **once**, synchronously. It checks, on a model different from yours, whether each draft stands on its own. **When the config sets `graderModel`, always pass it as `model`**, even if it's the model you are running on: the config is the user's choice, so never swap it for the pin yourself. In that case add one line to the step 6 summary: "Warning: graderModel equals the planner's model, so the hand-off check isn't cross-model." When `graderModel` is unset, pass no `model` (the agent's pin `claude-opus-4-6` applies).

```
Agent({
  subagent_type: "speclane:handoff-check",       // no model arg: its frontmatter pin (claude-opus-4-6) applies
  model: "{graderModel}",                       // ONLY when .claude/speclane.json sets graderModel; otherwise omit this line
  description: "Hand-off check {slug}",
  prompt: "Work item: {workDir}/items/{slug}/. Spec template: ${CLAUDE_SKILL_DIR}/spec-template.md. Project context files: {contextFiles, comma-separated, or none}. Project commands: {commands from .claude/speclane.json, or none}. Run the five checks on every spec with status: draft and return your JSON block."
})
```

Parse the final fenced `json` block (`summary`, `findings[]`, `clean[]`) and write `reports/handoff-check.md`:

```markdown
# Hand-off check: {slug}

**Date**: {date} · **Agent**: speclane:handoff-check ({model reported in the transcript})
**Summary**: {summary}

## Blockers
| Spec | Check | Detail | Ref |
|------|-------|--------|-----|

## Warnings
| Spec | Check | Detail | Ref |

## Notes
| Spec | Check | Detail | Ref |

**Clean**: {clean, comma-separated}
```

Omit empty tables. Don't fix the specs yourself here: report the findings in the summary (step 6) and let the user decide. If they ask, edit the specs, then re-run this step. It's one dispatch per request, never an automatic loop.

If the agent returns no parsable JSON block, write the report with its raw final message under `## Unparsed output`, and say so in the summary.

## 6. Summary

```markdown
## Work Item Created (drafts)

**Source**: {plan path OR "Feature: {name}"}
**Path**: {workDir}/items/{slug}/
**Issue**: #{N} | none filed
**Specs**: {N} drafts in {L} lanes

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-002 | default | — |

| Spec | Title | Lane | Depends On |
|------|-------|------|------------|
| SPEC-001 | {Title} | A | — |

Hand-off check: {N blockers, M warnings, P notes; see reports/handoff-check.md}
{list each blocker in one line: spec, check, detail}

### Next Steps
1. Review the specs (and `reports/handoff-check.md`). Edit anything you'd change. This is the cheapest place to change course.
2. **Approve** by setting `status: approved` in each spec you accept (or ask Claude to). Only approved specs run.
3. `/speclane:execute {slug} --dry-run` to see the run order, then `/speclane:execute {slug}`. For an item whose README sets `type`, run `/speclane:next {slug}` instead: it runs execute and tracks the item's later phases.
```
