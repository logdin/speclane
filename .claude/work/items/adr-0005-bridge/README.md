# ADR-0005 bridge: outbox, shipper, answer import

> **Slug**: `adr-0005-bridge`
> **Plan**: `.claude/work/plans/adr-0005-bridge.md` (copied to `context/PLAN.md`)
> **Issue**: none filed
> **Created**: 2026-12-09

---

## Overview

Builds the speclane side of ADR-0005. With `board` set in `.claude/speclane.json`, speclane appends v1 events to a local outbox under the git common dir: `item.state` snapshots from `/speclane:next` and `/speclane:status`, `item.phase.recorded` from `item_records.py`, and lane events through a CLI that parallel-lanes SPEC-009 will call. `board_ship.py` ships them to the board's `/v1/ingest` within its limits. `board_answers.py` imports answers to open questions from `/v1/answers` under strict trust checks. Without `board`, nothing is written and no network call is made. The ADR-0005 amendment records the contract rulings.

## Design Decisions

| Decision | Choice | Rationale |
|----------|--------|-----------|
| Config and credentials | `board: {url, redactAnswers}`. Credentials from the environment only, sent only when `SPECLANE_BOARD_URL` matches the configured origin (plan D1) | A branch's committed config can't redirect your token |
| Writer | `scripts/outbox.py` owns every outbox file. Lock on `speclane/outbox.lock`, best effort (plan D2, D3) | One protocol; compaction by rename stays safe |
| Ids | SHA-256 of canonical JSON. `item.state` adds `observed` when dirty; `branch.gone` includes `item` (plan D4, D8) | Clones agree; no same-tip or cross-item collisions |
| Question ids | Must match `[A-Za-z0-9._:-]{1,128}` (plan D9, new ruling) | Closes the Slack copy-paste injection class |
| Shipper | ≤400 events / 900 KB per batch; retry table; remove by id; forward-only `shipped`; `branch.gone` (plan D7) | Under the board's 500 / 1 MB; resumable by idempotency |
| Answer import | Open, fresh, matching thread; granted user; never for human gates; sanitised; the pass stops after an import (plan D10) | ADR-0005 trust boundary; review criticals 1 and 2 |
| Tests | Fake board in CI, plus a one-off contract run against agent-board's own validators (plan D12) | `wrangler dev` needs Access JWTs; no dev bypass |

---

## Lanes

<!-- A lane is the specs one worker implements in sequence, keeping its context.
     Lanes run one at a time, in dependency order. Rules (/speclane:init enforces them; pre-flight re-checks):
       1. Specs within a lane are ordered so their depends_on are satisfied.
       2. A lane depends on every lane that holds a dependency of one of its specs.
       3. A spec that another lane depends on must be the LAST spec in its lane.
       4. The lane graph must be acyclic. Split lanes until it is.
       5. Worker = sonnet only when every spec in the lane is mechanical; otherwise default. -->

| Lane | Specs (in order) | Worker | Depends on lanes |
|------|------------------|--------|------------------|
| A | SPEC-001, SPEC-002, SPEC-003, SPEC-004, SPEC-005, SPEC-006, SPEC-007, SPEC-008, SPEC-009, SPEC-010, SPEC-011, SPEC-012, SPEC-013 | default | — |

## Specifications

<!-- Status here is a summary of each spec's frontmatter, which is reconciled from `Spec:` trailers in git. -->

| ID | Title | Lane | Depends on | Status |
|----|-------|------|------------|--------|
| [SPEC-001](specs/SPEC-001-config-and-open-questions.md) | board config passthrough and reconcile open_questions | A | — | approved |
| [SPEC-002](specs/SPEC-002-outbox-core.md) | outbox.py core: config, files and lock, envelope, ids, lane CLI | A | SPEC-001 | approved |
| [SPEC-003](specs/SPEC-003-snapshot-builder.md) | item.state snapshot builder and outbox.py snapshot | A | SPEC-002 | approved |
| [SPEC-004](specs/SPEC-004-snapshot-wiring.md) | Snapshot steps in /speclane:status and /speclane:next | A | SPEC-003 | approved |
| [SPEC-005](specs/SPEC-005-phase-recorded-event.md) | item.phase.recorded from item_records.write() | A | SPEC-002 | approved |
| [SPEC-006](specs/SPEC-006-board-http-and-fake-board.md) | board_http.py, fake board and golden event fixtures | A | SPEC-002 | approved |
| [SPEC-007](specs/SPEC-007-board-ship-core.md) | board_ship.py core: batches, response handling, failures | A | SPEC-003, SPEC-006 | approved |
| [SPEC-008](specs/SPEC-008-branch-gone.md) | branch.gone and the forward-only shipped record | A | SPEC-007 | approved |
| [SPEC-009](specs/SPEC-009-answer-import.md) | board_answers.py: import answers to open questions | A | SPEC-001, SPEC-006 | approved |
| [SPEC-010](specs/SPEC-010-next-wiring.md) | /speclane:next: import step, ship at the end, loop text | A | SPEC-004, SPEC-008, SPEC-009 | approved |
| [SPEC-011](specs/SPEC-011-execute-ship-step.md) | /speclane:execute: one non-fatal ship step at the end | A | SPEC-007 | approved |
| [SPEC-012](specs/SPEC-012-backfill.md) | board_ship.py --backfill <item> | A | SPEC-005, SPEC-008, SPEC-009 | approved |
| [SPEC-013](specs/SPEC-013-docs.md) | Docs: ADR-0005 amendment, runbook, CHANGELOG, README, SPEC-009 prose | A | SPEC-010, SPEC-011 | approved |

---

## Reports

| File | Written by |
|------|-----------|
| `reports/handoff-check.md` | /speclane:init (speclane:handoff-check findings, before approval) |
| `reports/deviations.md` | lane workers, whenever they depart from a spec |
| `reports/validation-{date}.md` | /speclane:finalize |
