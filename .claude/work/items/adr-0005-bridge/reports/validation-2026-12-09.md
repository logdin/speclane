# Validation Report: adr-0005-bridge

**Date**: 2026-12-09
**Specs**: 13 done
**Verdict**: pass

## Summary

| Check | Status |
|-------|--------|
| Gate: `claude plugin validate .` | pass (warnings only: author/icon) |
| Gate: `tests/run.sh` | pass: static 22 OK, workflow 41 + 9 passed, scripts 314 OK, examples 4 PASS |
| Reviews | 1 group, 0 critical / 3 warning / 6 suggestion (score 85); the 3 warnings and 3 suggestions fixed before the gate |
| Cross-model verify | APPROVE, see [verify-2026-12-09.md](verify-2026-12-09.md) |
| Contract check | 40/40 events accepted by agent-board's own validators, see [contract-check.md](contract-check.md) |

The gate ran at cc00da0, after `origin/main` (0.4.0) was merged in (7e8f22e) and after the review follow-ups below.

## Specs

| Spec | Commits | Reviewer(s) |
|------|---------|-------------|
| SPEC-001 | 8bfd26e | general-purpose |
| SPEC-002 | d08d0d9 | general-purpose |
| SPEC-003 | b95d99a | general-purpose |
| SPEC-004 | cbc8dd2 | general-purpose |
| SPEC-005 | f6c0a07 | general-purpose |
| SPEC-006 | 809daa9 | general-purpose |
| SPEC-007 | ca0a9a3 | general-purpose |
| SPEC-008 | 72a0d30 | general-purpose |
| SPEC-009 | 4e07483 | general-purpose |
| SPEC-010 | e58d6e2 | general-purpose |
| SPEC-011 | 526601f | general-purpose |
| SPEC-012 | c0c54d8 | general-purpose |
| SPEC-013 | c2cf896 | general-purpose |

Review follow-ups, after the reviewers returned: c394d6e (`Spec: adr-0005-bridge/SPEC-008`), 5056e45
(`Spec: adr-0005-bridge/SPEC-009`), cc00da0 (docs, no trailer).

## Agent Reviews

### general-purpose: SPEC-001 to SPEC-013 (score 85)

Every acceptance criterion passes (202 targeted tests, static, workflow and validate runs). The two warnings on
criteria were SPEC-008 "running again sends nothing" and SPEC-009 "thread opened before the entry's date".

| Severity | Finding | Outcome |
|----------|---------|---------|
| warning | `board_ship.py` branch.gone left the `shipped` entry when the gone carried a held snapshot's newer tip, so a second branch.gone went out next run | fixed c394d6e, test `test_held_newer_snapshot_gone_once` |
| warning | `refs()` ignored git's exit code: a failed `for-each-ref` read as every branch deleted | fixed c394d6e: `None` = unknown, gone step skipped with one warning; test `test_unlisted_branches_are_not_gone` |
| warning | answer import compared a thread's UTC day with the local date in `questions.md` | fixed 5056e45: local day; test `Dates` |
| suggestion | origins that are not host/owner/name turn the board off with one warning | left: matches agent-board's repo rule; board change requested (ruling on >3-segment repos) |
| suggestion | item slugs outside `[a-z0-9-]` are skipped | left: the board's ITEM_RE; noted for the runbook |
| suggestion | `--backfill` aborts on a missing commit time | left: follow-up |
| suggestion | design §6.2 and Q13 stale | fixed cc00da0 |
| suggestion | runbook deferring example still says the writer isn't built | left: `static_test.py` pins that text as the historical migration example |
| suggestion | status skill `snapshot [{item}]` placeholder | fixed cc00da0 |

## Files Changed

- `.claude/work/items/parallel-lanes/specs/SPEC-009-lane-events.md`
- `CHANGELOG.md`
- `README.md`
- `docs/adr/0005-board-is-a-view-and-an-answer-source.md`
- `docs/config.md`
- `docs/runbook.md`
- `docs/work-item-flows/design.md`
- `schema/speclane.schema.json`
- `scripts/board_answers.py`
- `scripts/board_http.py`
- `scripts/board_ship.py`
- `scripts/item_records.py`
- `scripts/item_state.py`
- `scripts/outbox.py`
- `skills/execute/SKILL.md`
- `skills/next/SKILL.md`
- `skills/status/SKILL.md`
- `tests/scripts/fake_board.py`
- `tests/scripts/fixtures/board_answers.json`
- `tests/scripts/fixtures/board_events.json`
- `tests/scripts/test_board_answers.py`
- `tests/scripts/test_board_http.py`
- `tests/scripts/test_board_ship.py`
- `tests/scripts/test_item_records.py`
- `tests/scripts/test_item_state.py`
- `tests/scripts/test_outbox.py`
- `tests/static_test.py`

## Auto-fix Edits

None: no `commands.fix` or `commands.format` configured.

Finalize record: none (legacy item, no `type`).

## Independent PR check (after the PR was opened)

Verdict PASS (all 13 specs, 205 targeted tests). Its two warnings were fixed in the commit after 249cc0e, with tests:
a question longer than 300 characters could never be imported (snapshots cut the text the board matches against),
and a path or `file://` origin produced a repo id from a local path (now `local:`). Its suggestions (trailing-newline
regex, answer text that looks like a finalize question, lone surrogates, status with a path, an unreachable empty batch
loop) are left as follow-ups.
