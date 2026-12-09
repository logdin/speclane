---
id: SPEC-007
title: Decisions log commands
priority: P1
lane: A
depends_on: [SPEC-006]
status: approved
commits: []
converge: null
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0006 decision 6 asks for a dated log of lead decisions; decision 5 row 3 says an ask-tier change waits on you, and "only that phase waits". `/speclane:next` writes item files only through scripts, so the log gets a script writer (plan Decision 11). `--tier ask` opens a `questions.md` entry, which `finish()` already turns into `waiting-on-human` (`scripts/item_state.py:432-433`). Text is sanitised to one line as ADR-0005 decision 5 does for answers.

**Related**: `scripts/item_records.py` `finalize_q()` (question format); `questions.md` parsing in `scripts/item_state.py`

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/item_records.py` | `decision`, `decisions`, docstring |
| MODIFY | `tests/scripts/test_item_records.py` | Command cases |

## Interfaces

```
item_records.py decision <item> --tier fits|extends|ask --adr ADR-NNNN|none --text TEXT
item_records.py decisions <item>     # prints '### Decisions made' then entries, or '- none'
```

- Entry line in `{item}/decisions.md`: `- <YYYY-MM-DD> · <tier> · <ADR-NNNN|none> · <text>`; `extends` or `--adr none` prefix the text with `[review] `; `ask` with `[yours] `.
- `fits`/`extends`: commit `decisions.md` alone.
- `ask`: `--adr` must name a file whose `- **Status:**` value's first word is `Proposed`; also append an open question `- [ ] Q<n>: accept or reject Proposed ADR-NNNN (<text>) (decision, <date>)` to `questions.md`; commit `decisions.md`, `questions.md` and the ADR file together.
- `--adr` resolves via `resolve_entries` unless `none`. Text: `\n`, `\r`, `\x85`, U+2028, U+2029 become spaces; a leading `- [` is escaped.
- Refused (exit 1): unresolved `--adr`; `ask` with a non-Proposed ADR; `speclane/` branch; `elsewhere` set.

## Acceptance

### Functional
- [ ] `decision <item> --tier fits --adr ADR-0006 --text x` appends `- <today> · fits · ADR-0006 · x` and commits only `decisions.md`.
- [ ] `--tier extends` and `--adr none` add `[review]`; an unresolved `--adr` exits 1.
- [ ] `--tier ask --adr ADR-0009` (Proposed) appends a `[yours]` entry and an open question, commits `decisions.md`, `questions.md` and the ADR together, and `item_state.py <item>` reads `waiting-on-human`; with an `Accepted` ADR it exits 1.
- [ ] `--text` containing `\n`, `\r`, `\x85` or U+2028 is stored on one line; a leading `- [` is escaped.
- [ ] Refused on a `speclane/` branch and when `elsewhere` is set. `decisions <item>` prints `### Decisions made` and the entries, or `- none` when there are none.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
