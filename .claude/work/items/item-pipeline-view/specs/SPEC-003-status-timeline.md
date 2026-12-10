---
id: SPEC-003
title: "Status view: text timeline, HTML strip, --pipeline-header"
priority: P0
lane: A
depends_on: [SPEC-001]
status: done
commits: [450c5a27e872bc7a024c431298b36cbcd2e8f7f4, c02cf71cc87e54fc8d7dd7403db3c71e8e8e87a4]
converge: pass
rounds: 1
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
<!-- converge 2026-12-09, round 1 -->
- [x] PASS: Timeline block: markdown has ### Timeline with one line per phase in flow order, showing glyph, name, start-end times, duration, you duration/estimate, and totals line. LEGEND includes ≈. (scripts/item_status.py:201-223 (timeline_lines function). Test test_markdown_block_in_flow_order at tests/scripts/test_item_status.py:271-283 verifies flow order ['- ✓ spec', '- ▶ approve', '- · execute', '- · finalize'], start→end times, durations, you:, totals line, ≈ in LEGEND, and placement after lanes table. test_agent_phase_without_runs_says_you_unknown confirms you: ≈ for null wait.)
- [x] PASS: Times come from the winning branch (another branch's copy), not from HEAD. (scripts/item_status.py:168-176 (item_timeline reads from row's branch ref, not HEAD). Test test_times_come_from_the_winning_branch at tests/scripts/test_item_status.py:289-302 creates a commit on 'feat' branch, verifies it['branch']=='feat' and approve phase end time matches the feat branch commit time.)
- [x] PASS: Error timeline: markdown shows 'timeline unavailable: <reason>', HTML shows same as a row, everything else unchanged, exit 0. (scripts/item_status.py:204-206 and 239-242 (error handling in timeline_lines and strip_html). Test test_timeline_error_changes_nothing_else at tests/scripts/test_item_status.py:304-323 monkeypatches timeline to return error, verifies markdown block, HTML with tl-unavailable class and escaped text, rest-of-output unchanged, and --pipeline-header returns (0, '\n').)
- [x] PASS: HTML strip: one cell per phase, classes from TIMELINE_CLASS only, integer percentage widths from durations with minimum, zero/null gets minimum, all text escaped. Tests cover zero, null, all-estimate. (scripts/item_status.py:226-255 (strip_widths and strip_html). TIMELINE_CLASS at line 43 is a fixed table. Test test_strip_cells_classes_and_widths at tests/scripts/test_item_status.py:325-351 covers 'zero', 'null', 'estimates' cases; verifies all classes in TIMELINE_CLASS.values(), widths sum <= 100, each >= STRIP_MIN, zero/null == STRIP_MIN exactly, text escaped (evil phase name has no <script>).)
- [x] PASS: --pipeline-header: exactly one line <=80 chars with glyphs in flow order for 3 and 9 phases; 9-phase line drops durations before cutting. No-item form unchanged. (scripts/item_status.py:258-276 (header_line). Tests: test_three_phases (line 359) verifies 3-phase output; test_nine_phases_drop_durations_before_cutting (line 364) verifies 9-phase drops durations then cuts to 79+'…'=80 chars; test_cli_prints_one_line_only (line 377) verifies single line, <=80 chars, no HTML, --pipeline-header without item returns 1, no-item form has no Timeline.)
- [x] PASS: Skill stays read-only: test_status_skill_is_read_only passes unchanged. (tests/static_test.py:147-158. Ran python3 -m unittest tests.static_test.Static.test_status_skill_is_read_only: OK (1 test passed). The test was not modified by any SPEC-003 commit (git show --name-only shows only scripts/item_status.py and tests/scripts/test_item_status.py).)
- [x] PASS: python3 -m unittest tests/scripts/test_item_status.py passes (Ran 27 tests in 18.047s, OK. Output in btei27igj.txt lines 554-557.)
- [x] PASS: tests/run.sh passes (Output: static 22 tests OK, workflow harness 75 passed, embedded scripts 370 tests OK in 44.485s, examples ALL PASS.)
- [x] PASS: claude plugin validate . passes (Output: Validation passed with warnings (only warnings about missing author info and icon, no errors).)
