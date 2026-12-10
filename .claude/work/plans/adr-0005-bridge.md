# Implementation Plan: ADR-0005 bridge (outbox, shipper, answer import)

> **Goal**: Make speclane feed an optional board through a local outbox, and import board answers to open questions, exactly as ADR-0005 decides. agent-board already serves `/v1/ingest` and `/v1/answers`, so it starts showing speclane work.
> **Status**: Revision 2, approved by you on 2026-12-09, with all five points under "Needs your decision" (including the question-id ruling). Revision 1 went through `/speclane:review-plan`: architecture REQUEST_CHANGES (2 critical), code-quality APPROVE_WITH_CHANGES (1 critical); report in `.claude/work/reviews/adr-0005-bridge-review.md`. Revision 2 takes in every finding; see "Changes from review".
> **Created**: 2026-12-09
> **Base**: `origin/main` at f359159 (merge of logdin/speclane#18)
> **Board contract read from**: logdin/agent-board `origin/main` 5e5aae2, read-only: `src/speclane/{event-v1,ingest,answers,snapshots}.ts`, `src/guard.ts`, `src/auth.ts`, `src/board-do.ts`

---

## Needs your decision when you approve

1. **Question ids are restricted to `[A-Za-z0-9._:-]{1,128}` (new ruling, Decision 9).**
   - **What:** every question id speclane emits must match this pattern, in `item.state`'s `open_questions` and in `question.*` events. speclane only ever writes `Q<n>`, which matches. The board can then reject anything else at ingest.
   - **Why:** it closes the Slack copy-paste injection class. In the board review's S1, a crafted id breaks out of the shell quoting in the digest's `ab answer …` line.
   - Approving this plan approves the ruling and its entry in the ADR-0005 amendment. The matching board change is listed for agent-board, not made here.
2. **The lock is a sibling file, `speclane/outbox.lock`, not `outbox.jsonl` (Decision 3).**
   - ADR-0005 decision 2 says "flock on `outbox.jsonl`".
   - Compaction replaces the file by renaming a temp file over it. A lock on the old inode would then protect nothing.
   - The guarantee is the same: no append is lost during a compaction. The amendment records the change.
3. **`branch.gone` ids include `item` (Decision 8).**
   - ADR-0005 says its id hashes "repo, branch and the last shipped tip".
   - The board deduplicates on (`repo`, `id`). Two items on one deleted branch would collide, and the second card would never be marked gone.
   - The general id rule in the same decision already lists `item`. The amendment makes this explicit.
4. **A board answer never settles a question that a human gate owns (Decision 10).**
   - These are finalize's "no gate commands" question and `decision --tier ask` questions.
   - The importer skips them and says "answer it in questions.md".
   - `item_records.py human` refuses to record a manual finalize pass from an entry marked `source: board`.
   - Without this, anyone with the post grant could answer `accept` on the board. A finalize pass would then be committed as `by: human` before you saw it (review critical 1).
5. **The service token goes only to the board URL you set in your own environment (Decision 1).**
   - `SPECLANE_BOARD_URL` must equal the origin of `board.url` in the checked-out config. If it doesn't, nothing is sent.
   - This stops a branch's committed config from sending your token, or importing "answers", from another host.
   - Setting up a board therefore takes three environment variables, not two.

---

## Problem Statement

### Current State

- **ADR-0005 isn't built.** It was accepted on 2026-12-08 and decides:
  - an outbox at `$(git rev-parse --git-common-dir)/speclane/outbox.jsonl`;
  - v1 events;
  - a separate shipper, `scripts/board_ship.py`;
  - answer import into `questions.md`.

  None of it exists. `grep -ri board scripts/` finds only two things from ADR-0006, both readers of answers already imported: `item_state.board_answers()` and the `/speclane:next` §3e stop 3, which stops on a board answer.
- **agent-board is live but gets nothing.** It is in production with `POST /v1/ingest`, `GET /v1/answers`, `GET /v1/questions`, Cloudflare Access service tokens and a JSON-only browser guard. Nothing sends it speclane events.
- **parallel-lanes SPEC-009 (lane events) is blocked.** It stays `draft` until "ADR-0005's outbox writer merged to main".
- **The lead's rulings aren't written down.** The lead has ruled on four contract details that ADR-0005 leaves open (below). None of them is in the ADR yet.

### Desired State

1. **Events are written only when a board is configured.** With `board` set in `.claude/speclane.json`:
   - `/speclane:next` and `/speclane:status` append `item.state` snapshots;
   - `item_records.py` appends `item.phase.recorded`;
   - a lane-event CLI is ready for SPEC-009.

   Without `board`, nothing is written and no network call is made. A failed append prints one warning and never fails the caller.
2. **`board_ship.py` ships reliably.** It sends the outbox in batches the board accepts. After a crash or a network failure it resumes without losing facts or showing them twice on the board. It also emits `branch.gone`.
3. **`/speclane:next` imports answers to an item's open questions from `/v1/answers`.**
   - Only from a user principal that holds the post grant.
   - Only from the question's current open thread, opened on or after the question's date.
   - Never for a human-gate question.
   - Sanitised, written into `questions.md` and committed.
   - The pass then stops and shows the answers before any phase acts on them.
4. **The paperwork is updated.** ADR-0005 carries an amendment with the contract rulings. parallel-lanes SPEC-009 names the writer and is ready to approve.

### Contract rulings to record (made by the lead)

- **Times:** `at` and `tip_time` are RFC 3339 with `Z` or a numeric offset.
  - speclane writes `at` in UTC with milliseconds and `Z`.
  - It writes `tip_time` as git's `%cI`, which uses an offset.
- **Ids:** `id` is 64 lowercase hex characters (SHA-256). The board accepts the wider `[A-Za-z0-9._:-]{1,128}`, so speclane is stricter by choice.
- **Branches:** `branch` is any valid git ref name without `refs/heads/`, up to 255 UTF-8 bytes.
- **Requests:** `POST /v1/ingest` requires `content-type: application/json`. A request with neither `Origin` nor `Sec-Fetch-Site` must pass, and the shipper sends neither.

### Out of scope (deferred, listed in the PR as follow-ups)

- **`run.summary`.** No run id exists, and execute's high-risk skill would need a new bookkeeping step. ADR-0005 already notes that backfill can't rebuild it.
- **`question.asked`.** ADR-0005 ties it to the questions script of plan phase 4. Until then, open questions reach the board through `item.state`, with their text.
- **Wiring lane events into the lane helper.** That is parallel-lanes SPEC-009, made ready here (Decision 11).
- **Turning the board on for this repo, and creating and mapping the token.** Both are yours after merge (see "Rollout").
- **Any agent-board change** (see "Board changes to request").
- **The same question id on two branches.** Two branches of one item can each number a different question `Q4`. The board keys threads only by (repo, item, question), so both map to one thread. Decision 10's checks (open thread, opened on or after the question's date, same text when the board has it) catch the stale and foreign cases this plan can see. Making threads branch-aware is a board change (listed).

---

## Design Decisions

### Decision 1: Config `board`, one strict reader, credentials bound to an origin you set

**Decision**:

```json
"board": { "url": "https://agent-board.dap-b7f.workers.dev", "redactAnswers": false }
```

**Where it's checked.** `item_state.load_config` only checks that `board`, if present, is an object, and passes it through as `cfg['board']`. That keeps a typo in `board` from breaking the inbox, reconcile or any record writer. The schema and `docs/config.md` gain the key.

**The strict reader.** `outbox.board_config(root)` is the only strict reader, and every board script goes through it. It reads the config of the current worktree only, never another branch's copy. It returns `None` when the board is unset or invalid, and in the invalid case prints the one warning. It requires:
- **`url`:** `https://host[:port]`, or `http://localhost` or `http://127.0.0.1` with any port (for tests).
- No user info, query, fragment or path. A trailing `/` is stripped.
- **`redactAnswers`:** optional, boolean, default `false` (the ADR-0005 Q13 leaning). When `true`, `question.answered` events carry no answer text, only the thread link. The question text in `item.state` is still sent; `docs/config.md` says so.

**Credentials.** They are read from the environment only, and only by `board_http.py`. `.env` files are never read. No value is ever printed, logged, written to disk or put in a URL.
- `SPECLANE_BOARD_URL`: the board origin you trust.
- `SPECLANE_BOARD_CLIENT_ID` and `SPECLANE_BOARD_CLIENT_SECRET`: sent as `CF-Access-Client-Id` and `CF-Access-Client-Secret`.
- **Binding:** they are sent only when `SPECLANE_BOARD_URL`, normalised the same way, equals the origin of `board.url`.
- **When they are missing or don't match:** shipping and import say so in one line (`no board credentials for <origin>: set SPECLANE_BOARD_URL/CLIENT_ID/CLIENT_SECRET`) and skip. The outbox keeps filling.

**Rationale**:
- Speclane-specific variable names keep a person's own `ab` CLI token separate from the plugin's.
- The URL binding stops a branch's committed `board.url` from sending your token elsewhere. That matters because imported answers are a security control (ADR-0005).

### Decision 2: `scripts/outbox.py` owns the outbox files and their lock

Every read and write of `outbox.jsonl`, `outbox.rejected.jsonl` and `outbox.state` goes through these functions. `board_ship.py` and `board_answers.py` never open those files themselves.

```python
board_config(root) -> dict | None                     # Decision 1
outbox_dir(root) -> str                               # <abs git common dir>/speclane
repo_id(root) -> str                                  # Decision 4
now() -> str                                          # UTC, "YYYY-MM-DDTHH:MM:SS.mmmZ"
event_id(repo, branch, item, type, content) -> str    # 64 hex
event(root, branch, item, type, data, content, at=None) -> dict   # envelope v1, validated (raises Invalid)
append(root, events, snapshot_keys=None) -> int        # best effort, never raises
read_pending(root) -> (events, bad_lines)               # under the lock
remove(root, ids, rejected=None) -> None               # by id; rejected: [(event_or_line, reason)]
update_state(root, fn) -> dict                         # read-modify-write of outbox.state under the lock
```

The CLI is best effort: it always exits 0 and prints `{"appended": N}` or `{"appended": 0, "skipped": "<why>"}`.

```
python3 -I scripts/outbox.py snapshot [<item>]                       # Decision 5
python3 -I scripts/outbox.py lane started|merged|conflict --item I --lane L --lane-branch B --sha S [--result ff|merge]
```

Like `item_records.py`, every new script inserts its own folder into `sys.path`, because `python3 -I` drops it.

### Decision 3: Lock, append, compaction, state file

**The lock.** Every function in Decision 2 that touches the files holds `fcntl.flock(LOCK_EX)` on `<common dir>/speclane/outbox.lock`.
- The wait is bounded: `LOCK_NB` is polled for up to 5 s.
- On a timeout, an append drops its events with the one warning. Snapshots are rebuilt on the next run; phase records by `--backfill`.

**Appends.**
- Each append is one `write()` of whole lines to a file opened with `O_APPEND`, followed by `fsync`.
- For snapshots, the duplicate check, the append and the `last_snapshot` update all happen in that single locked section.

**Compaction.** `remove()` writes `outbox.jsonl.tmp` and `os.replace()`s it while holding the lock. It re-reads the file first, so lines appended since `read_pending` are kept.

**`outbox.state`** is JSON that `update_state` writes, always under the lock and through `os.replace`:
```json
{"v": 1, "shipped": {"<item>\t<branch>": {"tip", "tip_time", "at", "id"}},
 "last_snapshot": {"<item>\t<branch>": {"id", "digest"}}, "last_ship": {"at", "accepted", "rejected", "kept"}}
```
An unreadable file or one with an unknown `v` is moved aside to `outbox.state.bad` with one warning. Speclane then starts empty; the board's idempotency makes a fresh start safe.

**Best effort.** Any `Exception`, not just `OSError`, is caught at the boundaries of `append`, the snapshot CLI and the `item_records` hook. That includes `item_state.Error` from a scan, a git failure, missing `fcntl` on Windows, and an invalid event. Each prints exactly one line, `speclane: board outbox: <why>`, on stderr per process, and returns 0. The caller's exit status never changes.

**Bad lines.** A line that doesn't parse is never shipped. The shipper moves it to `outbox.rejected.jsonl` with the reason `unparseable`.

### Decision 4: Envelope, ids and local validation

**`repo`** follows the ADR-0005 normalisation of `remote.origin.url`:
- The scheme and **all** user info (`user:password@`, so a token in a remote URL never leaks) are removed, along with the port, a trailing `/` and a trailing `.git`.
- The scp form becomes `host/owner/repo`, and the result is lowercased.
- With no origin, it is `local:` plus the first 16 hex characters of the SHA-256 of the main worktree's absolute path (the first `worktree` line of `git worktree list --porcelain`).

**`id`** is the SHA-256 hex of the UTF-8 bytes of `json.dumps([repo, branch, item, type, content], sort_keys=True, separators=(',', ':'), ensure_ascii=False)`. `content` depends on the type (table below). Two clones that see the same fact compute the same id.

**Local validation.** `outbox.event()` checks each event against the board's own rules before anything is written, so nothing is queued that the board would reject for good:
- `id`: 64 hex;
- `at`: RFC 3339 with `Z` or an offset;
- `branch`: non-empty, no ASCII control characters, at most 255 UTF-8 bytes;
- `item`: matches `^[a-z0-9][a-z0-9-]*$`;
- `type`: matches `^[A-Za-z0-9._-]{1,64}$`;
- `repo`: three lowercase segments, none `.` or `..`, or the `local:` form (see Board changes 2);
- every question id: matches Decision 9;
- for `item.state`: `tip_time` no more than 24 h ahead of now (the board's `MAX_TIP_SKEW_MS`);
- the rendered feed body: at most 10,000 code points (Decision 5).

An event that fails is dropped with the one warning.

| type | content hashed (besides repo, branch, item, type) | `data` |
|---|---|---|
| `item.state` | `data` (which holds `tip`), plus `observed: at` **only when the item folder has uncommitted changes** | Decision 5 |
| `branch.gone` | `{"tip": <newest known tip>}` | `tip`, `tip_time` |
| `item.phase.recorded` | `{"commit": <full sha of the record commit>}` | `phase`, `exit`, `attempt`, `commit` (full sha), `checked_by` |
| `question.answered` | `{"commit": <full sha of the import commit>, "question": Qn}` | `question`, `answered_by`, `answered_at`, `thread_url`, `answer` (omitted with `redactAnswers`) |
| `lane.started` / `lane.conflict` | `{"lane": L, "sha": <lane tip>}` | `lane`, `lane_branch`, `sha` |
| `lane.merged` | `{"lane": L, "sha": <merge sha or new HEAD>}` | `lane`, `lane_branch`, `sha`, `result` |

**Why `observed` for dirty items** (review warning, both reviewers): with uncommitted edits, the state can go A → B → A on one tip. Without `observed`, the third snapshot has A's id, so the board drops it as a duplicate and keeps showing B. A clean item keeps deterministic ids, so clones agree. Decision 5's local dedupe compares the content digest, not the id, so a dirty item isn't re-appended while nothing changes. The amendment records this as a clarification of the `item.state` id rule.

### Decision 5: `item.state` snapshots come from the inbox scan, one per branch copy

**What runs.** `outbox.py snapshot [<item>]`:
1. Reads every local branch tip first (`for-each-ref refs/heads`), before the scan. If another worktree commits during the scan, older data still carries the older tip, and the next commit's snapshot corrects it.
2. Runs `item_state.scan(root, only=item)`. That is the inbox's scan: every local branch, with `speclane/*` lane branches skipped. It never passes `--write` and changes nothing in the repo.
3. Builds one snapshot per copy.

**Which copies are skipped, silently:**
- error rows whose `item` isn't a valid item name (`(<branch>)` rows from `scan_tree_safe`);
- a detached HEAD;
- copies on `speclane/*` branches.

When `scan()` raises (run from a lane worktree), the CLI prints the one warning and exits 0.

**`tip` and `tip_time`.** `tip` is the branch tip read in step 1. `tip_time` is `git log -1 --format=%cI <tip>`.

**Dirty.** A copy read from a live worktree is dirty when `git -C <worktree> status --porcelain -- <item path>` is non-empty. Copies read through temporary checkouts are committed state, so never dirty.

**`data`** is kept small and stable, so ids repeat when nothing changed:
```json
{"title", "type", "phase", "state", "why", "actor"?, "waived": [phases], "open_questions": [{"id", "text"}],
 "specs": {"<status>": count}, "board_answers": [ids], "tip", "tip_time", "dirty": bool}
```
- `open_questions` comes from a new read-only field in `item_state.reconcile`'s output, `open_questions: [{id, text, phase, date}]`, parsed in `load_item`. SPEC-001 adds it; nothing re-reads files that the scan has already deleted.
- `why` is cut to 500 characters and each question text to 300, both made one line.
- For an `error` copy, `why` is the first error, cut.

**Size.** The board renders `` `type` at <at> (<id>)\n\n```json\n`` + `JSON.stringify(data, null, 2)` + ` ``` ` and caps it at 10,000 code points (`ingest.ts:84`, `events.ts:43`). Anything larger is rejected for good. The builder measures the same rendering, `json.dumps(data, indent=2, ensure_ascii=False)` plus the same frame. Over 9,000, it drops the question texts, then cuts `why` to 200. All fields are bounded, so the result fits.

**No duplicate appends.** `last_snapshot[item\tbranch].digest` is the SHA-256 of the canonical `data`. An unchanged digest is not appended again, so ten `/speclane:status` runs add nothing.

**Where it runs.**
- `/speclane:next`: at the end of §1 (inbox, all items) and in §4 (its item).
- `/speclane:status`: after its script.

Both call it as a non-fatal step and show its output only when it warned.
- `/speclane:status`: its frontmatter `description`, its "Read-only" note and the runbook line change to "changes nothing in the repo or git state; with a board configured it appends snapshots to the outbox under the git dir and makes no network call". `tests/static_test.py` `test_status_skill_is_read_only` is updated to match: still `[Read, Bash]`, and it asserts the `outbox.py snapshot` line.
- `/speclane:next` §1: "the inbox changes nothing" gets the same qualifier.

**Cost.** In these skills the scan runs a second time, but only with `board` set. That's accepted for v1.

### Decision 6: `item.phase.recorded` from `item_records.write()`

**Hook point.** Every recorded phase goes through `item_records.write()`: `write`, `human` and `finalize` all call it. After its commit succeeds, it resolves the **full** sha (`git rev-parse HEAD`) and calls `outbox.append()` with an `item.phase.recorded` for the current branch.

**When it does nothing.** On a `speclane/*` branch or a detached HEAD.

**What it never changes.** It is best effort (Decision 3), so the record, its commit and the command's JSON output are never affected.

**`redo` writes no event.** The next snapshot shows the change.

**Consistency with backfill.** A test checks that the live id equals the backfill id for the same record.

### Decision 7: `board_ship.py`, the shipper

ADR-0005 decision 4, fitted to the board's limits.

**Usage.** `python3 -I scripts/board_ship.py [--backfill <item>]`. It exits 0 unless its arguments are wrong, and prints one JSON summary: `{"sent", "accepted", "rejected", "kept", "gone", "skipped"?}`.

1. **Gate.** No valid `board` → `{"skipped": "no board"}` and no network. No matching credentials → `{"skipped": "no credentials"}`.
2. **Read.** With the lock held, `read_pending()`; then the lock is released. Pending `item.state` events for one (item, branch) are compacted: only the winner by ADR-0005's order (`tip_time`, `at`, `id`) is sent. The others are removed without sending, because the board would keep the winner anyway.
3. **POST in batches,** without the lock.
   - **Batch size:** at most 400 events and 900,000 bytes, under the board's 500 and 1,000,000 (`ingest.ts:14-15`). Bytes are counted as the compact JSON the board measures: `json.dumps(e, separators=(',', ':'), ensure_ascii=False)` in UTF-8.
   - **Oversized events:** an event over 900,000 bytes on its own isn't sent and goes to the rejected file.
   - **Headers:** `content-type: application/json`, `accept: application/json`, the two Access headers, and `user-agent: speclane-board-ship/<plugin version>`. No `Origin` and no `Sec-Fetch-*`.
   - **Transport:** 15 s timeout per request, `urllib` only.
4. **Apply each response** `{accepted: [id], rejected: [{id?, index, reason, retry}]}` through `remove()`, under the lock:
   - accepted ids are removed;
   - `retry: false` (`invalid`, `unsupported_version`, `too_large`) goes to the rejected file with its reason and is removed;
   - `retry: true` stays.
   - A `batch_limit` sends the rest in the next batch of the same run. A `forbidden` stops the run with one warning: "this token has no ingest grant for `<repo>/`, or is not mapped to a person on the board".
   - Rejections without an id are matched by `index` within the batch.
5. **HTTP failures.** `board_http` maps each to a kind, and any of them stops the run with everything kept and one warning:
   - **`network`:** connection error, timeout, 5xx or 429.
   - **`auth`:** 401 or 403, including `unmapped_principal`. The warning names the variables.
   - **`client`:** 400 or 415. The warning carries the board's `error.code`; this means a speclane bug.
   - **Redirects:** never followed. `board_http` installs an opener whose redirect handler refuses every redirect (review critical 3: urllib copies the Access headers onto the redirect target). Any 3xx is `auth`, and so is a 200 that isn't JSON (an Access login page).
6. **Resumable.** The outbox only holds events not yet accepted. After a crash between a POST and step 4 the events are still there and are sent again; the board's `ingest_ids` makes that a no-op. So no cursor needs to be exact, and `outbox.state` keeps only `shipped`, `last_snapshot` and `last_ship`.
7. **`shipped`** is updated in step 4 for each accepted `item.state`, and only moves forward. It is replaced only when the accepted snapshot's (`tip_time`, `at`, `id`) is newer than the stored one, so a late-accepted older snapshot can't move the `branch.gone` tip backwards.
8. **`branch.gone`** runs after step 4, so it sees this run's accepted snapshots. It applies to each (item, branch) in `shipped`, **or with a pending snapshot**, whose branch has neither `refs/heads/<b>` nor `refs/remotes/origin/<b>`:
   - it appends a `branch.gone` with the newest tip among `shipped` and the pending snapshots (Decision 8), and ships it;
   - pending snapshots for that branch are removed;
   - on acceptance, the `shipped` entry is dropped.
9. **Where it runs.**
   - At the end of `/speclane:next`, after its snapshot.
   - At the end of `/speclane:execute`, as one non-fatal step after the run summary. That is its own spec, because the file is high-risk.
   - By hand.
10. **`--backfill <item>`** (ADR-0005 decision 4). For every local branch that holds the item, it appends:
    - a current `item.state`;
    - one `item.phase.recorded` per `phases/*.md`, with `at` set to that record commit's commit time and `content` to its full sha from `git log -1 --format=%H -- <record>`;
    - one `question.answered` per entry with a `source: board` continuation line, whose `content` is the commit that added that line (`git log -S`).

    Then it ships.

### Decision 8: `branch.gone` id includes `item`

See "Needs your decision" 3. There is one `branch.gone` per (item, branch). Its content is `{"tip": <newest known tip>}`, and its `data` carries `tip` and `tip_time`. The board review's S5 asks for `data.tip`.

### Decision 9: Question ids are restricted (new ruling)

See "Needs your decision" 1.
- `outbox.event()` refuses any event whose `open_questions[].id` or `data.question` doesn't match `^[A-Za-z0-9._:-]{1,128}$`.
- The importer asks the board only about ids from reconcile's `open_questions`. Those match `Q\d+` by construction.

### Decision 10: Answer import (`scripts/board_answers.py`)

**Usage.** `python3 -I scripts/board_answers.py <item-dir>`. It prints JSON `{"imported": [...], "skipped": {...}, "warning"?}` and exits 0 unless its arguments are wrong.

**When it refuses, and prints the reason in `skipped`.** These match `item_records`' own writers:
- no valid board or credentials (Decision 1);
- a `speclane/*` branch or a detached HEAD;
- the item has got further on another branch (`st.elsewhere`): it says where;
- `questions.md` has uncommitted changes (`git status --porcelain`), so a person's own edits never land in an import commit.

**Which questions it asks about.** It reconciles the item and takes `open_questions` (Decision 5). It **skips human-gate questions**, those whose entry ends `(finalize, …)` or `(decision, …)`, and reports them as `answer in questions.md`.

**Fetch.**
1. `GET {url}/v1/questions?repo=&item=&state=open`, once. This gives each question's open thread: its `root`, `opened_at` and `text`.
2. Then, per question, `GET {url}/v1/answers?repo=&item=&question=`.

Queries are built with `urllib.parse.urlencode` from those values only.

**Accept an answer only when all of these hold:**
- the question has an **open** thread in step 1;
- `answer.thread_url` ends in `/v1/threads/<that root>`;
- `thread_opened_at` ≥ the entry's `(…, YYYY-MM-DD)` date (UTC day);
- when the board has `text` for the question, it matches the entry's text after both are made one line and trimmed;
- `holds_post_grant: true`;
- `author.kind == "user"`.

Of the answers that pass, it takes the **newest**, so a person who corrects themselves wins. The others are counted in `skipped` (`stale`, `no_grant`, `not_user`, `text_mismatch`) and never imported. Speclane trusts the board's report of grants (ADR-0005 trust boundary).

**The file wins.** It re-reads `questions.md` just before writing. An entry that is no longer `- [ ]` is skipped as `kept_file`.

**Write.** This is the ADR-0005 decision 5 format:
- The entry becomes `- [x] Qn: <text> (<phase>, <date>) → <answer>`.
- One continuation line follows it: `  answered_by: <principal> · answered_at: <at> · source: board · <thread_url>`.

**Sanitise every inserted value** (answer, principal, at, url):
1. `' '.join(v.splitlines())`, which covers `\n`, `\r`, `\v`, `\f`, `\x1c`–`\x1e`, `\x85`, U+2028 and U+2029.
2. Remove the other Cc and Cf characters, including bidi controls (U+202A–202E, U+2066–2069) and zero-width characters (U+200B–200F).
3. Strip.
4. Escape a leading `- [` as `\- [`.
5. Replace `·` in metadata values with `-`.
6. Cut the answer to 2,000 characters.

`thread_url` must equal `board.url + "/v1/threads/" + digits`; otherwise it is dropped.

**Commit.** One commit per run, through `item_records.commit_writes` (`--only -- questions.md`), with the message `chore(items): <slug> import board answers Q1, Q3`. Then one `question.answered` event per imported answer (Decision 4).

**Guard in `item_records`.** `accept_unverified` returns `None` when the finalize entry has a `source: board` continuation line, so `human` never records a manual pass from a board answer. This is defence in depth on top of the skip.

**Network failures.** One warning. Whatever was fetched before the failure is still imported; the rest waits for the next run.

**Where it runs in `/speclane:next` §3.** It is a new step **b2**, after §3b and only when §3b's output has open questions, no `elsewhere`, and `state` is not `error`.
- **If it imported anything,** it prints each answer with its `answered_by` line and stops the pass: "board answers imported; check them, then run `/speclane:next {item}`".
- **Under `--until`,** §3e's loop definition becomes "§3a, §3b, §3b2, the stop checks below, then §3c". Stop 3 stays as it is, as the backstop. `tests/static_test.py`'s loop-text assertion is updated.
- **In every mode,** no phase acts on an imported answer in the pass that imported it (review question 4).

### Decision 11: parallel-lanes SPEC-009 is revised in this PR and stays `draft`

**What changes.** Only SPEC-009's prose:
- The "Blocked on" line becomes "Ready: the writer is `scripts/outbox.py` (`lane` CLI)".
- `## Files` replaces its HTML comment with a `TEST` row for `scripts/outbox.py`.
- The Interfaces block gains the CLI call.

**What doesn't.** `status: draft` stays: you approve SPEC-009 when you want lane events. No frontmatter changes, so reconcile and the hand-approval guard are untouched.

**Risk.** The `parallel-lanes-reconcile` session may edit the same item. That is checked before the PR. On a conflict, the edit moves to a follow-up note.

### Decision 12: Testing, and why not `wrangler dev`

**Finding:** an end-to-end run against a local `wrangler dev` isn't practical without changing agent-board:
- every route verifies a Cloudflare Access JWT against `https://<team>/cdn-cgi/access/certs` (`src/auth.ts`);
- there is no development bypass;
- ingest needs a mapped service principal with an `ingest` grant, which only a board owner can create through Access.

**CI (offline).** `tests/scripts/fake_board.py` is a stdlib HTTP server on 127.0.0.1. It ports the board's checks, each with a citation:
- the browser guard (415 for a non-JSON body, 403 for a foreign `Origin`);
- envelope shape, `ID_RE`, `ISO_TIME_RE`, branch bytes, repo and item forms, and the `tip_time` skew;
- the 500 / 1,000,000 limits, with the same `limited` walk;
- the retry table, and the 10,000-code-point feed body;
- `forbidden` for an unmapped token, and dedupe by (repo, id);
- `/v1/questions` and `/v1/answers` from a recorded fixture in the exact `QuestionView` and `Answer` shapes (`answers.ts:16-38`).

It can also return a 302 to a second local server, an HTML 200, a 500, or die mid-batch.

**Golden vectors.** `tests/scripts/fixtures/board_events.json` freezes a few events (envelope, id, rendered body length, non-ASCII), so later board-side tests can use the same vectors.

**Contract check, once during build.** This is recorded in the validation report, not run in CI. agent-board's `src/` is copied to the scratchpad, and the golden vectors and a live speclane-built batch are run through its own `hasShape`, `hasValidForm`, `isValidSnapshot` and `renderFeedBody` with `npx tsx`. That catches drift between the fake board and the real one, without touching the repo or production.

**Required test cases** (spread across the specs):
- two processes appending while a compaction runs, with no line lost;
- a lock timeout drops events with one warning;
- a crash after the POST and before apply re-sends, with no duplicates on the board;
- a `batch_limit` split;
- a 302 not followed, and the second server never seeing the headers;
- an HTML 200 treated as `auth`;
- no `.git/speclane` created and no socket opened when `board` is unset (the existing `item_records` tests stay unchanged);
- credential values never appear in stdout or stderr;
- sanitiser vectors (U+2028, `\x85`, `\n- [ ] Q9`, bidi) leave `open_questions` unchanged;
- the file wins;
- A → B → A on one dirty tip leaves A as the fake board's winner;
- `shipped` never moves backwards;
- a branch deleted before its first ship still gets `branch.gone`;
- a stale closed-thread answer, a text mismatch and a human-gate question are all skipped;
- a user remote URL containing a token never reaches `repo`;
- live and backfill `item.phase.recorded` ids are equal.

---

## Architecture

### File Structure

```
scripts/
├── outbox.py            NEW  board_config, files + lock, envelope/ids/validation, snapshot + lane CLI
├── board_http.py        NEW  credentials (env, origin-bound), no-redirect opener, request(), error kinds
├── board_ship.py        NEW  shipper, branch.gone, --backfill
├── board_answers.py     NEW  answer import
├── item_state.py        MOD  load_config passes `board` (type check); reconcile exposes open_questions
└── item_records.py      MOD  write() appends item.phase.recorded; accept_unverified refuses board answers
skills/next/SKILL.md     MOD  §1/§4 snapshot + ship; §3b2 import; §3e loop text
skills/status/SKILL.md   MOD  snapshot step; description and read-only note
skills/execute/SKILL.md  MOD  one non-fatal board_ship step at the end (its own spec)
schema/speclane.schema.json, docs/config.md, docs/work-item-flows/design.md §5,
docs/runbook.md ("Board" section; status line), docs/adr/0005-…md (Amendments), CHANGELOG.md, README.md
tests/static_test.py     MOD  status read-only test, next loop text
tests/scripts/
├── fake_board.py        NEW
├── fixtures/board_answers.json, fixtures/board_events.json  NEW
├── test_outbox.py, test_board_ship.py, test_board_answers.py NEW
├── test_item_state.py, test_item_records.py  MOD
.claude/work/items/parallel-lanes/specs/SPEC-009-lane-events.md  MOD (prose only)
```

### Key Interfaces

```python
# board_http.py
class BoardError(Exception): kind: str   # 'network' | 'auth' | 'client'
def credentials(cfg) -> tuple[str, str] | None     # env only; None unless SPECLANE_BOARD_URL matches cfg['url']
def request(cfg, creds, method, path, body=None, query=None, timeout=15) -> dict   # never follows redirects
```

---

## Specification Breakdown

| ID | Title | Priority | Depends On |
|----|-------|----------|------------|
| SPEC-001 | `item_state`: `board` passthrough, reconcile `open_questions`; schema, docs/config.md, design §5 | P0 | — |
| SPEC-002 | `outbox.py` core: board_config, files and lock, append/read/remove/update_state, repo id, ids, validation, `lane` CLI | P0 | SPEC-001 |
| SPEC-003 | `item.state` builder and `outbox.py snapshot` (tips first, dirty rule, size cap, digest dedupe, skips) | P0 | SPEC-002 |
| SPEC-004 | Snapshot wiring in `/speclane:status` and `/speclane:next` §1/§4; status read-only wording; static tests | P1 | SPEC-003 |
| SPEC-005 | `item.phase.recorded` from `item_records.write()` | P1 | SPEC-002 |
| SPEC-006 | `board_http.py`, `fake_board.py`, golden event fixtures | P0 | SPEC-002 |
| SPEC-007 | `board_ship.py` core: read, compact, batch, POST, apply, rejected file, failures | P0 | SPEC-003, SPEC-006 |
| SPEC-008 | `branch.gone` and the forward-only `shipped` record | P1 | SPEC-007 |
| SPEC-009 | `board_answers.py` import, plus the `accept_unverified` guard | P0 | SPEC-001, SPEC-006 |
| SPEC-010 | `/speclane:next` wiring: §3b2 import, ship at the end, §3e loop text, static test | P0 | SPEC-004, SPEC-008, SPEC-009 |
| SPEC-011 | `/speclane:execute`: one non-fatal ship step at the end (high-risk file, alone) | P1 | SPEC-007 |
| SPEC-012 | `board_ship.py --backfill <item>` | P2 | SPEC-005, SPEC-008, SPEC-009 |
| SPEC-013 | Docs: ADR-0005 amendment, runbook "Board", CHANGELOG, README; SPEC-009 prose revision | P1 | SPEC-010, SPEC-011 |

### Lanes (advisory)

| Lane | Specs (in order) | Depends on lanes |
|------|------------------|------------------|
| A | SPEC-001 … SPEC-013 in ID order | — |

One lane, because every spec builds on the module the previous one wrote. ID order satisfies every `depends_on`.

---

## Execution Order

```
Lane A: 001 → 002 → 003 → 004 → 005 → 006 → 007 → 008 → 009 → 010 → 011 → 012 → 013
```

---

## Rollout and rollback

**Rollout.** Merging changes nothing for any project until it sets `board`. To turn the board on for a repo:
1. **Board side (you, as board owner):** create a service token. Map it to yourself on the board (otherwise every request gets 403 `unmapped_principal`). Grant it `ingest` on `github.com/logdin/<repo>/`. The agent-board runbook covers these steps.
2. **Your environment (you):** export `SPECLANE_BOARD_URL=https://agent-board.dap-b7f.workers.dev`, `SPECLANE_BOARD_CLIENT_ID` and `SPECLANE_BOARD_CLIENT_SECRET` from your shell profile or a secrets manager. Never put them in the repo or in `.claude/speclane.json`.
3. **Repo:** add `"board": {"url": "https://agent-board.dap-b7f.workers.dev"}` to `.claude/speclane.json`.
4. **Existing items:** run `python3 -I <plugin>/scripts/board_ship.py --backfill <item>` for items already in flight.

The runbook gets these steps.

**Feature flag.** The `board` key. Removing it, or unsetting `SPECLANE_BOARD_URL`, stops every network call at once.

**Rollback.** `git revert -m 1 <merge commit>`. The files under `.git/speclane/` are inert without the code and can be deleted.

## Board changes to request (agent-board, not made here)

1. **Validate question ids at ingest** with the new ruling's pattern. This closes S1 at the source.
2. **Repos with more than three segments** (GitLab subgroups) are rejected by `isValidRepo` (S11), although ADR-0005's normalisation produces them. speclane mirrors the board, so such a repo's events are dropped with a warning until one side changes. This needs a ruling: widen the board, or pin three segments in the ADR.
3. **Question threads are keyed by (repo, item, question) only.** Branch-aware threads, or `closed_at` and `branch` on `/v1/answers`, would remove the cross-branch id ambiguity that Decision 10 can only partly detect.
4. **An oversized `item.state` is lost for good (S7).** speclane keeps snapshots under 9,000 code points, so this is defence in depth.

---

## Changes from review (revision 1 → 2)

| Finding | Change |
|---|---|
| 🔴 A board `accept` could record a finalize pass as `by: human` | Human-gate questions are never imported; `accept_unverified` refuses `source: board`; an import stops the pass (Decision 10, Needs-decision 4) |
| 🔴 Q ids repeat across branches and time; stale closed-thread answers | Open thread required, `thread_opened_at` ≥ question date, text match, newest granted; residual case listed as a board change (Decision 10) |
| 🔴 urllib forwards the Access secret on redirect | No-redirect opener; 3xx → `auth`; test with a second server (Decision 7.5) |
| 🟡 Same-tip A→B→A dropped as a duplicate | `observed` in the id for dirty items; digest dedupe (Decision 4, 5) |
| 🟡 Token sent to any URL a branch's config names | `SPECLANE_BOARD_URL` binding (Decision 1, Needs-decision 5) |
| 🟡 Import without the `elsewhere`, lane-branch and dirty-file guards | All three refuse (Decision 10) |
| 🟡 Reconcile has no `open_questions` | New read-only field in SPEC-001 (Decision 5) |
| 🟡 Strict `board` validation in load_config breaks everything | Passthrough with a type check; one strict reader that warns and disables (Decision 1) |
| 🟡 Outbox file protocol split across modules | `read_pending` / `remove` / `update_state` in outbox.py; locked dedupe+append+state (Decisions 2, 3) |
| 🟡 Best effort covered only OSError | Catch `Exception` at every boundary (Decision 3) |
| 🟡 `shipped` could move backwards; branch deleted before first ship | Forward-only update; pending snapshots count; gone after apply (Decision 7.7–7.8) |
| 🟡 Error rows warn on every run | Skipped silently (Decision 5) |
| 🟡 SPEC-005 too big; execute edit mixed in | Split into SPEC-006/007/008/010/011; SPEC-003 split from wiring (SPEC-004) |
| 🟡 Lost update on `outbox.state` | `update_state` under the lock; `inflight` dropped |
| 🟢 Static tests, status description, runbook lines | Listed in SPEC-004/010 and the file list |
| 🟢 Principal mapping, trailing `/` | Rollout step 1; URL normalised (Decision 1) |
| 🟢 Userinfo in remote URL | Stripped, tested (Decision 4) |
| 🟢 Version `outbox.state` | `"v": 1`, bad file moved aside (Decision 3) |
| 🟢 Board line citations | Fixed (ingest.ts:14-15, :84) |
| 🟢 Full sha for phase events | Decision 6 + id-equality test |
| 🟢 Tips before scan, ms `at` | Decision 5, Decision 2 |
| 🟢 Bidi/zero-width, url digits, tip skew, redact note | Decision 10, 4, 1 |
| 🟢 Test list and golden vectors | Decision 12 |

---

## Risks & Mitigations

| Risk | Mitigation |
|------|------------|
| The fake board drifts from the real one | Checks ported with citations; golden vectors; one-off contract run against agent-board's own validators (Decision 12) |
| A board answer steers an agent | Post grant + user principal + open, fresh, matching thread; never for human gates; sanitised; the pass stops after an import |
| The outbox grows while the board is down | Digest dedupe; pending-snapshot compaction; feed events are few per item |
| A warning on every `/speclane:next` when credentials aren't set | One line per run, only with `board` configured |
| `execute` is a high-risk file | One paragraph, its own spec; finalize's cross-model verify targets it |
| Lock contention between worktrees | Tiny appends; 5 s bounded wait, then drop with a warning |
| Token leaks | Env only; origin-bound; no redirects; never printed or written; tests assert it |

---

## Success Criteria

- [ ] All specs complete, converge pass
- [ ] `tests/run.sh` passes locally and in CI
- [ ] Contract check against agent-board's own validators passes (recorded in the validation report)
- [ ] Independent subagent check of the PR against every spec's acceptance criteria
- [ ] PR merged with a merge commit (never squash)
