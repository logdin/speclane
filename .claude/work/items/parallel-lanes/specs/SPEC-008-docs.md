---
id: SPEC-008
title: Docs, plugin description and CHANGELOG
priority: P1
lane: D
depends_on: [SPEC-007]
status: done
commits: [cb10247bf214f72e190b635cc08b3181c812fef7]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Several user-facing texts say lanes always run one at a time: `README.md` (lines ~5 and ~18), `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (description: "serial lanes"), and `docs/runbook.md` (lines ~14-15 and ~50, which also explains why lanes can't run in parallel). After SPEC-007 that is true only by default. This spec updates those texts, adds the runbook section for parallel runs that `docs/config.md` already links to (SPEC-001), and adds one entry under `## Unreleased` in `CHANGELOG.md`. 0.2.0 is released, so that heading doesn't exist yet: create `## Unreleased` directly above `## 0.2.0 (2026-12-08)`. It doesn't cut a release: versions, the release commit and `tests/static_test.py`'s version pin are a separate `release:` commit (the next minor after 0.2.0). Keep the serial explanation for the default, and say what makes parallel safe: separate worktrees, merges between waves, and a check after each real merge.

**Related**: `CHANGELOG.md` `## 0.2.0` entries (same style); plan Decisions 3, 7, 8, 10, 11

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `README.md` | Lanes paragraph and the `/speclane:execute` table row |
| MODIFY | `.claude-plugin/plugin.json` | `description`: no longer "serial lanes" (version unchanged) |
| MODIFY | `.claude-plugin/marketplace.json` | Plugin `description`: same wording as plugin.json (version unchanged) |
| MODIFY | `docs/runbook.md` | New `## Parallel runs` section: enabling, waves, stops and their questions, recovery (merge, prune, revert -m 1), rollback |
| MODIFY | `CHANGELOG.md` | New `## Unreleased` heading above `## 0.2.0`, with one entry |

## Acceptance

### Functional
- [ ] **Given** `README.md`, **Then** `git grep -n -i -e "one lane at a time" -e "run lanes serially" -- README.md` prints nothing, and README.md mentions `maxParallelLanes` in its lanes paragraph or its `/speclane:execute` row.
- [ ] **Given** the repo, **Then** `git grep -n -i "serial lanes" -- .claude-plugin/` prints nothing, and the plugin description in `plugin.json` (`description`) is identical to the one in `marketplace.json` (`plugins[0].description`). The marketplace's own root `description` is unchanged.
- [ ] **Given** `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`, **Then** both still have `"version": "0.2.0"` (the version is unchanged by this spec).
- [ ] **Given** `docs/runbook.md`, **Then** it has a heading exactly `## Parallel runs` (SPEC-001's `docs/config.md` links to `runbook.md#parallel-runs`), and that section names `maxParallelLanes`, `.speclane/worktrees`, the stop results (`conflict`, `dirty-overlap`, `wrong-branch`, failed check), the `questions.md` entry a stop adds, `lane prune <item> --force`, and `git revert -m 1`; and it says not to edit the main tree during a parallel run.
- [ ] **Given** `docs/runbook.md`, **Then** the rollback text says to set `maxParallelLanes` to 1 only once no lane branch holds unmerged work, and that pre-flight names the merge-or-prune commands otherwise.
- [ ] **Given** `CHANGELOG.md`, **Then** `## Unreleased` is the first `## ` heading and sits directly above `## 0.2.0 (2026-12-08)`, and the section between `## Unreleased` and `## 0.2.0` mentions `maxParallelLanes`, says the default (1) keeps today's behaviour, and notes that older pinned schema URLs reject the new keys (`additionalProperties: false`).

### Tests
- [ ] `bash tests/run.sh` prints `ALL PASS`

### Quality
- [ ] `claude plugin validate .` exits 0 and prints `Validation passed` (warnings allowed)

### Converge Checklist
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: README.md has no 'one lane at a time' or 'run lanes serially' and mentions maxParallelLanes in lanes paragraph and /speclane:execute row (git grep returns nothing; README.md:5 and README.md:18 both mention maxParallelLanes)
- [x] PASS: No 'serial lanes' in .claude-plugin/; plugin.json description matches marketplace plugins[0].description; marketplace root description unchanged (git grep returns nothing; python3 comparison shows Match: True; marketplace root description is 'The speclane plugin, served from its own repository.' unchanged from parent commit)
- [x] PASS: Both plugin.json and marketplace.json still have version 0.2.0 (.claude-plugin/plugin.json:2 version 0.2.0; .claude-plugin/marketplace.json:14 version 0.2.0)
- [x] PASS: Runbook has heading '## Parallel runs' and names maxParallelLanes, .speclane/worktrees, stop results (conflict, dirty-overlap, wrong-branch, check-failed), questions.md entry, lane prune --force, git revert -m 1, and says not to edit main tree (docs/runbook.md:63 (heading), :65 (maxParallelLanes), :67 (.speclane/worktrees), :79-84 (stop results table), :75 (questions.md entry), :91 (lane prune --force), :82,:92 (git revert -m 1), :71 (Don't edit the main tree))
- [x] PASS: Rollback text says set maxParallelLanes to 1 only once no lane branch holds unmerged work, and pre-flight names merge-or-prune commands otherwise (docs/runbook.md:93 'set maxParallelLanes to 1 (or remove it) only once no lane branch holds unmerged work ... Otherwise pre-flight refuses ... and names the merge-or-prune commands')
- [x] PASS: CHANGELOG: ## Unreleased is first ## heading, directly above ## 0.2.0 (2026-12-08), mentions maxParallelLanes, default (1) keeps today's behaviour, and notes older pinned schema URLs reject new keys (additionalProperties: false) (CHANGELOG.md:3 (## Unreleased first heading), :7 (## 0.2.0 next heading, no intervening ##), :5 mentions maxParallelLanes, 'The default (1) keeps today’s behaviour', 'a config pinned to an older schema URL rejects them (additionalProperties: false)')
- [x] PASS: bash tests/run.sh prints ALL PASS (tests/run.sh output ends with 'ALL PASS')
- [x] PASS: claude plugin validate . exits 0 and prints Validation passed (Output includes 'Validation passed with warnings' (warnings allowed per criterion))
