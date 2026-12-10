# Plan Review: .claude/work/plans/adr-0005-bridge.md (revision 1)

**Date**: 2026-12-09 | **Agents**: architecture (general-purpose), code-quality (general-purpose)

## Summary

| Reviewer (name / agent) | Verdict | Critical | Warnings |
|-------|---------|----------|----------|
| architecture / general-purpose | REQUEST_CHANGES | 2 | 6 |
| code-quality / general-purpose | APPROVE_WITH_CHANGES | 1 | 8 |

**Overall Verdict**: REQUEST_CHANGES (revision 1). Revision 2 of the plan addresses every finding; see its "Changes from review".

## architecture review (general-purpose)

Verdict: REQUEST_CHANGES

- **critical: An imported board answer can record a finalize pass as `by: human` before you see it** (plan Decision 10 (step a0 before §3a); scripts/item_records.py:214-219 (finalize_q), :306-316 (accept_unverified), :319-324 (human); skills/next/SKILL.md §3a, §3e)

  Step a0 rewrites the entry as `- [x] Qn: <text> (phase, date) → <answer>` and keeps the `(phase, date)` part. For the finalize `unverified` question that line matches finalize_q's regex (`\(finalize, [^)]*\)…→(.*)`). Next, §3a runs `item_records.py human`, which calls accept_unverified. That function checks only `re.match(r'(?i)accept\b', answer)` and then writes a finalize **pass** record with `by='human', manual='true'`. So anyone holding the post grant can answer `accept` on the board, and a manual finalize pass gets committed in your name in the same `/speclane:next` pass. This happens before §3e stop 3, which only runs after §3a/§3b, and it also happens in single-step mode. The plan's claim that the §3e stop "shows them before any phase acts" is false for this path. It breaks ADR-0005 decision 5 ("treats it as data, never as instructions") and the rule that finalize acceptance is yours. Fix options: (a) accept_unverified/human refuse an answer whose entry has a `source: board` continuation line, so a board answer to a human-acceptance question is never auto-acted on; or (b) a0 skips questions owned by human gates (finalize, `decision --tier ask`) and only reports them. Add a test either way.

- **critical: Answers are fetched per (repo, item, question id), but Q ids aren't unique across branches or time, so a stale or foreign answer can be imported** (plan Decision 10; agent-board src/speclane/answers.ts:63-68 (currentThread falls back to the most recent CLOSED thread), snapshots.ts:317-328, :385-401; scripts/item_records.py:598 and :283 (Q<n> = max+1 per file))

  Question numbers come from max+1 in each branch's own questions.md. Two branches of one item can therefore each create a different `Q4`, and on the board both map to one thread keyed on (repo, item, question). `/v1/answers` also returns the most recent closed thread when no open one exists. So a new Q4 whose snapshot hasn't been shipped yet (shipping failed, no credentials, or the board was down) gets the old Q4 thread's answers. The plan imports the newest granted answer with no relevance check. Fix: compare the answer's `at` (or `thread_opened_at`) with the question's own date and skip older ones. Better still, require that the thread is open and that its text matches the entry. The board could also expose `closed_at` on `/v1/answers`. Also state how questions with the same id on different branches are handled, at minimum by documenting it as a known limit.

- **warning: Answer import has no `elsewhere` guard, so it can fork records on a branch that is behind** (plan Decision 10 'Where it runs' (a0 before §3a/§3b); skills/next/SKILL.md §3c `elsewhere` row; scripts/item_records.py:582-584 (decision() refuses via st.elsewhere))

  a0 runs before §3b, and §3b is where `elsewhere` is detected. If the item has got further on another branch, the importer still commits questions.md on this branch. That forks the item's records, which is exactly what every other writer refuses to do: decision() checks `st.elsewhere`, and human() checks it too. board_answers.py should call st.elsewhere(root, reconcile(...)) and skip, or a0 should run after §3b's elsewhere check. It should also refuse on `speclane/` lane branches, as on_lane_branch does.

- **warning: item_state doesn't expose open questions (ids or text), so the snapshot builder and importer depend on fields that don't exist** (scripts/item_state.py:717 (open_questions only in load_item), :772-773 (reconcile output has no open_questions), :934-935 (only `why`); :1023-1031 (temp worktrees removed after scan))

  Decision 5's `data.open_questions: [{id, text}]` and Decision 10's "item_state reports open questions" both assume reconcile/scan output carries open questions. It doesn't: only `why` names them, and only when the item is waiting. The builder also can't read questions.md for branches that scan reads through temporary worktrees, because those folders are deleted before scan returns (`worktree=None`). The plan lists item_state.py as modified only in load_config. Add an `open_questions: [{id, text}]` field to reconcile's output (a read-only change in the reconcile layer, which is the right place) and list it in SPEC-001 or SPEC-003. Don't let outbox.py re-parse files or `git show` them.

- **warning: An item.state that returns to an earlier state at the same tip is deduplicated by the board, which then keeps showing the stale state** (plan Decision 4 table (item.state content = data incl. tip) and Decision 5 ('uncommitted approvals show in state while tip is the committed tip'); agent-board ingest.ts:85-87 (isStored → no apply), snapshots.ts:153-157)

  The id hashes data plus tip but not `at`. Uncommitted worktree changes alter `state` without changing `tip`. Take the sequence A (tip T) → B (uncommitted edit, tip T) → A again (edit reverted, tip T). The third snapshot has the same id as the first. The board's `ingest_ids` dedupe skips it, so B stays the winner. The plan's own dedupe also re-appends it, because last_snapshot is B, but that doesn't help. ADR-0005 added the tip to the hash precisely to avoid this, but the plan's choice to snapshot uncommitted state reopens the problem within one tip. Options: snapshot only committed state (read the worktree's HEAD, not its files); or, for item.state, include `at` (or an append counter) in the content hash and rely on last_snapshot dedupe to stop spam. Either is a contract clarification for the ADR-0005 amendment.

- **warning: Validating `board` inside load_config makes a bad board key break the inbox, reconcile and every record writer** (plan Decision 1; scripts/item_state.py:252-284 (load_config raises Error), :1009 (scan calls load_config(root)), :984-986 (scan_tree per branch))

  load_config runs in every script and for every branch copy. A typo in `board.url` would make `item_state.py --inbox`, reconcile, `item_records.py write` and so on fail outright. That contradicts "Without board… nothing" and the ADR's best-effort rule, and it brings the board into the core reconcile layer. It also reads each branch's own config, while the board gate should use only the current worktree's root config. Suggestion: load_config passes `board` through, with at most a type check. Strict validation (URL form, no userinfo/query, trailing-slash normalisation) moves to a single board-config reader in outbox.py or board_http.py, which warns and disables. Right now there are two readers, `outbox.enabled(root, cfg)` and `board_http.board_config(root)`. Make it one.

- **warning: "outbox.py is the only code that touches outbox.jsonl" conflicts with the shipper doing compaction and reading and removing by id** (plan Decision 2 (API list) vs Decision 3 ('Compaction (shipper only)') and Decision 7 steps 3/5/7)

  The listed outbox.py API has only `append`. Reading pending lines, quarantining unparseable lines to outbox.rejected.jsonl, removing by id under the lock, rewriting through tmp + os.replace, and the read-modify-write of `outbox.state` (shared by the snapshot dedupe and the shipper) all happen in board_ship.py. That leaves two modules holding the path and lock protocol. Add `read_pending(root)`, `remove(root, ids, rejected=…)` and `update_state(root, fn)` to outbox.py, so board_ship.py and board_answers.py go through it. Also say explicitly that the snapshot dedupe check, the append and the last_snapshot update happen in one lock-held section.

- **warning: Best-effort coverage leaves out item_state.Error and subprocess failures** (plan Decision 3 ('any OSError, missing fcntl or invalid event'); scripts/item_state.py:1006-1007 (scan raises Error on a speclane/ lane worktree), :255-258 (config errors))

  `outbox.py snapshot` runs scan(), which raises st.Error on a lane worktree and on config errors. The item_records.write() hook also calls load_config and git. If only OSError is caught, the CLI exits non-zero and the hook raises after the record commit succeeded, so the caller sees a failure for a record that was written. Catch Exception (not BaseException) at the append and snapshot boundary, print the one warning, and return 0.

- **suggestion: `branch.gone` is computed before this run ships pending snapshots, so it can carry a stale tip** (plan Decision 7 steps 2 and 5; agent-board snapshots.ts:233-244 (isGone by tip))

  If a branch was deleted after a newer snapshot was appended but before it shipped, step 2 emits `branch.gone` with the older `shipped` tip. The same batch then ships the newer snapshot, the board's winner is newer than the gone tip, and the card isn't marked gone. It heals on a later run only if the shipped entry is re-added after the gone entry is dropped, and that order isn't specified. Use the newest tip among `shipped` and the pending snapshots for that (item, branch), or emit gone after step 5.

- **suggestion: The skill and static-test changes the plan implies aren't listed** (tests/static_test.py:142-147 (status allowed-tools and read-only), :271-279 (asserts the exact §3e loop text '§3a, §3b, the stop checks below, then §3c'); skills/next/SKILL.md §1 ('the inbox changes nothing'); docs/runbook.md ('/speclane:status … changes nothing'))

  Adding a0 means editing §3e's loop definition, otherwise `--until` passes skip the import, and that breaks test_next_until_finalize. Changing the status skill's read-only note needs a matching update to test_status_skill_is_read_only and to the frontmatter `description: … Read-only.`. The runbook's status line and the 'inbox changes nothing' sentence in next §1 also need updating. Add tests/static_test.py and these lines to the File Structure and to the SPEC-003, SPEC-006 and SPEC-008 files lists.

- **suggestion: Rollout needs a principal-mapping step and URL normalisation** (agent-board src/auth.ts:187-194 (unmapped svc → 403 unmapped_principal), src/grants.ts holds(); answers.ts:43-45 (thread_url from url.origin))

  A service token must be mapped to a person on the board, or every request gets 403 `unmapped_principal`, not only `forbidden` at ingest. The rollout and runbook steps should include the mapping and the `ingest` grant on `<repo>/`. Decision 1 also allows a trailing `/` on url. Strip it before building `/v1/ingest` (the board routes on exact `path === '/v1/ingest'`) and before the `thread_url` prefix check, or every thread link gets dropped.

- **suggestion: Repo normalisation must strip the whole userinfo, including a password or token** (plan Decision 4 ('scheme, user, port … removed'))

  `https://user:ghp_xxx@github.com/o/r.git` is a common remote form. Say that all userinfo (`user:password@`) is removed, and add a test, so a token in a remote URL can never reach the `repo` field, the outbox or the board.

- **suggestion: Version the outbox.state file** (plan Decision 7 step 7)

  outbox.state is a new persistent cursor with several keys (shipped, last_snapshot, inflight, last_ship). Add `"v": 1` and say how an unreadable or unknown-version file is handled (start empty and warn). A later change to the key format (for example tab-joined keys) then has a migration path.

- **suggestion: Fix the board line citations** (agent-board src/speclane/ingest.ts:14-15 (MAX_EVENTS/MAX_BYTES), :84 (too_large on renderFeedBody))

  The plan cites ingest.ts:13-14 for the limits and ingest.ts:77 for `too_large`. At 5e5aae2 they are lines 14-15 and 84. The values are right: 500, 1,000,000, and MAX_BODY 10,000 code points at events.ts:43. The board's event `ID_RE` is `[A-Za-z0-9._:-]{1,128}` (event-v1.ts:24), not 64 hex. The 64-hex rule is speclane being stricter than the board, which is fine, but say so in the amendment.

## code-quality review (general-purpose)

Verdict: APPROVE_WITH_CHANGES

- **critical: urllib follows redirects and forwards the CF-Access secret to the redirect target** (plan Decision 7 step 4/6, Key Interfaces board_http.request; CPython urllib.request.HTTPRedirectHandler.redirect_request)

  Decision 7 relies on urllib and treats 'a non-JSON 200 (an Access login page)' as 401, which implies redirects are followed. The stock HTTPRedirectHandler copies every header except content-length/content-type onto the new Request (`newheaders = {k: v for k in req.headers if k.lower() not in CONTENT_HEADERS}`), with no same-origin check. So CF-Access-Client-Id/Secret go to whatever host a 301/302/303 points at, whether that is the Access team domain or an attacker. It also turns the POST into a GET. board_http should install an opener whose redirect handler refuses every redirect, and map any 3xx to the 'auth' kind. Add a fake-board test where /v1/ingest returns 302 to a second local server and assert that server never sees the headers.

- **warning: The service token goes to whatever URL the checked-out branch's committed config names** (plan Decision 1; scripts/item_state.py:252 load_config(root))

  Credentials come from the user's environment, but `board.url` comes from `.claude/speclane.json` on the current checkout. Checking out a contributor's branch (or a worktree of one) and running /speclane:next sends the Access secret to that branch's URL. It also imports 'answers' from that host, which ADR-0005 treats as a security control. Bind the credentials to an origin outside the repo. For example, send them only when `SPECLANE_BOARD_URL` (env) equals cfg url or its origin, or keep a per-user allowlist. Otherwise skip with the 'no credentials' warning. Record this in the ADR amendment's trust boundary.

- **warning: Same-tip state flip-flop is dropped by the board as a duplicate id, so the board shows stale state** (plan Decision 5 ('A worktree's uncommitted approvals show in state while tip is the committed tip'); agent-board src/speclane/ingest.ts checkAndApply/isStored)

  An id hashes data plus tip, and the board drops any already-stored (repo,id) before applySnapshot. With uncommitted worktree edits the state can go A → B → A on one tip, for example approving a spec and then reverting it, or answering a question by hand and then undoing it. The third snapshot has A's id, so the board ignores it and B stays the winner until the next commit. The local `last_snapshot` dedupe does not suppress it (last is B), but ingest does. The plan acknowledges uncommitted state but not this case. Fix: hash a digest of the item's dirty worktree content (reconcile already reports `dirty`, item_state.py:796) into the item.state content, or add a monotonic 'observed' counter to the content when the tree is dirty. Test: A, B, A on one tip, ship each time, and assert that the fake board's winner is A.

- **warning: Answer import can attach another question's answer (Q ids are not unique across branches or over time)** (plan Decision 10; agent-board src/speclane/answers.ts answers()/currentThread (snapshots.ts currentThread: open thread else most recently closed); scripts/item_state.py:717)

  /v1/answers is keyed by (repo,item,question), with no branch. currentThread falls back to the most recently closed thread. Speclane's `Qn` numbering is per questions.md file (item_records.py finalize: max+1), so branch A's Q3 and branch B's Q3 can be different questions. A Qn can also be reused after a redo or rewrite. The importer would write A's answer into B's file, or an old closed thread's answer into a new question. Mitigations: require `thread_opened_at` ≥ the entry's `(phase, date)`; compare the local entry text with the thread text from `/v1/questions` (it returns `text`); or include the branch in the thread lookup (board change). At minimum, accept only answers newer than the local entry's date.

- **warning: Importer must refuse when the item is further on another branch, on a lane branch, or with a dirty questions.md** (plan Decision 10 'Commit'; scripts/item_records.py:239,312,327 (elsewhere checks), item_records.py:95-124 commit_writes, :387 on_lane_branch)

  Every existing record writer refuses to commit when `st.elsewhere()` finds a copy further on another branch ('recording here would fork the item's records'). The importer should follow the same pattern, and also skip `speclane/*` and detached HEAD. Separately, commit_writes writes the re-read working file and commits it with `--only`, so a person's uncommitted hand edits to questions.md (for example their own answer to Q2) land in a commit titled 'import board answers'. Either refuse with a warning when questions.md differs from HEAD, or apply the edit to the HEAD blob and leave other hunks unstaged. Tests are needed for both cases.

- **warning: Snapshot RMW on outbox.state is not specified to hold the lock; shipper and snapshot writer both mutate it** (plan Decision 5 'No duplicate appends', Decision 7 step 7)

  `last_snapshot` is written by `outbox.py snapshot` (any worktree), and `shipped`, `inflight` and `last_ship` by the shipper. Decision 7 says the shipper writes outbox.state under the lock, but Decision 5 does not say the dedupe check, append and state update happen in one locked section. Without that, a snapshot run can overwrite the shipper's `shipped` update, or the reverse (lost update), which breaks branch.gone. Specify one locked read-check-append-update in outbox.append for snapshots, with every outbox.state write going through a single helper that re-reads under the lock. Also drop `inflight`: Decision 7 itself says the cursor never needs to be exact, and nothing reads it.

- **warning: `shipped` tip must only move forward, or branch.gone will not mark the card gone** (plan Decision 7 steps 2 and 7; agent-board snapshots.ts isGone)

  The board's isGone with a tip is: gone iff the winner's tip equals g.tip or the winner's tip_time ≤ snapshot_tips[g.tip]. If `shipped` records the tip of any accepted item.state, and an older snapshot is accepted later (backfill, or one sent after a newer one from another run), branch.gone carries the older tip. Then winner.tip_time > that tip's time, so the card is never marked gone. Update `shipped[item\tbranch]` only when the accepted snapshot's (tip_time, at, id) is newer than the stored one, and test that case. Related gap: a branch deleted before its first snapshot shipped still has pending snapshots and never gets a branch.gone. Have step 2 also consider pending snapshots for branches with no ref.

- **warning: scan() error rows produce invalid item names and would warn on every run** (scripts/item_state.py:1060-1065 scan_tree_safe; plan Decision 5 ('errors of an error copy go into why'))

  A branch whose config fails to load yields `item='(<branch>)'`. That fails `^[a-z0-9][a-z0-9-]*$`, so Decision 4's validation drops it with the one warning on every /speclane:next and /speclane:status. The snapshot builder should skip these rows silently. Similarly, scan() raises Error from a lane worktree (item_state.py:1006-1007), and `outbox.py snapshot` must catch that and stay exit 0. The importer and item_records hook need to skip `speclane/*` branches and detached HEAD (item_records.py:387 has on_lane_branch).

- **warning: SPEC-005 is too large for one commit and mixes the high-risk execute skill edit with shipper core** (plan Specification Breakdown SPEC-005; .claude/speclane.json highRisk [workflows/execute.js, skills/execute/SKILL.md])

  SPEC-005 bundles board_http (error mapping, redirects, credentials), the fake board (a port of ingest, validators, limits and the guard), batching, the retry table, the cursor, compaction, branch.gone, and wiring into next plus the high-risk execute SKILL.md. Acceptance for that is hard to check in one converge round. Suggested split: (a) board_http plus fake_board with contract tests; (b) board_ship core (read, batch, apply, rejected file, crash re-send); (c) branch.gone plus the `shipped` cursor; (d) skill wiring, with the execute SKILL.md paragraph as its own spec so finalize's cross-model verify targets just that commit. Do the same for SPEC-003: keep the builder separate from the next/status wiring. SPEC-008 (docs) need not depend on P2 SPEC-007; let it depend on 006 and be updated if 007 lands.

- **suggestion: Follow the -I sys.path pattern and keep the status read-only static test honest** (scripts/item_records.py:59-60; tests/static_test.py:142-147)

  `python3 -I` removes the script's directory from sys.path. New scripts that import outbox, item_state or board_http must do `sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))` as item_records does. test_status_skill_is_read_only asserts allowed-tools == [Read, Bash] and its comment says it 'writes nothing in the repo'. The plan's status change keeps those tools, but the test comment, the skill `description:` frontmatter ('Read-only.', line 3) and the §15 note all need updating, and the test should assert the new outbox.py line. The plan mentions only the note.

- **suggestion: item.phase.recorded needs the full sha, and write() only has the short one** (scripts/item_records.py:121, :210-211)

  commit_writes returns `rev-parse --short HEAD`. Decision 4 hashes the full sha, and backfill uses `git log -1 --format=%H -- <record>`, so live and backfilled ids only match if write() also resolves the full sha. Otherwise every backfill duplicates the feed. Add a test that the live and backfill ids match for the same record.

- **suggestion: Capture the tip before the scan, and use sub-second `at`** (plan Decision 5 tip/tip_time; Decision 2 now())

  Reading `refs/heads/<b>` after the scan can label older data with a newer tip if another worktree commits in between. Reading it before the scan errs the safe way, because the next commit corrects it. `now()` at whole seconds makes two snapshots of one tip in the same second tie on `at`, so the board picks by id, which is effectively random. The board's ISO_TIME_RE accepts fractional seconds (event-v1.ts), so write milliseconds.

- **suggestion: Sanitiser and validation gaps worth closing** (plan Decision 10 Sanitise; agent-board snapshots.ts isValidSnapshot (MAX_TIP_SKEW_MS))

  (1) Strip or escape bidi and zero-width controls (U+202A-202E, U+2066-2069, U+200B-200F) and other Cc/Cf characters in imported values: they can hide text in questions.md and in the agent's view. (2) The thread_url prefix check should normalise `board.url` (trailing '/') and also require that the remainder is digits only. (3) Local validation omits the board's `tip_time ≤ now + 24h` rule, so a commit with a future date is sent and rejected for good. Mirror it, or at least document it. (4) Question texts in item.state go to the board even with redactAnswers. Note that in docs/config.md.

- **suggestion: Test list to make the fake-board approach sufficient** (plan Decision 12; tests/run.sh (unittest discover -s tests/scripts))

  The fake board plus a one-off tsx contract run is adequate if the tests cover: concurrent appends from two processes during compaction (no lost lines); lock timeout drops with one warning; a crash after POST and before apply re-sends with no board duplicates; a batch_limit split; a 302 not followed; an HTML 200 treated as auth; no `.git/speclane` created and no socket opened when `board` is unset (existing item_records tests unchanged); credential values never in stdout/stderr; sanitiser vectors (U+2028, \x85, `\n- [ ] Q9`) leaving `open_questions` unchanged; file-wins; the flip-flop and `shipped`-regression cases above. Also freeze a few golden events (id, envelope, rendered body length with non-ASCII) as fixtures, so the tsx contract check and any later board-side test use the same vectors.

## Consolidated Action Items

### 🔴 Critical (Must Address)

- An imported board answer can record a finalize pass as `by: human` before you see it (architecture)
- Answers are fetched per (repo, item, question id), but Q ids aren't unique across branches or time, so a stale or foreign answer can be imported (architecture)
- urllib follows redirects and forwards the CF-Access secret to the redirect target (code-quality)

### 🟡 Warnings (Should Address)

- Answer import has no `elsewhere` guard, so it can fork records on a branch that is behind (architecture)
- item_state doesn't expose open questions (ids or text), so the snapshot builder and importer depend on fields that don't exist (architecture)
- An item.state that returns to an earlier state at the same tip is deduplicated by the board, which then keeps showing the stale state (architecture)
- Validating `board` inside load_config makes a bad board key break the inbox, reconcile and every record writer (architecture)
- "outbox.py is the only code that touches outbox.jsonl" conflicts with the shipper doing compaction and reading and removing by id (architecture)
- Best-effort coverage leaves out item_state.Error and subprocess failures (architecture)
- The service token goes to whatever URL the checked-out branch's committed config names (code-quality)
- Same-tip state flip-flop is dropped by the board as a duplicate id, so the board shows stale state (code-quality)
- Answer import can attach another question's answer (Q ids are not unique across branches or over time) (code-quality)
- Importer must refuse when the item is further on another branch, on a lane branch, or with a dirty questions.md (code-quality)
- Snapshot RMW on outbox.state is not specified to hold the lock; shipper and snapshot writer both mutate it (code-quality)
- `shipped` tip must only move forward, or branch.gone will not mark the card gone (code-quality)
- scan() error rows produce invalid item names and would warn on every run (code-quality)
- SPEC-005 is too large for one commit and mixes the high-risk execute skill edit with shipper core (code-quality)

### 🟢 Suggestions

- `branch.gone` is computed before this run ships pending snapshots, so it can carry a stale tip (architecture)
- The skill and static-test changes the plan implies aren't listed (architecture)
- Rollout needs a principal-mapping step and URL normalisation (architecture)
- Repo normalisation must strip the whole userinfo, including a password or token (architecture)
- Version the outbox.state file (architecture)
- Fix the board line citations (architecture)
- Follow the -I sys.path pattern and keep the status read-only static test honest (code-quality)
- item.phase.recorded needs the full sha, and write() only has the short one (code-quality)
- Capture the tip before the scan, and use sub-second `at` (code-quality)
- Sanitiser and validation gaps worth closing (code-quality)
- Test list to make the fake-board approach sufficient (code-quality)

Merged duplicates: the same-tip A→B→A dedupe, the cross-branch question-id reuse and the missing `elsewhere` guard were raised by both reviewers; each is one item in revision 2.

## Open Questions

- (architecture) Should a board answer ever be allowed to close a question owned by a human gate (the finalize `unverified` accept, or an ask-tier `decision` question)? Or should those always be answered in the file?
- (architecture) Should item.state snapshots show uncommitted worktree state at all? That is the root of the same-tip A→B→A dedupe problem.
- (architecture) When a question id is reused across branches or after a redo, should the importer require the board thread to be open and newer than the question's date?
- (code-quality) Should credentials be bound to a board origin set outside the repo (env), so a branch's committed `board.url` cannot redirect the service token?
- (code-quality) For answer import, is it acceptable to require `thread_opened_at` (or thread text) to match the local entry, given that Q ids repeat across branches and the board keys threads only by (repo, item, question)?
- (code-quality) Should an invalid `board` key fail load_config (and so every speclane command, matching the existing `flows` strictness), or only disable the board with a warning, which fits the best-effort principle better?
- (code-quality) Does /speclane:next run the import step a0 on every pass of the --until loop, or only at entry? The plan places it before §3a, but the loop restarts at §3a.
