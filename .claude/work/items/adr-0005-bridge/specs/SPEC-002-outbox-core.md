---
id: SPEC-002
title: outbox.py core: config, files and lock, envelope, ids, lane CLI
priority: P0
lane: A
depends_on: [SPEC-001]
status: done
commits: [d08d0d9bf465468f7009b93ee58b154771f7864a]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

ADR-0005 decisions 2 and 3, as plan Decisions 1–4, 8 and 9 refine them. `scripts/outbox.py` owns `outbox.jsonl`, `outbox.rejected.jsonl`, `outbox.state` and `outbox.lock` under `<abs git common dir>/speclane/`. No other script opens them.

**Locking.** Every read or write of those files holds `fcntl.flock(LOCK_EX)` on `outbox.lock`, polled with `LOCK_NB` for at most 5 s. The lock is a sibling file because compaction replaces `outbox.jsonl` with `os.replace` (plan, needs-decision 2).

**Best effort.** Every public function that writes catches `Exception` at its boundary and prints one line per process on stderr, `speclane: board outbox: <why>`. It never raises and never changes the caller's exit status.

**Validation.** Events are validated against the board's own rules (agent-board 5e5aae2, `src/speclane/event-v1.ts`), plus the question-id ruling.

**Lane CLI.** This spec also ships the `lane` command that parallel-lanes SPEC-009 will call.

**Related**: `scripts/item_records.py` (the `sys.path.insert` + `import item_state as st` pattern, `git()` helper); `tests/scripts/test_item_records.py` `run()` and `Item` scratch repos

## Files

| Action | Path | Purpose |
|--------|------|---------|
| CREATE | `scripts/outbox.py` | Module + CLI (`lane`; `snapshot` arrives in SPEC-003) |
| CREATE | `tests/scripts/test_outbox.py` | Cases below |

## Interfaces

```python
class Invalid(Exception): ...
def board_config(root) -> dict | None   # {"url": "https://h[:p]", "redactAnswers": bool} or None (+ one warning if invalid)
def outbox_dir(root) -> str             # os.path.join(abs(git rev-parse --git-common-dir), 'speclane')
def repo_id(root) -> str
def now() -> str                        # "YYYY-MM-DDTHH:MM:SS.mmmZ", UTC
def event_id(repo, branch, item, type, content) -> str
def event(root, branch, item, type, data, content, at=None) -> dict      # raises Invalid
def append(root, events, snapshot_keys=None) -> int   # snapshot_keys: {id: (key, digest)} -> dedupe + last_snapshot in the same locked section
def read_pending(root) -> tuple[list[dict], list[str]]   # (events, unparseable lines)
def remove(root, ids, rejected=()) -> None            # rejected: [(event_or_line, reason)] appended to outbox.rejected.jsonl as {"reason", "event"|"line", "at"}
def update_state(root, fn) -> dict                    # fn(state) -> state; {"v":1,"shipped":{},"last_snapshot":{},"last_ship":{}}
```

- **`board_config`** uses `load_config(root)['board']` of the current worktree only. It accepts a `url` of `https://host[:port]`, or `http://localhost[:port]` or `http://127.0.0.1[:port]`. It refuses user info, a query, a fragment and any path other than `/`, and strips a trailing `/`. `redactAnswers` defaults to `False`.
- **Gate.** `append` writes nothing, and creates no directory, when `board_config` is `None`.
- **`repo_id`** follows ADR-0005 decision 3:
  - The scheme and **all** user info are removed, along with the port, a trailing `/` and a trailing `.git`. The scp form becomes `host/owner/repo`, and the result is lowercased.
  - With no origin: `local:` plus the first 16 hex characters of the SHA-256 of the main worktree path (the first `worktree ` line of `git worktree list --porcelain`).
- **`event_id`** is the SHA-256 hex of `json.dumps([repo, branch, item, type, content], sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()`.
- **`event()` validates** the envelope. It builds `{"v":1,"id","at","repo","branch","item","type","data"}` and raises `Invalid` unless all of these hold:
  - `id` is 64 hex characters;
  - `at` matches `^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$`;
  - `branch` is non-empty, has no `[\x00-\x1f\x7f]` and is at most 255 UTF-8 bytes;
  - `item` matches `^[a-z0-9][a-z0-9-]*$`;
  - `type` matches `^[A-Za-z0-9._-]{1,64}$`;
  - `repo` is three segments matching `^[a-z0-9._-]+$` (none `.` or `..`), or matches `^local:[0-9a-f]{16}$`;
  - every `data.open_questions[].id` and `data.question` matches `^[A-Za-z0-9._:-]{1,128}$`;
  - for `item.state`, `data.tip_time` parses and is at most 24 h after now;
  - the rendered feed body is at most 10,000 code points. The body is `` f"`{type}` at {at} ({id})\n\n```json\n{json.dumps(data, indent=2, ensure_ascii=False)}\n```" ``, counted with `len()`.
- **Bad state file.** When `outbox.state` is unreadable or has `v` other than 1, it is renamed to `outbox.state.bad`, one warning is printed, and the state starts empty.
- **CLI.** `python3 -I scripts/outbox.py lane started|merged|conflict --item I --lane L --lane-branch B --sha S [--result ff|merge]`:
  - `branch` is the current branch, and `content` is `{"lane": L, "sha": S}`;
  - `data` is `{lane, lane_branch, sha}`, plus `result` for `merged`;
  - it always exits 0 and prints `{"appended": N}` or `{"appended": 0, "skipped": "<why>"}`;
  - on a detached HEAD it skips with `skipped: "detached HEAD"`.

## Acceptance

### Functional
- [ ] **Given** no `board` in the config, **When** `outbox.py lane started …` runs in a scratch repo, **Then** it exits 0 with `skipped`, and `<git common dir>/speclane` does not exist.
- [ ] **Given** a valid `board`, **When** two processes each append 200 events while a third repeatedly calls `remove(root, [])` (compaction), **Then** all 400 lines are present afterwards. **When** the lock is held elsewhere for 6 s, **Then** an append returns 0 and prints exactly one `speclane: board outbox:` line.
- [ ] **Given** remotes `https://u:ghp_secret@GitHub.com:443/Logdin/Speclane.git/`, `git@github.com:logdin/speclane.git` and `ssh://git@github.com/logdin/speclane`, **Then** `repo_id` is `github.com/logdin/speclane` for each, and `ghp_secret` appears in no output. With no origin, it is `local:` plus 16 hex, equal from the main worktree and from a linked worktree.
- [ ] `event()` raises `Invalid` for each of: a 255-byte-plus branch, a branch with `\x01`, item `Bad`, repo `gitlab.com/a/b/c`, an open-question id `q1\`;x`, an `at` without an offset, and `tip_time` 25 h ahead. It accepts a 255-byte multi-byte branch, and `event_id` is stable across calls and 64 hex.
- [ ] **Given** an outbox holding a non-JSON line, **Then** `read_pending` returns it in the second list. `remove(root, [id], rejected=[(line,'unparseable')])` keeps every other line and writes the rejected file. A corrupt `outbox.state` becomes `outbox.state.bad`, and `update_state` returns `v: 1`.
- [ ] `board_config` returns `None`, with one warning, for `url` values with user info, a query, a path or the `http://` scheme on a public host. It strips a trailing `/`.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: No board config -> lane CLI exits 0 with skipped, speclane dir not created (scripts/outbox.py:605-606 (board_config None -> skipped='no board'), line 628-629 (always exits 0); tests/scripts/test_outbox.py:65-73 (test_no_board_writes_nothing asserts exit 0, skipped, no dir))
- [x] PASS: Two processes each append 200 events while a third compacts -> all 400 lines present; lock held 6s -> append returns 0 with exactly one warning line (tests/scripts/test_outbox.py:96-116 (test_parallel_appends_survive_compaction: 2 procs x 200 events + compactor, asserts 400 lines); tests/scripts/test_outbox.py:118-139 (test_lock_timeout_drops_with_one_warning: holds lock 6s, asserts append returns 0, exactly 1 warning line starting 'speclane: board outbox:'). Code: scripts/outbox.py:273-298 (fcntl LOCK_EX with LOCK_NB polling up to 5s), line 401-410 (best-effort append catches Exception, calls warn once).)
- [x] PASS: repo_id normalizes three URL forms to github.com/logdin/speclane, ghp_secret in no output; local repo_id is local: + 16 hex, same from main and linked worktree (Direct verification: normalise_remote produces 'github.com/logdin/speclane' for all three URLs. tests/scripts/test_outbox.py:143-151 (test_remote_forms: all three URLs, asserts ghp_secret absent); tests/scripts/test_outbox.py:153-162 (test_local_repo_same_from_a_linked_worktree: local: + 16 hex, equal from main and linked worktree).)
- [x] PASS: event() raises Invalid for each bad case (255+ byte branch, \x01 branch, item Bad, repo 4-segment, question id with backtick/semicolon, at without offset, tip_time 25h ahead); accepts 255-byte multi-byte branch; event_id stable and 64 hex (tests/scripts/test_outbox.py:179-189 (test_invalid: all cases raise Invalid); tests/scripts/test_outbox.py:191-200 (test_valid: 'é'*127+'a' = 255 bytes accepted, event_id is 64 hex and stable). Code: scripts/outbox.py:225-260 (validate checks all conditions).)
- [x] PASS: Non-JSON line in outbox -> read_pending returns it in second list; remove keeps other lines and writes rejected file; corrupt outbox.state becomes .bad, update_state returns v:1 (tests/scripts/test_outbox.py:203-222 (test_bad_lines_remove_and_rejected: bad line in second list, remove writes rejected file with reason/line/at); tests/scripts/test_outbox.py:224-239 (test_corrupt_state_moved_aside: broken JSON and v:2 both renamed to .bad, update_state returns v:1). Code: scripts/outbox.py:334-353 (_read_state renames bad file, returns empty_state).)
- [x] PASS: board_config returns None with one warning for URLs with user info, query, path, or http on public host; strips trailing / (tests/scripts/test_outbox.py:243-260 (test_board_config: bad URLs return None with 1 warning line; trailing / stripped; http://localhost and 127.0.0.1 accepted). Code: scripts/outbox.py:86-131 (normalise_origin rejects user info/query/path/http-public, strips trailing /; board_config warns once and returns None).)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh ran: 311 embedded-script tests OK, 22 static tests OK, 50 workflow harness tests OK, all examples pass. Exit 0.)
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only cosmetic warnings about author/icon, no errors). Exit 0.)
