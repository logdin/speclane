# Contract check against agent-board (plan D12)

Date: 2026-12-09. agent-board origin/main 5e5aae2 (`src/` read only, not changed). Run with tsx on Node 26.

Every event was run through the board's own ingest checks, in ingest order: `hasShape`, `v === 1`, `hasValidForm`,
`isValidSnapshot` (tip_time ≤ now + 24 h), `renderFeedBody` ≤ 10,000 code points (and equal to the fixture's
`body_length` where given), the 1,000,000-byte per-event limit, and `openQuestionsOf` keeping every open question.

| Source | Events | Accepted |
|--------|--------|----------|
| `outbox.snapshot_events()` on this repo, every item on every local branch | 30 `item.state` | 30 |
| `outbox.event()` for `item.phase.recorded`, `lane.started`, `lane.merged`, `lane.conflict`, `branch.gone` | 5 | 5 |
| `lane.started` on a 255-byte multi-byte branch | 1 | 1 |
| `tests/scripts/fixtures/board_events.json` (golden fixtures) | 4 | 4 |
| **Total** | **40** | **40** |

Not covered: the grant check, dedupe and storage (they need the Durable Object's SQL; the fake board in
`tests/scripts/fake_board.py` covers the response handling) and Access JWT auth (no dev bypass, plan D12).
`wrangler dev` end to end was not practical for that reason.
