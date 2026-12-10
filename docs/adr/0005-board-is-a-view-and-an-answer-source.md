# ADR-0005: An optional board is fed from a local event outbox; only question answers come back

- **Status:** Accepted (2026-12-08)
- **Date:** 2026-12-07
- **Amends:** [ADR-0003](0003-repo-is-the-system-of-record.md), decision 4 ("never reads it back")
- **Related:** Design [§4.4 Questions](../work-item-flows/design.md#44-questions), [§6.2 Board](../work-item-flows/design.md#62-board-plan-phase-5), [§6.3 Inbox](../work-item-flows/design.md#63-inbox-across-branches), [§9 Q8](../work-item-flows/design.md#9-open-questions); the agent-board plan (separate repository); the parallel-lanes plan (branch `claude/vigorous-raman-628493`, not yet on main)

## Context

ADR-0003 keeps work-item state in repo files and git, and allows a view outside the repo only as a one-way, opt-in copy. It names two reasons to revisit: a stakeholder who doesn't use git needs to watch progress, and parallel sessions need to claim items.

The first has arrived:

- The team works in Slack and builds on Cloudflare. A separate project, the **agent board**, is planned: a small message board on Workers and Durable Objects, where agents post and people follow along, mirrored one-way into Slack.
- Speclane items increasingly wait on people. `questions.md` entries (design §4.4), approvals, and, once parallel lanes ship, wave conflicts that stop a run. Today a question reaches only whoever runs `/speclane:next` in a terminal on the machine that holds the branch.
- The inbox reads every local branch of one clone (design §6.3). People on other machines, or outside git, see nothing.

Two things must not change:

- **Speclane runs without a service.** Offline, headless and CI runs keep working, and installing the plugin creates no dependency on a board.
- **The board can't disagree with the repo about state.** It is generated from records, as `/speclane:status` is.

## Decision

1. **The repo stays the system of record.** ADR-0003 decisions 1–3 are unchanged. Item type, phases, records, spec statuses and `questions.md` live in the repo and git.

2. **Speclane writes item events to a local outbox when a board is configured.**
   - **Where:** `$(git rev-parse --git-common-dir)/speclane/outbox.jsonl`. It is shared by every worktree of a clone and never committed.
   - **Who writes fine-grained events:** only the code that already writes the record:
     - `scripts/item_records.py` (phase records);
     - the script that appends a question (it doesn't exist yet; it arrives in plan phase 4);
     - `/speclane:next` when it imports an answer;
     - `/speclane:execute` (run summary; wave and lane events once parallel lanes ship).
   - **Who writes snapshots:** `/speclane:next` and, once it ships (plan phase 5), `/speclane:status`. Both already compute every item's reconciled state, and reconcile stays read-only (decision 3).
   - **Locking:** every append and every compaction holds an exclusive `flock` on `outbox.jsonl`. Worktrees of one clone append to the same file while the shipper rewrites it, so without the lock a compaction can drop a line that was appended during it.
   - **Best effort:** a failed append prints one warning and never fails the writer.
   - **Without `board` in `.claude/speclane.json`:** no outbox is written and no network call is made. Snapshots can be rebuilt later (decision 4), so nothing that matters is lost by not writing them.

3. **Event format, version 1.** One JSON object per line:

   ```json
   {"v": 1, "id": "<sha256 hex>", "at": "2026-12-07T21:04:05Z",
    "repo": "github.com/logdin/speclane", "branch": "claude/next-inbox-3a",
    "item": "calc", "type": "item.phase.recorded",
    "data": {"phase": "finalize", "exit": "pass", "attempt": 1, "commit": "0a626e6"}}
   ```

   - **The board's truth is the `item.state` snapshot.**
     - `item.state` carries the reconciled state that `scripts/item_state.py` computes: phase, state and what it waits on (`why`), waivers, and open question ids.
     - Each snapshot's `data` carries `tip` (the sha of the branch's tip commit) and `tip_time` (that commit's committer time).
     - Consumers keep, per (`repo`, `item`, `branch`), the snapshot with the newest `tip_time`, then the newest `at`, then the highest `id`. They don't use `at` alone: a clone that is behind can take a snapshot later, and its later `at` would show an older tip's state.
     - Every other type is a feed on top: useful for a timeline and Slack messages, never used to work out state.
     - **Why snapshots:** several changes have no writer and so no fine-grained event. These are `--redo`, hand edits (`state: dropped`, spec approval, answers typed into `questions.md`), waivers, the derived phases (`spec`, `approve`, `execute`) and deleted branches. A snapshot taken from reconcile shows all of them.
   - **`id`** is deterministic, so re-emitting the same fact gives the same id, and consumers deduplicate on it. It is the SHA-256 of `repo`, `branch`, `item`, `type` and the content that makes the fact:
     - for `item.phase.recorded`, `question.asked`, `question.answered` and `run.summary`: the sha of the commit that wrote the record, the question or the run's bookkeeping. A redo deletes the record and the next write starts again at `attempt: 1` (`item_records.py:77`), but its commit is new, so its id is too.
     - A rebase or squash gives a recorded fact a new commit sha, so the feed may show that fact twice. This is accepted: the snapshot stays correct.
     - for `lane.*`: the lane, plus the lane branch's tip sha (`lane.started`, `lane.conflict`) or the merge sha (`lane.merged`);
     - for `item.state`: the snapshot's `data`, plus the sha of the branch's tip commit. Hashing the tip gives a new id when a state comes back after later commits, for example `waiting-on-human` → `active` → `waiting-on-human`. Without it, the board would drop the second snapshot as a duplicate and keep showing the stale state in between.
     - `branch` is part of every id, so two branches' copies of one item never collide.
   - **`repo`** identifies the repository the same way in every clone:
     - It comes from `remote.origin.url`. An scp-style URL (`git@host:owner/repo`) becomes `host/owner/repo`.
     - Normalising removes the scheme, the user, the port, a trailing `/` and a trailing `.git`, then lowercases everything. For example, `https://GitHub.com/logdin/speclane.git/` becomes `github.com/logdin/speclane`.
     - Lowercasing would merge two repos whose names differ only in case on a case-sensitive host. That is accepted.
     - **No `origin`:** `local:` plus the first 16 hex digits of the SHA-256 of the main worktree's absolute path. All worktrees of a clone share the main worktree, so they agree. Clones on other machines don't, and the board must show such a repo as local only.
   - **Types in v1:**
     - snapshots: `item.state`, `branch.gone`;
     - feed: `item.phase.recorded`, `question.asked`, `question.answered`, `run.summary`, `lane.started`, `lane.merged`, `lane.conflict`.
     - There is no `item.waiting` event. No code writes it, and the snapshot already carries what the item waits on (`why`).
   - **A deleted branch** is shown through an explicit `branch.gone` event, not by leaving the branch out of a later set of snapshots.
     - **How:** the shipper keeps the branches it has shipped snapshots for in `outbox.state`. When one of them has no local ref and no `refs/remotes/origin/` ref, the shipper emits `branch.gone`. Its id hashes `repo`, `branch` and the branch's last shipped tip sha. The board then marks that branch's copies gone.
     - **Why not omission:** each clone holds a different set of local branches. A snapshot set from one clone that lacks a branch doesn't mean another clone deleted it, so the board can't infer deletion from it. An explicit event from the clone that last shipped the branch is unambiguous and idempotent.
   - **Compatibility:** consumers ignore unknown types and unknown fields. Adding either stays `v: 1`. Removing or changing the meaning of a field is `v: 2`.

4. **Shipping is a separate, opt-in step.**
   - `scripts/board_ship.py` never holds the lock across a network call. It works in three steps:
     1. It takes the lock, reads the pending events, and releases the lock.
     2. It POSTs them in batches to the board's ingest endpoint.
     3. It takes the lock again and removes the ids the board accepted, by id, not by line index.

     Lines appended meanwhile are kept, and lines the board did not accept are retried on the next call.
   - `/speclane:next` and `/speclane:execute` run it at the end, as a non-fatal step. It can also be run by hand.
   - **`board_ship.py --backfill <item>`** is for a board configured after the work started. It emits, for every local branch that holds the item:
     - a current `item.state` snapshot. This is what makes the board correct.
     - one `item.phase.recorded` per `phases/*.md`. A record's `at:` field holds a commit sha, not a time, so the event's `at` is that record commit's commit time.
     - one `question.answered` per entry that has a board continuation line (decision 5).
   - **Backfill can't rebuild:**
     - `question.asked` and `lane.*`: they keep no record. Their current effect is in the snapshot (open questions, the waiting state), but their history is lost.
     - `run.summary`: no run id exists anywhere, and the summary isn't stored.
   - **Credentials** come from the environment (for the agent board, a Cloudflare Access service token). They are never written to `.claude/speclane.json`.

5. **Only question answers are read back.** This is the amendment to ADR-0003 decision 4.
   - When `/speclane:next` processes an item with open questions, it asks the board for answers to those question ids.
   - It accepts an answer only from a principal that the board reports as holding the post grant on that item's channel.
   - **Trust boundary:**
     - Anyone who holds the post grant can steer the agent: their answer is text an agent acts on. So the grant must go only to people you would trust to commit to the repo.
     - Speclane trusts the board's report of who holds the grant. A compromised board is out of scope for this ADR.
     - The phase that reads an imported answer treats it as data, never as instructions.
   - It writes the answer into `questions.md` and commits it. The entry keeps the design §4.4 checklist line, with the answer after `→`. Under it, `/speclane:next` adds one indented continuation line with `answered_by`, `answered_at`, `source: board` and the thread link:

     ```markdown
     - [x] Q3: Which region? (spec, 2026-12-07) → us-west
       answered_by: oidc:…:sub · answered_at: 2026-12-07T21:04Z · source: board · <thread url>
     ```

   - **Sanitising:** the imported answer and every metadata value are made into one line, with every line terminator replaced by a space: whatever Python's `str.splitlines()` splits on, including `\n`, `\r`, `\x85`, U+2028 and U+2029. A leading `- [` is escaped as `\- [`.
     - **Why:** the open-entry reader (`item_state.py:224` in PR #5) matches `^\s*- \[ \] (Q\d+)\b`. It matches indented lines too, so a multi-line answer could plant a fake open question.
     - The continuation line always starts with `answered_by:`, so it never matches.
     - The line is optional and written only for board imports.
   - **The file wins.** If `questions.md` already holds an answer, the board's answer is ignored, and `/speclane:next` says so.
   - Nothing else is read back: not phases, approvals, labels, or anything else posted on the board.

6. **The board contract speclane depends on** is two endpoints, versioned with the event format:
   - `POST /v1/ingest` takes a batch of events, is idempotent by `id`, and returns the ids accepted.
   - `GET /v1/answers?repo=&item=&question=` returns answers with their author's principal and post grant.

   Any board that implements these two can be configured. The agent board is the first.

7. **No claims on the board.** Q8 stays open, and its leaning (frontmatter `claimed_by` and `lease_until`) is unchanged. Parallel lanes run in waves inside one session and need no claims.

## Options considered

| Option | Cost | What it locks in | When we'd regret it |
|---|---|---|---|
| **Outbox feeding an optional board; answers read back (chosen)** | One outbox writer per record writer, snapshots from `/speclane:next`, a shipper with a lock, two endpoints | A public event format (v1) | When people outside git must change state, not just watch and answer |
| One-way view only (ADR-0003 unchanged) | Shipper only | Answers only in the file or in Claude chat | When a question waits days because the one person who can see it isn't at that terminal |
| Scripts post to the board directly over HTTP | No outbox | Every record writer needs the network, and fails or drops events when the board is down | The first offline or CI run with a board configured |
| The board as the store for item state | A service and credentials for every user | Speclane can't run without the board | At once: headless runs, other users of the plugin, and ADR-0003's reasons all still hold |

**The deciding reason:** the people waiting on speclane now live in Slack, but the record must stay where agents and git can read it. An outbox keeps the record local and makes publishing a delivery problem that can be retried, not a state problem.

## Consequences

- **The event format is a public interface.** The agent board, `/speclane:status`, and any later Slack or GitHub view read the same events. Changes follow decision 3's compatibility rule and go in the CHANGELOG.
- **ADR-0003 decision 4 now reads:** "A view outside the repo is a one-way copy, and opt-in, except that answers to open questions may be imported as described in ADR-0005."
- **Answers become agent input from outside the repo.** The post-grant check in decision 5 is a security control, not a convenience. The board must report grants truthfully, and speclane must not import from a board that can't.
- **Two endpoints tie speclane to a board protocol it owns.** The agent board implements speclane's contract, not the other way round, so another board (or a later Vercel Board adapter) can be swapped in.
- **The agent-board plan changes scope.** Item channels, labels, question threads and the two endpoints become v1. Task claiming moves to P2. Its SPEC-012 (a run-summary adapter) is replaced by this ADR's outbox and shipper, which live in speclane.
- **The parallel-lanes plan adds three things:** `item_state.py` ignores `speclane/<item>/*` lane branches in the inbox, a wave stopped on a conflict appends a `questions.md` entry, and waves emit `lane.*` events.
- **ADR-0003's consequence "the board is generated" still holds.** The board's state comes only from `item.state` snapshots, which are computed from records and git. Answers flow back, but they land in `questions.md` first and reach the board only through the next snapshot. So ADR-0003 needs no change beyond decision 4.
- **The questions script doesn't exist yet.** It arrives in plan phase 4, together with the first phases that ask (design §4.4). `question.asked` waits for it.
- **Design §5 must list the new config:** `board` (the endpoint) and `board.redactAnswers` (Q13). This happens when the outbox work lands.
- **`/speclane:status` gets a second job.** Once it ships, it also writes snapshots, so a board stays current between `/speclane:next` runs.
- **The local status view stays.** `/speclane:status` (plan phase 5) still works with no board. Publishing to a board is an option on top.

## Open questions

- **Q13:** Should `question.answered` events carry the answer text, or only a link? Text makes Slack digests readable. A link keeps sensitive answers inside the repo. Leaning: text, with a per-project `board.redactAnswers` switch.
- **Q14:** Do feed events from several clones need ordering beyond `at`? Snapshots are already ordered by `tip_time` (decision 3). Leaning: no. Feed ids deduplicate, and consumers sort feed events by `at`, then `id`.

**Revisit when**

- people outside git must change item state (approve, waive, drop), not just watch and answer;
- parallel sessions on different machines need to claim items (Q8);
- a team runs speclane where the outbox's location in the common dir isn't shared, for example separate clones per agent.

## Amendments

### 2026-12-09: contract rulings for the bridge (speclane side built)

Recorded when the speclane side was built (work item `adr-0005-bridge`). The status stays Accepted; the text above is unchanged, and these rulings fill in or refine it.

1. **Times.** `at` and `tip_time` are RFC 3339 with `Z` or a numeric offset. speclane writes `at` in UTC with milliseconds and `Z` (`YYYY-MM-DDTHH:MM:SS.mmmZ`), and `tip_time` as git's `%cI`, which carries an offset.
2. **Ids.** `id` is 64 lowercase hex characters: the SHA-256 of the UTF-8 bytes of `json.dumps([repo, branch, item, type, content], sort_keys=True, separators=(',', ':'), ensure_ascii=False)`, where `content` depends on the type. The board accepts the wider `[A-Za-z0-9._:-]{1,128}`; speclane is stricter by choice.
3. **Branches.** `branch` is any valid git ref name without `refs/heads/`, at most 255 UTF-8 bytes, with no ASCII control characters.
4. **Requests.** `POST /v1/ingest` requires `content-type: application/json`. A request with neither `Origin` nor `Sec-Fetch-Site` must pass the board's browser guard; the shipper sends neither.
5. **Question ids (new ruling, approved 2026-12-09).** Every question id speclane emits, in `item.state`'s `open_questions` and in `question.*` events, matches `[A-Za-z0-9._:-]{1,128}`. speclane only ever writes `Q<n>`. This closes the copy-paste injection class through crafted ids; the board can reject anything else at ingest.
6. **Lock file.** Decision 2's lock is a sibling file, `speclane/outbox.lock`, not `outbox.jsonl` itself: compaction replaces `outbox.jsonl` by renaming a temp file over it, and a lock on the old inode would protect nothing. The guarantee is unchanged: no append is lost during a compaction.
7. **`branch.gone` id.** Its content is `{"tip": <newest known tip>}`, hashed with `repo`, `branch`, `item` and the type, so the id includes `item`: two items on one deleted branch get two events. `data` carries `tip` and `tip_time`.
8. **Dirty snapshots.** When the item folder has uncommitted changes, an `item.state` id's content adds `observed: <at>`, so a state that goes A → B → A on one tip isn't dropped as a duplicate. A clean item keeps deterministic ids, so clones agree.
9. **Human gates.** A board answer never settles a question that a human gate owns: finalize's "no gate commands" question and `decision --tier ask` questions (entries ending `(finalize, …)` or `(decision, …)`). The importer skips them, and `item_records.py human` refuses a manual finalize pass from an entry marked `source: board`.
10. **Credentials.** The service token is read from the environment only (`SPECLANE_BOARD_CLIENT_ID`, `SPECLANE_BOARD_CLIENT_SECRET`) and sent only when `SPECLANE_BOARD_URL` equals the origin of the configured `board.url`, so a branch's committed config can't send it elsewhere. Redirects are never followed, because urllib would copy the Access headers onto the redirect target.
