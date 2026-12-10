# Hand-off check: adr-0005-bridge

**Date**: 2026-12-09 · **Agent**: speclane:handoff-check (pinned claude-opus-4-6)
**Summary**: Overall the specs are thorough and well-structured. One warning: SPEC-001 does not mention that changing load_item's open_questions format from strings to dicts would break finish() at item_state.py:935, where the existing code joins them. The acceptance criterion guards against regression, but the gap could cost a worker a debugging round. All other specs are clean or have only notes.

## Warnings
| Spec | Check | Detail | Ref |
|------|-------|--------|-----|
| SPEC-001 | standalone | `finish()` does `', '.join(it['open_questions'])`, which needs string elements. Changing `load_item`'s `open_questions` to dicts raises TypeError there; the "existing tests pass" criterion would catch it, but a note (keep `load_item`'s ids, or update `finish()`) saves a round. | scripts/item_state.py:935 |

Fixed after the check (at your request, 2026-12-09): SPEC-001 now says to keep `load_item`'s id list and add the rich entries under a new key.

## Notes
| Spec | Check | Detail | Ref |
|------|-------|--------|-----|
| SPEC-013 | standalone | Files lists `tests/static_test.py` ("Assertions below") but no criterion names the static-test assertions; the worker can infer them from the functional criteria. | specs/SPEC-013-docs.md:58 |
| SPEC-006 | interfaces-match-code | user-agent `speclane/<version>` in the spec vs `speclane-board-ship/<version>` in the plan (Decision 7.3); the spec is authoritative. | specs/SPEC-006-board-http-and-fake-board.md:51 |

**Clean**: SPEC-002, SPEC-003, SPEC-004, SPEC-005, SPEC-007, SPEC-008, SPEC-009, SPEC-010, SPEC-011, SPEC-012
