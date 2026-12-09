---
id: SPEC-010
title: Next until finalize
priority: P1
lane: B
depends_on: [SPEC-009]
status: done
commits: [e29509192cd6ef7cf3ce5b054fa6baf3a9cdc6aa]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0006 decision 7 (marked Proposed in the accepted ADR) lets the lead loop an item up to finalize. It is this spec alone, so it can be dropped without touching SPEC-001–009 (plan Decision 14). The loop must stop at every gate of yours, on any board-imported answer before a phase acts on it, and on ask-tier ADRs. Board answers carry a `source: board` continuation line (ADR-0005 decision 5); `item_state.py` reports them so the stop reads data, not memory.

**Related**: `skills/next/SKILL.md` §3 (a, b, c) and `run: until-waiting` (`:96`); `questions.md` parsing in `scripts/item_state.py`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_state.py` | `board_answers` in reconcile output |
| MODIFY | `skills/next/SKILL.md` | `--until finalize` section, `argument-hint` |
| MODIFY | `tests/scripts/test_item_state.py` | `board_answers` cases |
| MODIFY | `tests/static_test.py` | Skill text assertions |

## Interfaces

- `board_answers: ["Q3", ...]`: ids of answered (`- [x]` or `- [X]`) questions whose continuation lines contain `source: board`; open questions never count; `[]` otherwise. Present for every item.
- `/speclane:next {item} --until finalize`: refused unless `item_records.py lead-check {item}` exits 0; any other `--until` value refused. Loop: §3a, §3b, stop checks, §3c; repeat regardless of `run`.
- Stop checks between §3b and §3c on every pass, including the first, first match wins: 1. `phase: finalize` ("run `/speclane:finalize {item}` yourself"); 2. `state` is `waiting-on-human`, `blocked`, `error`, `done` or `dropped`, or `elsewhere` set; 3. `board_answers` holds an answer not yet shown in this loop (at entry all count as not shown): print each with its `answered_by` line and stop; 4. `lead.ask_tier` non-empty; 5. no progress (same phase and state as after the previous pass).
- The loop never pushes, opens a PR, merges, or rewrites history.

## Acceptance

### Functional
- [ ] **Given** answered Q3 with a `source: board` continuation line, `item_state.py <item>` reports `board_answers: ["Q3"]`; without it `[]`; an open question with `source: board` never counts.
- [ ] Static tests: the skill documents `--until finalize`, refused unless `lead-check` passes and for other values; stop checks run between §3b and §3c on every pass including the first; the five stops appear in the order above.
- [ ] Static test: `argument-hint` includes `--until finalize`; the section says the loop never pushes, opens a PR, merges or rewrites history.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: board_answers reports answered Q with source: board, [] without, open questions never count (scripts/item_state.py:665-680 (board_answers function); tests/scripts/test_item_state.py:163-181 (BoardAnswers.test_board_answers); reconcile includes board_answers at item_state.py:721)
- [x] PASS: Static tests: skill documents --until finalize, refused unless lead-check passes and for other values; stop checks between §3b and §3c on every pass including first; five stops in order (tests/static_test.py:218-243 (test_next_until_finalize); skills/next/SKILL.md:110-122 (§3e section))
- [x] PASS: Static test: argument-hint includes --until finalize; section says loop never pushes, opens a PR, merges or rewrites history (tests/static_test.py:221 (argument-hint check), :243 (never pushes check); skills/next/SKILL.md:4 (argument-hint), :122 (never pushes statement))
- [x] PASS: tests/run.sh exits 0 (16 static, 50 workflow, 212 embedded script tests passed; 4 example validations passed)
- [x] PASS: claude plugin validate . exits 0 (Validation passed with warnings (missing author and icon only))
