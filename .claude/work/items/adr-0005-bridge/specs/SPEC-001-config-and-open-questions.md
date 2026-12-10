---
id: SPEC-001
title: board config passthrough and reconcile open_questions
priority: P0
lane: A
depends_on: []
status: done
commits: [8bfd26e8e83a5c3938d29b6865ccb0a59f7b01fc]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 adds a `board` key to `.claude/speclane.json`. Plan Decision 1 says `item_state.load_config` checks only that `board`, when present, is a JSON object. It passes `board` through as `cfg['board']`, so a typo in it never breaks the inbox, reconcile or a record writer. The strict reader comes in SPEC-002. Plan Decision 5 needs each item's open questions with their text, and reconcile doesn't expose them today: `load_item` keeps only ids (`scripts/item_state.py:717`), and `finish()` names them only in `why`. Add a read-only `open_questions` field to reconcile's output. This also documents the key: schema, `docs/config.md`, design §5.

**Related**: `scripts/item_state.py` `load_config` (`flows` checks are the pattern), `load_item`, `reconcile` (the `out = dict(...)` line and `out['board_answers'] = ...`); `tests/scripts/test_item_state.py` `Item`; `schema/speclane.schema.json` `properties.flows`; `docs/config.md` `### flows`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `board` passthrough; `open_questions` in `load_item` and reconcile output |
| MODIFY | `tests/scripts/test_item_state.py` | Cases below |
| MODIFY | `schema/speclane.schema.json` | `board` object |
| MODIFY | `docs/config.md` | `### board` section |
| MODIFY | `docs/work-item-flows/design.md` | §5 lists `board` and `board.redactAnswers` |
| TEST   | `tests/check_examples.py` | Examples still validate |

## Interfaces

```python
load_config(root) -> dict(workDir=..., flows=..., board=<dict or None>)
# board present and not a dict -> Error('board: must be an object with url (ADR-0005)')
# any dict passes unchanged here; url etc. are checked by outbox.board_config (SPEC-002)

reconcile(...)['open_questions'] -> [{"id": "Q3", "text": str, "phase": str | None, "date": str | None}]
# one per `- [ ] Qn: ...` entry of questions.md, in file order (same regex as today's ids)
# text: the entry after "Qn: ", with a trailing "(phase, date)" group removed, stripped
# phase/date: from that trailing "(phase, YYYY-MM-DD)" group when present, else None
```

The error row that `scan_tree` builds for an item (`dict(item=..., state='error', ...)`) doesn't need the key.

**Keep `load_item`'s existing `open_questions` as a list of id strings.** `finish()` (`scripts/item_state.py:935`) joins it into `why`. Put the richer entries under a new `load_item` key (for example `open_entries`), and have `reconcile` copy that into its output as `open_questions`.

Schema: `"board": {"type": "object", "properties": {"url": {"type": "string"}, "redactAnswers": {"type": "boolean"}}, "required": ["url"], "additionalProperties": false}`, with a description that cites ADR-0005 and says credentials come only from the environment (`SPECLANE_BOARD_URL`, `SPECLANE_BOARD_CLIENT_ID`, `SPECLANE_BOARD_CLIENT_SECRET`).

`docs/config.md` `### board` (default unset) covers:
- what each field does;
- that `redactAnswers` drops answer text from `question.answered` events, while question text in `item.state` is still sent;
- the three environment variables, and that a missing or mismatched `SPECLANE_BOARD_URL` means nothing is sent;
- that an invalid `board` only disables the board, with one warning.

## Acceptance

### Functional
- [ ] **Given** no `board` key, **Then** `load_config(root)['board']` is `None`, and every existing `test_item_state` case passes unchanged.
- [ ] **Given** `"board": {"url": "nonsense"}`, **Then** `item_state.py --inbox` exits 0. **Given** `"board": "x"`, **Then** `load_config` raises an Error whose text starts with `board:`.
- [ ] **Given** questions.md with `- [ ] Q2: Which region? (spec, 2026-12-07)`, `- [x] Q1: done → yes` and `  - [ ] Q5: plain` (indented, no group), **Then** `open_questions` is `[{"id":"Q2","text":"Which region?","phase":"spec","date":"2026-12-07"},{"id":"Q5","text":"plain","phase":null,"date":null}]`.
- [ ] `tests/check_examples.py` passes, and `docs/config.md` has a `### \`board\`` heading that names all three `SPECLANE_BOARD_` variables.
- [ ] Design §5 mentions `board` and `board.redactAnswers`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: No board key => load_config(root)['board'] is None, existing test_item_state cases pass unchanged (scripts/item_state.py:286-289 returns board=None when absent; tests/scripts/test_item_state.py:188-190 confirms; all 79 tests pass)
- [x] PASS: board: {url: nonsense} => --inbox exits 0; board: 'x' => load_config raises Error starting with 'board:' (scripts/item_state.py:287-288 only rejects non-dict; tests/scripts/test_item_state.py:192-203 covers both cases)
- [x] PASS: open_questions returns correct entries with text, phase, date from questions.md including indented and checked items (scripts/item_state.py:729-741 open_entries parses entries correctly; line 802 copies to reconcile output; tests/scripts/test_item_state.py:205-213 confirms exact expected output)
- [x] PASS: tests/check_examples.py passes, docs/config.md has ### `board` heading naming all three SPECLANE_BOARD_ variables (check_examples.py exits 0 (all 4 examples PASS); docs/config.md:137 has '### `board` (default unset)'; lines 154-155 name SPECLANE_BOARD_URL, SPECLANE_BOARD_CLIENT_ID, SPECLANE_BOARD_CLIENT_SECRET)
- [x] PASS: Design section 5 mentions board and board.redactAnswers (docs/work-item-flows/design.md:392 mentions both 'board' and 'board.redactAnswers' with full descriptions)
- [x] PASS: tests/run.sh exits 0 (All components verified independently: static_test.py 22 OK, workflow harness 50 passed, unittest discover 79 OK, check_examples.py 4 PASS)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only author/icon warnings), exit code 0)
