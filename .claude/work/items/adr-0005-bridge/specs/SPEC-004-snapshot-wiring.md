---
id: SPEC-004
title: Snapshot steps in /speclane:status and /speclane:next
priority: P1
lane: A
depends_on: [SPEC-003]
status: done
commits: [cbc8dd2d45d6d0013085e5a6f3c0a9afc1f050a0]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 2 says `/speclane:next` and `/speclane:status` write `item.state` snapshots. Plan Decision 5 places the step at the end of next §1 (inbox) and in §4 (its item), and after status's script. Each is a non-fatal call whose output is shown only when it warned.

`/speclane:status` is documented and tested as read-only (`tests/static_test.py` `test_status_skill_is_read_only`; frontmatter `description: … Read-only.`; the runbook's status line). The wording changes to say that it changes nothing in the repo or git state, and that with a board configured it appends snapshots to the outbox under the git dir and makes no network call. next §1's "the inbox changes nothing" gets the same qualifier. Shipping and import are wired later (SPEC-010).

**Related**: `skills/status/SKILL.md`, `skills/next/SKILL.md` §1 and §4, `docs/runbook.md` ("Driving an item" status bullet), `tests/static_test.py`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `skills/status/SKILL.md` | Snapshot step; description and read-only note |
| MODIFY | `skills/next/SKILL.md` | Snapshot step at the end of §1 and in §4 |
| MODIFY | `docs/runbook.md` | Status line wording |
| MODIFY | `tests/static_test.py` | Assertions below |

## Interfaces

The command both skills use:

```bash
python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/outbox.py" snapshot [{item}]
```

Instructions in the skill text:
- **Non-fatal.** Whatever it prints or returns, carry on.
- **Output.** Print nothing from it unless its JSON has a `warning`, or stderr has a `speclane: board outbox:` line. Then print that one line.

The status skill's `allowed-tools` stay `[Read, Bash]`.

## Acceptance

### Functional
- [ ] `skills/status/SKILL.md` contains the `outbox.py" snapshot` command, and its `description` no longer ends with the bare `Read-only.`. It says the skill changes nothing in the repo or git state.
- [ ] `test_status_skill_is_read_only` still asserts `allowed-tools == ['Read', 'Bash']` and now also asserts the `outbox.py" snapshot` line, plus the phrase `makes no network call`.
- [ ] `skills/next/SKILL.md` §1 and §4 each contain the `outbox.py" snapshot` command and the word `non-fatal`. §1 no longer says the bare `the inbox changes nothing.`
- [ ] The runbook's status bullet says snapshots go to the outbox only with a board configured.
- [ ] Every existing `tests/static_test.py` assertion on §3e (`test_next_until_finalize`) still passes unchanged.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: skills/status/SKILL.md contains outbox.py snapshot command, description no longer ends with bare Read-only, says changes nothing in the repo or git state (skills/status/SKILL.md:3 (description field) and :37 (outbox.py snapshot command))
- [x] PASS: test_status_skill_is_read_only asserts allowed-tools == ['Read', 'Bash'], outbox.py snapshot line, and makes no network call phrase (tests/static_test.py:146 (allowed-tools), :150 (outbox.py snapshot), :151 (makes no network call), :152 (not Read-only), :153 (changes nothing in repo or git state))
- [x] PASS: skills/next/SKILL.md §1 and §4 each contain outbox.py snapshot command and non-fatal; §1 no longer says bare 'the inbox changes nothing.' (skills/next/SKILL.md:57-60 (§1 snapshot, non-fatal), :73 (qualified wording, not bare), :165-169 (§4 snapshot, non-fatal))
- [x] PASS: The runbook's status bullet says snapshots go to the outbox only with a board configured (docs/runbook.md:34 — 'Snapshots go to the outbox only with a board configured (ADR-0005)')
- [x] PASS: Every existing tests/static_test.py assertion on §3e (test_next_until_finalize) still passes unchanged (SPEC-004 commit (cbc8dd2) did not touch test_next_until_finalize; the one later change (§3b → §3b2) is by SPEC-010 (e58d6e2). All 22 tests pass at HEAD.)
- [x] PASS: tests/run.sh exits 0 (python3 -I tests/static_test.py -v: Ran 22 tests in 0.077s, OK)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only an icon warning, no errors))
