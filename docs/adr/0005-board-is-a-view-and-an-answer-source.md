# ADR-0005: An optional board is fed from a local event outbox; only question answers come back

- **Status:** Proposed (2026-12-07)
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
   - **Who writes:** only the code that already writes the record: `scripts/item_records.py` (phase records), the script that appends a question, `/speclane:next` when it imports an answer, and `/speclane:execute` (run summary; wave and lane events once parallel lanes ship).
   - **Best effort:** a failed append prints one warning and never fails the writer.
   - **Without `board` in `.claude/speclane.json`:** no outbox is written and no network call is made. Events can be rebuilt later from the records (decision 4), so nothing is lost by not writing them.

3. **Event format, version 1.** One JSON object per line:

   ```json
   {"v": 1, "id": "<sha256 hex>", "at": "2026-12-07T21:04:05Z",
    "repo": "github.com/logdin/speclane", "branch": "claude/next-inbox-3a",
    "item": "calc", "type": "item.phase.recorded",
    "data": {"phase": "finalize", "exit": "pass", "attempt": 1, "commit": "0a626e6"}}
   ```

   - **`id`** is deterministic: the hash of `repo`, `item` and a per-type key (phase and attempt, question id, run id, lane and merge sha). Re-emitting the same fact gives the same id, so consumers deduplicate on it.
   - **`repo`** is the normalised `origin` URL (no scheme, user or `.git`), so clones of one repo on different machines agree.
   - **Types in v1:** `item.phase.recorded`, `item.waiting` (`data.on`: `human` or `agent`, plus what for), `question.asked`, `question.answered`, `run.summary`, `lane.started`, `lane.merged`, `lane.conflict`.
   - **Compatibility:** consumers ignore unknown types and unknown fields. Adding either stays `v: 1`. Removing or changing the meaning of a field is `v: 2`.

4. **Shipping is a separate, opt-in step.**
   - `scripts/board_ship.py` sends pending events in batches to the board's ingest endpoint and records the last shipped line in `<common-dir>/speclane/outbox.state`. It retries on the next call, and compacts shipped lines.
   - `/speclane:next` and `/speclane:execute` run it at the end, as a non-fatal step. It can also be run by hand.
   - `board_ship.py --backfill <item>` rebuilds events from an item's records on the current branch, for a board configured after the work started.
   - **Credentials** come from the environment (for the agent board, a Cloudflare Access service token). They are never written to `.claude/speclane.json`.

5. **Only question answers are read back.** This is the amendment to ADR-0003 decision 4.
   - When `/speclane:next` processes an item with open questions, it asks the board for answers to those question ids.
   - It accepts an answer only from a principal that the board reports as holding the post grant on that item's channel. An answer is text an agent will act on, so it gets the same trust rule as posting.
   - It writes the answer into `questions.md` and commits it. The entry keeps the design §4.4 checklist line unchanged. Under it, `/speclane:next` adds one indented continuation line with `answered_by`, `answered_at`, `source: board` and the thread link:

     ```markdown
     - [x] Q3: Which region? (spec, 2026-12-07) → us-west
       answered_by: oidc:…:sub · answered_at: 2026-12-07T21:04Z · source: board · <thread url>
     ```

     The continuation line is optional and is written only for board imports. A reader that doesn't know it must ignore indented lines under an entry.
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
| **Outbox feeding an optional board; answers read back (chosen)** | One outbox writer per record writer, a shipper, two endpoints | A public event format (v1) | When people outside git must change state, not just watch and answer |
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
- **The local status view stays.** `/speclane:status` (plan phase 5) still works with no board. Publishing to a board is an option on top.

## Open questions

- **Q13:** Should `question.answered` events carry the answer text, or only a link? Text makes Slack digests readable. A link keeps sensitive answers inside the repo. Leaning: text, with a per-project `board.redactAnswers` switch.
- **Q14:** Do several clones of one repo shipping the same events need ordering beyond `at`? Leaning: no. Ids deduplicate, and consumers sort by `at`, then `id`.

**Revisit when**

- people outside git must change item state (approve, waive, drop), not just watch and answer;
- parallel sessions on different machines need to claim items (Q8);
- a team runs speclane where the outbox's location in the common dir isn't shared, for example separate clones per agent.
