---
id: SPEC-013
title: Docs: ADR-0005 amendment, runbook, CHANGELOG, README, SPEC-009 prose
priority: P1
lane: A
depends_on: [SPEC-010, SPEC-011]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

Plan "Contract rulings", needs-decisions 1–5, Decision 11 and "Rollout".

**ADR-0005 amendment.** Add a dated `## Amendments` section at the end. Keep `Accepted`, and don't change any earlier text. It records:
1. **`at` and `tip_time`:** RFC 3339 with `Z` or an offset. speclane writes `at` in UTC with milliseconds and `Z`, and `tip_time` as `%cI`.
2. **`id`:** 64 lowercase hex (SHA-256), and the exact canonical JSON that is hashed.
3. **`branch`:** any valid git ref name, at most 255 UTF-8 bytes.
4. **`/v1/ingest`:** requires `content-type: application/json`. A request with neither `Origin` nor `Sec-Fetch-Site` passes.
5. **Question ids:** they match `[A-Za-z0-9._:-]{1,128}` (new ruling, approved 2026-12-09).
6. **Lock file:** the lock is `speclane/outbox.lock`.
7. **`branch.gone` id:** it includes `item`.
8. **Dirty snapshots:** `item.state` ids add `observed: at` when the item folder is dirty.
9. **Human gates:** never settled from the board.
10. **Credentials:** they need `SPECLANE_BOARD_URL` to match the configured origin, and redirects are never followed.

**Runbook "Board" section:**
- what is sent, and when;
- the board-side setup: a service token mapped to a person, with an `ingest` grant on `<repo>/`;
- the three environment variables, set by you and never in the repo or `.claude/speclane.json`;
- the config key;
- `--backfill`;
- where the outbox and rejected files live;
- the rollback (remove `board`, or `git revert -m 1`).

**CHANGELOG Unreleased.** An entry for the board bridge.

**README.** One line under features.

**parallel-lanes SPEC-009, prose only** (Decision 11). The "Blocked on" sentence becomes "Ready: the writer is `scripts/outbox.py` (`lane` CLI, ADR-0005 bridge)". The HTML comment in `## Files` becomes a `TEST` row for `tests/scripts/test_outbox.py`. The Interfaces block shows the `outbox.py lane` call. Frontmatter is unchanged (`status: draft`).

**Related**: `docs/adr/0005-board-is-a-view-and-an-answer-source.md`; `docs/runbook.md` ("Lead mode" section style); `.claude/work/items/parallel-lanes/specs/SPEC-009-lane-events.md`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `docs/adr/0005-board-is-a-view-and-an-answer-source.md` | `## Amendments` |
| MODIFY | `docs/runbook.md` | `## Board` section |
| MODIFY | `CHANGELOG.md` | Unreleased entry |
| MODIFY | `README.md` | One line |
| MODIFY | `.claude/work/items/parallel-lanes/specs/SPEC-009-lane-events.md` | Prose only |
| MODIFY | `tests/static_test.py` | Assertions below |

## Acceptance

### Functional
- [ ] `git diff origin/main -- docs/adr/0005-board-is-a-view-and-an-answer-source.md` only adds lines, all after the last line on `origin/main`. The added section contains `[A-Za-z0-9._:-]{1,128}`, `outbox.lock`, `255`, `application/json`, `Sec-Fetch-Site`, `observed`, `SPECLANE_BOARD_URL`, and `item` in the `branch.gone` id rule.
- [ ] `docs/runbook.md` has a `## Board` section naming `SPECLANE_BOARD_URL`, `SPECLANE_BOARD_CLIENT_ID`, `SPECLANE_BOARD_CLIENT_SECRET`, `--backfill`, `ingest` and `git revert -m 1`. It does not contain the string `.env`.
- [ ] `CHANGELOG.md`'s Unreleased section names `board_ship.py`, `board_answers.py` and `outbox.py`.
- [ ] `git diff origin/main -- .claude/work/items/parallel-lanes/specs/SPEC-009-lane-events.md` changes no line between the two `---` frontmatter markers. The body contains `outbox.py` and no longer contains `Blocked on`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
