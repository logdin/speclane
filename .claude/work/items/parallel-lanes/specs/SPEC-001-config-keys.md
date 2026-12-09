---
id: SPEC-001
title: Config keys maxParallelLanes, worktreeDir, commands.setup
priority: P0
lane: A
depends_on: []
status: done
commits: [208864a4e609c7355c90f68ada596227a55c48f1]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Parallel lanes are opt-in (plan Decision 1). This spec adds the three config keys and plumbs them into the workflow settings, and nothing else: no behaviour reads them yet. `maxParallelLanes` is the feature flag. `worktreeDir` places lane worktrees (plan Decision 3). `commands.setup` is run in each new worktree (plan Decision 9). The schema has `additionalProperties: false`, so a key missing from it fails validation. Both settings builders in `skills/execute/SKILL.md` (the state script, around line 73, and the single-spec script, around line 412) must emit the two top-level keys **only when the config sets them**, so a project without them gets byte-identical `--dry-run` output. `commands.setup` needs no plumbing: `commands` is already passed whole. `tests/check_examples.py` is a minimal stdlib validator that has no `integer` type or `minimum` yet.

**Related**: `schema/speclane.schema.json` (`graderModel`, `$defs/command`), `docs/config.md` (`### commands` table)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `schema/speclane.schema.json` | Add `maxParallelLanes`, `worktreeDir`; add `setup` under `commands` |
| MODIFY | `tests/check_examples.py` | Support `type: integer` (bool excluded) and `minimum` |
| MODIFY | `skills/execute/SKILL.md` | Both settings builders emit the new keys only when set |
| MODIFY | `docs/config.md` | Document the three keys, with the warnings from plan Decision 3, each linking to `runbook.md#parallel-runs` |
| MODIFY | `tests/scripts/test_scripts.py` | New cases below |
| TEST   | `tests/scripts/test_item_state.py` | Existing — breaks if the state script's output shape changes |

## Interfaces

```json
"maxParallelLanes": { "type": "integer", "minimum": 1, "default": 1 },
"worktreeDir":      { "type": "string", "minLength": 1, "default": ".speclane/worktrees" },
"commands": { "properties": { "setup": { "$ref": "#/$defs/command" } } }
```

`settings` (workflow args) gains `maxParallelLanes` and `worktreeDir` as keys present only when the config file has them; values are passed through unchanged.

## Acceptance

### Functional
- [ ] **Given** a config `{"maxParallelLanes": 0}` or `{"maxParallelLanes": 1.5}` or `{"maxParallelLanes": true}`, **When** it is checked with `tests/check_examples.py`'s `check()`, **Then** each produces at least one error; `{"maxParallelLanes": 2, "worktreeDir": "wt", "commands": {"setup": "pnpm install"}}` produces none.
- [ ] **Given** a repo with no `.claude/speclane.json`, **When** the state script runs, **Then** `input.settings` has no `maxParallelLanes` and no `worktreeDir` key, and its keys are exactly `workDir, contractFile, commands, derivedFiles, contextFiles, mcpTools, graderModel`.
- [ ] **Given** a config with `maxParallelLanes: 2` and `worktreeDir: "wt"`, **When** the state script and the single-spec script run, **Then** both outputs' `settings` carry `maxParallelLanes: 2` and `worktreeDir: "wt"`.
- [ ] **Given** `docs/config.md`, **Then** it has a section for each new key; the `worktreeDir` section says test runners and linters that don't honour `.gitignore` must exclude the folder and recursive greps need `--exclude-dir=.speclane`; each of the three sections links to `runbook.md#parallel-runs` (SPEC-008 writes that section; the link is expected to dangle until then).

### Tests
- [ ] `python3 -m unittest discover -s tests/scripts` exits 0
- [ ] `python3 tests/check_examples.py` exits 0

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
<!-- converge 2026-12-08, round 0 -->
- [x] PASS: Schema rejects maxParallelLanes of 0, 1.5, and true; accepts {maxParallelLanes:2, worktreeDir:"wt", commands:{setup:"pnpm install"}} with no errors (Verified by running check() directly: 0 -> 'below minimum 1', 1.5 -> 'expected integer', true -> 'expected integer', valid config -> []. Schema at schema/speclane.schema.json:222-227. Validator at tests/check_examples.py:22-25.)
- [x] PASS: Without .claude/speclane.json, state script's input.settings has no maxParallelLanes/worktreeDir and keys are exactly workDir, contractFile, commands, derivedFiles, contextFiles, mcpTools, graderModel (skills/execute/SKILL.md:76 conditionally adds keys only when in cfg. Test test_no_new_keys_without_config (tests/scripts/test_scripts.py:371-379) asserts exact key list and absence of both keys in single-spec output. All 142 tests pass.)
- [x] PASS: With maxParallelLanes:2 and worktreeDir:"wt" in config, both state and single-spec scripts carry those values in settings (skills/execute/SKILL.md:76 and :490 both use settings.update({k: cfg[k] for k in ('maxParallelLanes', 'worktreeDir') if k in cfg}). Test test_new_keys_passed_through_when_set (tests/scripts/test_scripts.py:381-388) asserts both outputs have (2, 'wt'). All 142 tests pass.)
- [x] PASS: docs/config.md has sections for maxParallelLanes, worktreeDir, commands.setup; worktreeDir warns about test runners/linters not honouring .gitignore and --exclude-dir=.speclane; all three link to runbook.md#parallel-runs (docs/config.md:55-65 (maxParallelLanes), :59-65 (worktreeDir with warning at line 63), :51-53 (commands.setup). Each section contains 'runbook.md#parallel-runs'. worktreeDir section contains '--exclude-dir=.speclane', '.gitignore', and 'Test runners and linters'.)
- [x] PASS: python3 -m unittest discover -s tests/scripts exits 0 (Ran 142 tests in 80.150s, OK, exit 0.)
- [x] PASS: python3 tests/check_examples.py exits 0 (PASS for all 4 examples (docs-only, mobile-app, python-service, web-monorepo), exit 0.)
- [x] PASS: python3 -m unittest tests/static_test.py exits 0 (Ran 10 tests in 0.043s, OK, exit 0.)
