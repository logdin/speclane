---
id: SPEC-009
title: Emit lane events to the outbox (ADR-0005)
priority: P2
lane: E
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

**Ready: the writer is `scripts/outbox.py` (`lane` CLI, ADR-0005 bridge).** ADR-0005 (`docs/adr/0005-board-is-a-view-and-an-answer-source.md`) was accepted on 2026-12-08. This spec stays `draft` until you approve it. Under decision 2, `/speclane:execute` writes lane events once parallel lanes ship. Under decision 3, the v1 feed types include `lane.started`, `lane.merged` and `lane.conflict`, with an `id` built from the lane and a sha. The lane helper (SPEC-002) does the create and the merge, so it emits the events, through the ADR's writer and never by writing the file itself. The writer owns the outbox path (`$(git rev-parse --git-common-dir)/speclane/outbox.jsonl`), the exclusive `flock` per append, the `board` gate, and the best-effort rule (one warning, never a failed run). Execute writes no `item.state` snapshots: `/speclane:next` and `/speclane:status` do. Running `board_ship.py` after execute belongs to the outbox work, not here.

**Related**: ADR-0005 decisions 2–4; the lane helper in `skills/execute/SKILL.md` (SPEC-002)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/execute/SKILL.md` | Lane helper: emit the three events through the outbox writer |
| MODIFY | `tests/scripts/test_lanes.py` | Event cases |
| TEST   | `tests/scripts/test_outbox.py` | The writer: `scripts/outbox.py` (`lane` CLI) |

## Interfaces

```json
{"v": 1, "id": "<sha256 hex>", "at": "<UTC ISO-8601>", "repo": "<normalised origin>", "branch": "<merge target, never the lane branch>",
 "item": "<item>", "type": "lane.started|lane.merged|lane.conflict",
 "data": {"lane": "B", "lane_branch": "speclane/<item>/B", "sha": "<lane tip, or merge sha / new HEAD for lane.merged>", "result": "ff|merge"}}
```

The helper calls the writer once per event, from the main tree on the merge target (best effort: it always exits 0 and prints `{"appended": N}` or `{"appended": 0, "skipped": "<why>"}`):

```bash
python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/outbox.py" lane started|merged|conflict --item <item> --lane B --lane-branch speclane/<item>/B --sha <sha> [--result ff|merge]
```

- `lane.started` at `lane create`; `lane.merged` on `ff` or `merge` (`data.result`); `lane.conflict` on `conflict` only. `dirty-overlap`, `wrong-branch` and failed checks emit no lane event: the board sees them through the next `item.state` snapshot's open questions.
- `id` = SHA-256 of `repo`, `branch`, `item`, `type`, `lane` and `data.sha`, per ADR-0005 decision 3.

## Acceptance

### Functional
- [ ] **Given** no `board` in `.claude/speclane.json`, **When** a wave runs create, merge and a conflict, **Then** no `outbox.jsonl` exists under the git common dir.
- [ ] **Given** `board` set, **When** a two-lane wave runs where lane A fast-forwards and lane B conflicts, **Then** the outbox holds two `lane.started`, one `lane.merged` (lane A, `result: "ff"`) and one `lane.conflict` (lane B), each with `branch` equal to the merge target.
- [ ] **Given** the same lane B re-merged at the same tip, **Then** the new `lane.conflict` line has the same `id` as the first; a lane that already merged (`create` returns `merged: true`) emits no second `lane.merged`.
- [ ] **Given** an outbox that can't be written (its folder is a file), **Then** the helper prints one warning on stderr, and `create` and `merge` still return `ok`.
- [ ] **Given** `maxParallelLanes` unset, **Then** a serial run writes no lane events.

### Tests
- [ ] `python3 -m unittest discover -s tests/scripts` exits 0

### Quality
- [ ] `python3 -m unittest tests/static_test.py` exits 0

### Converge Checklist
