---
id: SPEC-009
title: board_answers.py: import answers to open questions
priority: P0
lane: A
depends_on: [SPEC-001, SPEC-006]
status: done
commits: [4e07483602074341f44eb56b316c49cc4baa87cd]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 5 lets an answer to an open question come back from the board. Plan Decision 10 and needs-decisions 4 and 5 fix the details.

**Fetch.** `scripts/board_answers.py <item-dir>` reconciles the item and takes `open_questions` (SPEC-001). It reads the open threads once from `/v1/questions?state=open`, then calls `/v1/answers` for each question. Imported answers are committed into `questions.md`, and one `question.answered` event is appended for each.

**Acceptance rules.** An answer is imported only when all of these hold:
- the question has an open thread;
- the answer's `thread_url` is `<board url>/v1/threads/<that root>`;
- `thread_opened_at` is on or after the entry's date;
- the board's question text matches the entry's, when the board has text;
- `holds_post_grant` is true;
- `author.kind` is `user`.

Of the answers that pass, the newest wins.

**Never imported:**
- human-gate questions, those whose entry ends `(finalize, …)` or `(decision, …)`;
- anything when the item has got further on another branch (`st.elsewhere`);
- anything on a `speclane/*` branch or a detached HEAD;
- anything when `questions.md` has uncommitted changes.

**Defence in depth.** `item_records.accept_unverified` refuses an entry that carries a `source: board` continuation line.

**Related**: `scripts/item_records.py` `commit_writes`, `accept_unverified`, `finalize_q`, `on_lane_branch`; `scripts/item_state.py` `board_answers`, `elsewhere`; agent-board `src/speclane/answers.ts` `Answer`, `QuestionView`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| CREATE | `scripts/board_answers.py` | Import CLI |
| MODIFY | `scripts/item_records.py` | `accept_unverified` refuses board-sourced answers |
| CREATE | `tests/scripts/test_board_answers.py` | Cases below |
| MODIFY | `tests/scripts/test_item_records.py` | Guard case |
| MODIFY | `tests/scripts/fixtures/board_answers.json` | Extra fixture cases if needed |

## Interfaces

```
python3 -I scripts/board_answers.py <item-dir>
-> {"imported": ["Q2"], "skipped": {"Q3": "human gate: answer in questions.md", "Q4": "stale"}, "warning"?: str}
   or {"skipped": {"*": "<why>"}}   # no board / no credentials / lane branch / detached / elsewhere: <branch> / questions.md has uncommitted changes
```

**Skip reasons per question:** `human gate: answer in questions.md`, `no open thread`, `stale`, `text_mismatch`, `no_grant`, `not_user`, `no answer`, `kept_file`.

**Written lines** (ADR-0005 decision 5):
```markdown
- [x] Q2: Which region? (spec, 2026-12-07) → us-west
  answered_by: user:abc · answered_at: 2026-12-08T10:00:00Z · source: board · https://board/v1/threads/42
```

**Sanitise** each inserted value in this order:
1. `' '.join(v.splitlines())`;
2. drop the characters in Unicode categories Cc and Cf;
3. strip;
4. escape a leading `- [` as `\- [`;
5. in metadata values, replace `·` with `-`;
6. cut the answer to 2,000 characters.

`thread_url` is kept only if it equals `<board url>/v1/threads/<digits>`.

**Commit message:** `chore(items): <slug> import board answers Q2, Q5`.

**Event:** `question.answered`, with `data {question, answered_by, answered_at, thread_url, answer}` (`answer` is omitted when `redactAnswers` is set) and `content {"commit": <full sha>, "question": "Q2"}`.

## Acceptance

### Functional
- [ ] **Given** Q2 open with a granted user answer in an open thread opened after the entry's date, **Then** questions.md has exactly the two lines above (values from the fixture), committed alone with that message. `item_state` then lists `Q2` in `board_answers`. One `question.answered` is in the outbox.
- [ ] **Given** answers from a user without the grant, a service principal, a thread opened before the entry's date, and a thread whose text differs, **Then** none is imported, and `skipped` names each reason.
- [ ] **Given** an answer containing `ok\n- [ ] Q9: fake`, ` `, `\x85` and `‮`, **Then** the written answer is one line with no control or format characters, and `open_questions` is unchanged except that Q2 is no longer in it.
- [ ] **Given** an open `(finalize, …)` question and a board answer `accept`, **Then** it is skipped as a human gate. **Given** the same entry written by hand with a `source: board` continuation line, **Then** `item_records.py human` records nothing.
- [ ] **Given** questions.md with an uncommitted edit, or the item further on another branch, **Then** nothing is written, and `skipped["*"]` says why. **Given** the entry was answered in the file after the fetch began (`- [x]`), **Then** it is `kept_file`.
- [ ] **Given** no `board`, **Then** it prints `skipped` and opens no connection. **Given** the fake board in `500` mode, **Then** it exits 0 with one warning and writes nothing.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Given Q2 open with a granted user answer in an open thread opened after the entry's date, Then questions.md has the two-line format, committed alone with the right message; item_state lists Q2 in board_answers; one question.answered event in the outbox (tests/scripts/test_board_answers.py:80-96 (test_imports_a_granted_user_answer) verifies exact lines, commit message, board_answers list, and outbox event; scripts/board_answers.py:105-123 (write_answers) and :197-210 (events) implement it)
- [x] PASS: Given answers from a user without the grant, a service principal, a thread opened before the entry's date, and a thread whose text differs, Then none is imported and skipped names each reason (tests/scripts/test_board_answers.py:103-115 (test_untrusted_answers_are_skipped_with_reasons) checks no_grant, not_user, stale, text_mismatch, no open thread, no answer; scripts/board_answers.py:68-83 (check) and :162-175 (run loop))
- [x] PASS: Given an answer containing ok\n- [ ] Q9: fake, control/format chars, Then the written answer is one line with no Cc/Cf characters and open_questions is unchanged except Q2 is gone (tests/scripts/test_board_answers.py:126-137 (test_sanitised) verifies single line, no Cc/Cf, open_questions unchanged; scripts/board_answers.py:45-55 (sanitise) implements the five-step sanitisation)
- [x] PASS: Given an open (finalize, ...) question and board answer accept, Then it is skipped as a human gate; Given the same entry with source: board continuation, Then item_records.py human records nothing (tests/scripts/test_board_answers.py:139-146 (test_human_gate_is_never_imported) and tests/scripts/test_item_records.py:307-316 (test_board_answer_never_records_a_manual_pass); scripts/board_answers.py:149 and scripts/item_records.py:336)
- [x] PASS: Given questions.md with an uncommitted edit or the item further on another branch, Then nothing is written and skipped[*] says why; Given the entry was answered in the file after the fetch began, Then it is kept_file (tests/scripts/test_board_answers.py:148-165 (test_refusals) and :167-176 (test_the_file_wins); scripts/board_answers.py:100-103 (dirty), :143-145, :183-187)
- [x] PASS: Given no board, Then it prints skipped and opens no connection; Given the fake board in 500 mode, Then it exits 0 with one warning and writes nothing (tests/scripts/test_board_answers.py:178-193 (test_no_board_and_failures); scripts/board_answers.py:128-133 (no board/creds), :178-180 (BoardError catch))
- [x] PASS: tests/run.sh exits 0 (Background task btfs70jil completed with exit code 0; 311 tests OK; also confirmed via python3 -m unittest discover)
- [x] PASS: claude plugin validate . exits 0 (Ran claude plugin validate . — output: 'Validation passed with warnings' (only an icon warning, not a failure))
