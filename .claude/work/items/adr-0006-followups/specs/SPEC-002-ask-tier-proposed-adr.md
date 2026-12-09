---
id: SPEC-002
title: Lead path to a Proposed ADR for ask-tier decisions
priority: P1
lane: A
depends_on: [SPEC-001]
status: done
commits: [e770e6bfa0333853fb2d6af28190d0f4e1d698e0]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

`item_records.py decision --tier ask` refuses unless `--adr` resolves to an ADR with status `Proposed` (`scripts/item_records.py:578-582`). ADR-0006 decision 5 says the lead writes that ADR, and `decision()` already commits it together with `decisions.md` and `questions.md`. But no skill tells the lead to write it, and next's lead allow-lists don't permit it. The bundled template can't produce a usable ADR either: its `> **Status**:` header doesn't parse in `adr_status()` (`- **Status:** X` only), and its `ADR-{NNN}` id has three digits where `ADR_ID` needs four. A blockquote header then gives the misleading refusal "is not a file". The plan (Decision 2) keeps the check and documents the path. This spec does that, fixes the template, and fixes that message. Depends on SPEC-001 only because both edit `docs/runbook.md` and `CHANGELOG.md`.

**Related**: `scripts/item_records.py` `decision()`; `scripts/item_state.py` `adr_status`, `_resolve_entry` (looks in `{item}/docs/**` before `{root}/docs/adr/`); `test_ask_opens_a_question_and_waits` and the `adr()` helper in `tests/scripts/test_item_records.py`; `test_next_lead_path` in `tests/static_test.py`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/init/SKILL.md` | Lead mode step 4: the ADR path |
| MODIFY | `skills/init/adr-template.md` | 4-digit id, `- **Key:** value` header, status comment |
| MODIFY | `skills/next/SKILL.md` | "Lead decisions"; both lead allow-lists (State model line and §3 line) |
| MODIFY | `scripts/item_records.py` | Refusal message when the ADR has no parseable status |
| MODIFY | `tests/scripts/test_item_records.py` | End-to-end case with the real template; message case |
| MODIFY | `tests/static_test.py` | Skill text assertions |
| MODIFY | `docs/runbook.md` | Lead mode: the ask path |
| MODIFY | `CHANGELOG.md` | Unreleased entry |

## Interfaces

**The lead's path**. Init lead step 4 and next "Lead decisions" both give these five steps:
1. Pick `NNNN`: one more than the highest four-digit number of any `NNNN-*.md` in the repo's `docs/adr/` or anywhere under the item's `docs/`.
2. Copy `${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md` to `docs/adr/NNNN-<slug>.md` at the repo root, creating the folder if it's missing. Fill it in, keeping `- **Status:** Proposed`.
3. Run `item_records.py decision … --tier ask --adr ADR-NNNN --text …`. It commits the ADR with the decision and the question.
4. Stop. If `decision` refuses, delete the ADR file just written, print the refusal and stop.
5. Never edit an existing ADR.

**Your answer**: you set the ADR's status to `Accepted` or `Rejected`.

**Allow-lists**: both next allow-list sentences (each starting "Exception, the lead path") add: `a new Proposed ADR under \`docs/adr/\` for a \`--tier ask\` decision`.

**Template**:
- line 1 is `# ADR-{NNNN}: {Title}`;
- header lines `- **Status:** Proposed`, `- **Date:** {YYYY-MM-DD}`, `- **Spec:** {SPEC-ID or N/A}`;
- below them, an HTML comment naming `Accepted`, `Rejected`, `Superseded by ADR-NNNN`, `Deprecated`, and the optional tier line. No line of the comment may *start* with `- **Tier:**` or `- **Status:**`. `is_ask_tier()` and `adr_status()` match at line start anywhere before the first `## `, so such a line would make every ADR written from the template ask-tier. Write it inline, for example "add the line `- **Tier:** ask` …";
- no `ADR-{NNN}` or `ADR-XXX` left.

**Message**: when `--adr` resolves but `adr_status()` is `None`: `--tier ask needs a Proposed ADR for you to accept or reject; ADR-NNNN has no \`- **Status:**\` header line`.

## Acceptance

### Functional
- [ ] **Given** a repo with `docs/adr/0009-x.md` copied from `skills/init/adr-template.md`, with only its `{…}` placeholders replaced, **When** `decision <item> --tier ask --adr ADR-0009 --text t` runs, **Then** it exits 0, and its commit holds exactly the ADR, `decisions.md` and `questions.md`.
- [ ] **Given** an ADR whose header is `> **Status**: Proposed`, **Then** `decision --tier ask` exits 1 with `has no \`- **Status:**\` header line` in the error. A non-Proposed status still gives the existing message (`test_ask_opens_a_question_and_waits` passes unchanged).
- [ ] A `tests/scripts` test loads `item_state.py` and gets `adr_status('skills/init/adr-template.md') == 'Proposed'` and `is_ask_tier('skills/init/adr-template.md')` false.
- [ ] `skills/init/adr-template.md` has `# ADR-{NNNN}:` on line 1, a line exactly `- **Status:** Proposed`, and the words `Rejected` and `- **Tier:** ask`. `git grep -nE "ADR-\{NNN\}|ADR-XXX" skills/init/adr-template.md` finds nothing.
- [ ] Static test: init lead step 4 and next "Lead decisions" each name `${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md`, `docs/adr/`, `Proposed`, the item's `docs/` in the numbering rule, and deleting the file on refusal.
- [ ] Static test: both next allow-list sentences contain `a new Proposed ADR under \`docs/adr/\``, and `test_next_lead_path`'s existing assertions still pass.
- [ ] `docs/runbook.md` Lead mode describes the path, accept/reject by status, and the cross-branch numbering risk. `CHANGELOG.md` Unreleased has an entry.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: ADR copied from the template with placeholders filled, decision --tier ask --adr ADR-0009 exits 0, commit holds exactly the ADR, decisions.md and questions.md (tests/scripts/test_item_records.py:855-864 (test_ask_with_an_adr_from_the_template); scripts/item_records.py:578-584 handles the status check; template at skills/init/adr-template.md has parseable - **Status:** Proposed on line 3. All tests pass (tests/run.sh exits 0).)
- [x] PASS: ADR with > **Status**: Proposed header causes decision --tier ask to exit 1 with 'has no `- **Status:**` header line'; non-Proposed status still gives existing message (test_ask_opens_a_question_and_waits unchanged) (tests/scripts/test_item_records.py:866-872 (test_ask_with_an_unparseable_status_header); scripts/item_records.py:580-582 raises the new message when adr_status is None; test_ask_opens_a_question_and_waits at line 839 was not modified in either SPEC-002 (e770e6b) or SPEC-003 (104ed4a) commits. All tests pass.)
- [x] PASS: A tests/scripts test loads item_state.py and gets adr_status('skills/init/adr-template.md') == 'Proposed' and is_ask_tier false (tests/scripts/test_item_records.py:874-879 (test_template_header_parses); loads item_state via load_module(), asserts adr_status == 'Proposed' and is_ask_tier is False. All tests pass.)
- [x] PASS: Template has # ADR-{NNNN}: on line 1, exact line - **Status:** Proposed, words Rejected and - **Tier:** ask. git grep finds no ADR-{NNN} or ADR-XXX (skills/init/adr-template.md: line 1 is '# ADR-{NNNN}: {Title}', line 3 is '- **Status:** Proposed', line 7 has 'Rejected', line 9 has '- **Tier:** ask'. git grep -nE 'ADR-\{NNN\}|ADR-XXX' returns empty.)
- [x] PASS: Static test: init lead step 4 and next 'Lead decisions' each name the template path, docs/adr/, Proposed, item's docs/ in numbering, and deleting the file on refusal (tests/static_test.py:245-255 (test_lead_ask_tier_adr_path); asserts both sections contain ${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md, docs/adr/, Proposed, the item's docs/ in numbering, 'delete the ADR file you just wrote', 'Never edit an existing ADR', and 'Accepted or Rejected'. Verified in skills/init/SKILL.md:63 and skills/next/SKILL.md:106-109. All tests pass.)
- [x] PASS: Static test: both next allow-list sentences contain 'a new Proposed ADR under docs/adr/', and test_next_lead_path's existing assertions still pass (tests/static_test.py:256-259 (test_lead_ask_tier_adr_path) checks both allow-list lines contain 'a new Proposed ADR under `docs/adr/`'; skills/next/SKILL.md:22 and 116 both have the phrase. test_next_lead_path at line 185 passes (all 18 static tests pass).)
- [x] PASS: docs/runbook.md Lead mode describes the path, accept/reject by status, and the cross-branch numbering risk. CHANGELOG.md Unreleased has an entry (docs/runbook.md:62 describes the ask path including the template, Proposed, 'Accepted or Rejected', and cross-branch numbering risk ('Numbers are picked per branch, so two items on different branches can pick the same NNNN'). CHANGELOG.md:23-24 has two Unreleased entries covering the Proposed ADR path and the template fix.)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh output: 18 static tests OK, 41+9 workflow harness passed, 249 embedded script tests OK, 4 examples pass. ALL PASS, exit code 0.)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only an icon warning). Exit code 0.)
