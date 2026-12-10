---
id: SPEC-003
title: item.state snapshot builder and outbox.py snapshot
priority: P0
lane: A
depends_on: [SPEC-002]
status: done
commits: [b95d99aa59b9ec83ab3f7e5ca9e6ce41ab1bc766]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decision 3 makes `item.state` the board's truth, one snapshot per (repo, item, branch). Plan Decisions 4 and 5 decide how it's built. Branch tips are read first, then `item_state.scan(root, only=item)` runs, the same scan as the inbox. That scan is read-only and skips `speclane/*` lane branches. Each copy becomes one snapshot.

**Dirty copies.** A copy from a live worktree whose item folder has uncommitted changes adds `observed: at` to the id content, so a same-tip A → B → A sequence isn't dropped as a duplicate. A clean copy keeps a deterministic id.

**Dedupe.** It compares a digest of `data`, inside `append`'s locked section (SPEC-002 `snapshot_keys`).

**Size.** The snapshot is kept under the board's 10,000-code-point feed body: question texts go first, then `why` is cut to 200.

**Related**: `scripts/item_state.py` `scan`, `scan_tree_safe` (error rows), `worktrees`; SPEC-001 `open_questions`; agent-board `src/speclane/snapshots.ts` `openQuestionsOf` (accepts `{id, text}`)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| MODIFY | `scripts/outbox.py` | `snapshot_events()` and the `snapshot` CLI |
| MODIFY | `tests/scripts/test_outbox.py` | Cases below |

## Interfaces

```python
def snapshot_events(root, item=None) -> list[tuple[dict, str, str]]   # (event, key "<item>\t<branch>", digest)
```

CLI: `python3 -I scripts/outbox.py snapshot [<item>]`. It always exits 0 and prints `{"appended": N, "unchanged": M}` or `{"appended": 0, "skipped": "<why>"}`.

```json
"data": {"title", "type", "phase", "state", "why", "actor"?, "waived": ["<phase>"], "open_questions": [{"id", "text"}],
         "specs": {"<status>": 1}, "board_answers": ["Q1"], "tip": "<40 hex>", "tip_time": "<%cI>", "dirty": false}
```

**Text limits.** `why` is made one line (`' '.join(s.splitlines())`) and cut to 500 characters. Each question text is made one line and cut to 300. An `error` copy's `why` is its first error, cut the same way.

**Content and digest.**
- `content` is `data`, plus `"observed": at` only when `dirty`.
- `digest` is the SHA-256 of `json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False)`.
- An unchanged digest for the same key is not appended again.

**Skipped silently:**
- rows whose `item` fails the item pattern (`(<branch>)` error rows);
- branches that are not under `refs/heads/`;
- a detached HEAD.

**Failures.** When `scan()` raises (for example, run from a lane worktree), the CLI prints the one warning and reports `appended: 0`.

## Acceptance

### Functional
- [ ] **Given** a `board` config and an item on two local branches (one checked out, one only a ref), **When** `outbox.py snapshot` runs, **Then** the outbox has two `item.state` lines, one per branch, each with that branch's `tip` and a `tip_time` in `%cI` form. **When** it runs again with nothing changed, **Then** it prints `appended: 0` and the outbox is unchanged.
- [ ] **Given** a clean item, **Then** two scratch clones of one origin produce the same snapshot id for the same branch tip.
- [ ] **Given** a dirty item: snapshot A, then an uncommitted edit (B), then revert to A, each followed by `snapshot`, **Then** three lines are appended. The first and third have the same `data` and different ids.
- [ ] **Given** an item with 40 open questions of 300-char text and a 2,000-char `why`, **Then** the appended snapshot's rendered body is at most 10,000 code points. When the texts had to go, `open_questions` holds only ids.
- [ ] **Given** a branch whose `.claude/speclane.json` is invalid JSON, **Then** `snapshot` exits 0 with no warning, and the other branches' snapshots are written. **When** run from a `speclane/x/A` worktree, **Then** it exits 0 with one warning.
- [ ] **Given** no `board`, **Then** `snapshot` prints `skipped` and doesn't run `scan` (no `speclane-inbox-` temp worktree is created).

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: Two branches produce two item.state lines with correct tip and %cI tip_time; re-run with no changes prints appended:0 and outbox unchanged (scripts/outbox.py:534-564 (snapshot_events builds one event per branch copy from tips read via for-each-ref; tip_time from git log --format=%cI at line 551; deduplication via digest in _append lines 383-388). Test test_one_per_branch_then_unchanged (tests/scripts/test_outbox.py:276-295) confirms both behaviors and passes.)
- [x] PASS: Two scratch clones of one origin produce the same snapshot id for the same branch tip (clean item) (scripts/outbox.py:208-210 (event_id hashes [repo, branch, item, type, content]; for clean items content=data at line 557; repo_id normalizes remote URL at lines 142-166). Test test_clones_agree_on_clean_ids (tests/scripts/test_outbox.py:297-309) clones the same repo twice with different remote URL forms and asserts id equality.)
- [x] PASS: Dirty A, edit B, revert A: three lines appended, first and third have same data but different ids (scripts/outbox.py:557 (dirty content adds observed=at which varies per call, changing event_id). Dedup compares digest of data, but after B is appended the last_snapshot digest is B's, so the third (A) has a different digest from last and is appended. Test test_dirty_a_b_a_appends_three (tests/scripts/test_outbox.py:311-323) confirms 3 events, same data for 1st and 3rd, different ids.)
- [x] PASS: 40 open questions of 300-char text and 2000-char why: rendered body at most 10,000 code points; when texts dropped, open_questions holds only ids (scripts/outbox.py:511-518 (_fit drops question texts first, then cuts why to 200; SIZE_TARGET=9000 at line 487; validate at line 259 enforces MAX_BODY=10000). Test test_size_cap (tests/scripts/test_outbox.py:325-336) asserts rendered body <= 10000, all 40 questions present with only id keys, why <= 500.)
- [x] PASS: Branch with invalid JSON config: snapshot exits 0 with no warning, other branches written. From speclane/x/A worktree: exits 0 with one warning (scripts/outbox.py:546-547 (error rows with non-matching item are silently skipped by ITEM_RE check); main lines 617-628 catch scan exceptions with one warning. Test test_bad_branch_and_lane_worktree (tests/scripts/test_outbox.py:338-354) confirms: bad branch exit 0, appended=1, no stderr; lane worktree exit 0, appended=0, one warning line.)
- [x] PASS: No board config: snapshot prints skipped and does not run scan (no speclane-inbox- temp worktree created) (scripts/outbox.py:571-572 (snapshot_cli returns skipped='no board' before calling snapshot_events when board_config returns None). Test test_no_board_does_not_scan (tests/scripts/test_outbox.py:356-373) uses a git wrapper to log commands and confirms no worktree add occurs without board config.)
- [x] PASS: tests/run.sh exits 0 (Full test suite output: static 22 OK, workflow harness 50 passed, embedded scripts 311 OK. Outbox-specific tests: 17 tests OK (Ran 17 tests in 18.704s).)
- [x] PASS: claude plugin validate . exits 0 (Output: 'Validation passed with warnings' (warnings about missing author/icon are not failures).)
