---
id: SPEC-003
title: "Status view: text timeline, HTML strip, --pipeline-header"
priority: P0
lane: A
depends_on: [SPEC-001]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`/speclane:status <item>` is the main view (plan Decision 1). It renders `item_state.timeline()` (SPEC-001) for the **winning copy** of the item, the row `pick()` returns, by reading that row's branch (`refs/heads/<branch>`) from the repo root. It never reads through a temporary worktree.

All glyphs and wording live in `scripts/item_status.py`. `item_state` returns data only. A new `--pipeline-header` mode prints the one-line pipeline that execute puts at the top of its `/workflows` run (SPEC-005, SPEC-006). The status skill stays read-only (`Read`, `Bash`).

**Related**: `scripts/item_status.py` `render_md()` (around line 116), `render_html()` (around line 213), the fixed `CELL_CLASS`, `STATE_CLASS` and `SHORT` tables, and `LEGEND`.

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_status.py` | Timeline block (markdown and HTML), `TIMELINE_CLASS`, `≈` in LEGEND, `--pipeline-header` |
| MODIFY | `tests/scripts/test_item_status.py` | New tests |

## Interfaces

```text
item_status.py <item>                     # markdown gains a "### Timeline" block after the lanes table; the HTML gains a pipeline strip
item_status.py <item> --pipeline-header   # prints exactly one line (≤ 80 characters) and nothing else; exit 0
                                          # an empty line when the timeline is {"error": …}
Glyphs:     ✓ done   ▶ current   · pending   ~ waived   - dropped   ≈ estimate or unknown
Durations:  < 1 h "25m"   < 24 h "1h15m"   otherwise "2d3h"
Header:     "✓ plan 1h15m · ✓ spec 25m · ✓ approve 14m (you) · ▶ execute · · finalize"
            (phase names from SHORT; "(you)" after a human phase's duration; durations dropped when the line
             would exceed 80 characters, then cut to 79 + "…")
```

## Acceptance

### Functional
- [ ] **Given** a one-item run on a scratch repo with a done, a current and a pending phase,
  - **When** `item_status.py <item>` runs,
  - **Then** the markdown has a `### Timeline` block with one line per phase, in flow order. Each line shows:
    - the phase's glyph and its name;
    - start → end (local time) for phases with times;
    - the duration;
    - `you: <duration>`, or `you: ≈` when `wait` is null.

    A totals line follows. `LEGEND` includes `≈`.
- [ ] **Given** a timeline whose phases are on another branch than the current one (another branch's copy wins), **Then** the times come from that branch's commits, not from HEAD's.
- [ ] **Given** the timeline is `{"error": …}`,
  - **Then** the markdown shows `timeline unavailable: <reason>`, and the HTML shows the same as a row;
  - every other part of the output is unchanged, and the exit code stays 0.
- [ ] **The HTML strip.**
  - It has one cell per phase.
  - Classes come only from a fixed `TIMELINE_CLASS` table, never from repo text.
  - Widths are integer percentages computed from durations, with a minimum, and a zero or null duration gets the minimum width.
  - All text is escaped.
  - Tests cover zero durations, null durations and an all-estimate item.
- [ ] **`--pipeline-header`.** **Given** `--pipeline-header` on items with 3 phases and with 9 phases, **Then**:
  - exactly one line is printed, of at most 80 characters, with the glyphs in flow order;
  - the 9-phase line drops durations before cutting.

  The no-item form (`item_status.py` with no item) is unchanged.
- [ ] **The skill stays read-only.** `tests/static_test.py` `test_status_skill_is_read_only` still passes unchanged.

### Tests
- [ ] `python3 -m unittest tests/scripts/test_item_status.py`
- [ ] `tests/run.sh`

### Quality
- [ ] `claude plugin validate .`

### Converge Checklist
