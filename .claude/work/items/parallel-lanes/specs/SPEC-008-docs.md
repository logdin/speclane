---
id: SPEC-008
title: Docs, plugin description and CHANGELOG
priority: P1
lane: D
depends_on: [SPEC-007]
status: draft
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Several user-facing texts say lanes always run one at a time: `README.md` (lines ~5 and ~18), `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (description: "serial lanes"), and `docs/runbook.md` (lines ~14-15 and ~50, which also explains why lanes can't run in parallel). After SPEC-007 that is true only by default. This spec updates those texts, adds a runbook section for parallel runs, and adds one `## Unreleased` entry to `CHANGELOG.md`. It doesn't cut a release: versions, the release commit and `tests/static_test.py`'s version pin are a separate `release:` commit, in the first minor after flows' 0.2.0. Keep the serial explanation for the default, and say what makes parallel safe: separate worktrees, merges between waves, and a check after each real merge.

**Related**: `CHANGELOG.md` `## Unreleased` (existing flows entries, same style); plan Decisions 3, 7, 8, 10, 11

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `README.md` | Lanes paragraph and the `/speclane:execute` table row |
| MODIFY | `.claude-plugin/plugin.json` | `description`: no longer "serial lanes" (version unchanged) |
| MODIFY | `.claude-plugin/marketplace.json` | Plugin `description`: same wording as plugin.json (version unchanged) |
| MODIFY | `docs/runbook.md` | Parallel runs: enabling, waves, stops and their questions, recovery (merge, prune, revert -m 1), rollback |
| MODIFY | `docs/config.md` | Cross-links from the three keys to the runbook section |
| MODIFY | `CHANGELOG.md` | One entry under `## Unreleased` |

## Acceptance

### Functional
- [ ] **Given** the repo, **Then** `git grep -n -i "serial lanes" -- README.md .claude-plugin/` prints nothing, and both descriptions in `.claude-plugin/` are identical to each other.
- [ ] **Given** `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, **Then** both still have `"version": "0.1.4"`.
- [ ] **Given** `docs/runbook.md`, **Then** it has a parallel-runs section naming `maxParallelLanes`, `.speclane/worktrees`, the stop results (`conflict`, `dirty-overlap`, `wrong-branch`, failed check), the `questions.md` entry a stop adds, `lane prune <item> --force`, and `git revert -m 1`; and it says not to edit the main tree during a parallel run.
- [ ] **Given** `docs/runbook.md`, **Then** the rollback text says to set `maxParallelLanes` to 1 only once no lane branch holds unmerged work, and that pre-flight names the merge-or-prune commands otherwise.
- [ ] **Given** `CHANGELOG.md`, **Then** the section between `## Unreleased` and the next `## ` heading mentions `maxParallelLanes`, says the default (1) keeps today's behaviour, and notes that older pinned schema URLs reject the new keys (`additionalProperties: false`).

### Tests
- [ ] `bash tests/run.sh` prints `ALL PASS`

### Quality
- [ ] `python3 -c "import json; json.load(open('.claude-plugin/plugin.json')); json.load(open('.claude-plugin/marketplace.json'))"` exits 0

### Converge Checklist
