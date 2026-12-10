#!/usr/bin/env python3
"""speclane board shipper (ADR-0005 decision 4): send the outbox to the board's POST /v1/ingest.

1. Read the pending events under the outbox lock, then release it. Pending item.state events for one
   (item, branch) are compacted to the winner by (tip_time, at, id); the losers are removed unsent,
   because the board would keep the winner anyway.
2. POST batches of at most 400 events and 900,000 bytes (compact UTF-8 JSON), without the lock; the
   board's limits are 500 and 1,000,000 (agent-board ingest.ts:14-15).
3. Apply each response through outbox.remove, by id: accepted ids go; `retry: false` rejections move to
   outbox.rejected.jsonl; `retry: true` stays; `batch_limit` goes in the next batch of this run; `forbidden`
   stops the run with one warning. Any HTTP failure (board_http.BoardError) stops the run with everything kept.

The outbox only holds events not yet accepted, so a crash between a POST and its apply re-sends them, and
the board's idempotency on (repo, id) makes that a no-op.

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/board_ship.py
Prints one JSON summary {"sent", "accepted", "rejected", "kept", "gone"} (plus "warning" when the run
stopped early), or {"skipped": "no board" | "no credentials"}. Exits 0, or 2 on bad arguments.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_http  # noqa: E402
import item_state as st  # noqa: E402
import outbox  # noqa: E402

BATCH_EVENTS, BATCH_BYTES = 400, 900_000
FORBIDDEN = 'this token has no ingest grant for {repo}/, or is not mapped to a person on the board'


def size(e):
    return len(outbox.line(e).encode('utf-8'))


def snapshot_order(e):
    """ADR-0005's winner order for item.state: (tip_time, at, id), compared as instants."""
    low = outbox.parse_time('0001-01-01T00:00:00Z')
    return (outbox.parse_time((e.get('data') or {}).get('tip_time')) or low, outbox.parse_time(e.get('at')) or low,
            str(e.get('id')))


def key_of(e):
    return f'{e.get("item")}\t{e.get("branch")}'


def compact(events):
    """-> (events to send, ids of losing item.state events)."""
    best = {}
    for e in events:
        if e.get('type') == 'item.state':
            k = key_of(e)
            if k not in best or snapshot_order(e) > snapshot_order(best[k]):
                best[k] = e
    keep = {id(e) for e in best.values()}
    send = [e for e in events if e.get('type') != 'item.state' or id(e) in keep]
    losers = [e['id'] for e in events if e.get('type') == 'item.state' and id(e) not in keep]
    return send, losers


class Run:
    def __init__(self, root, cfg, creds):
        self.root, self.cfg, self.creds = root, cfg, creds
        self.summary = dict(sent=0, accepted=0, rejected=0, kept=0, gone=0)
        self.warning = None
        self.reached = False
        self.accepted_events = []

    def stop(self, why):
        self.warning = self.warning or why
        outbox.warn(why)

    def post(self, batch):
        """POST one batch -> (accepted ids, [(event, rejection)]) or None when the run must stop."""
        self.reached = True
        self.summary['sent'] += len(batch)
        try:
            resp = board_http.request(self.cfg, self.creds, 'POST', '/v1/ingest', body={'events': batch})
        except board_http.BoardError as e:
            hint = {'auth': f' (check {board_http.ENV_URL}/CLIENT_ID/CLIENT_SECRET and the token\'s mapping on the board)',
                    'client': ' (a speclane bug: please report it)'}.get(e.kind, '')
            self.stop(f'board ingest failed, everything kept: {e}{hint}')
            return None
        acc, rej = resp.get('accepted'), resp.get('rejected')
        if not isinstance(acc, list) or not isinstance(rej, list):
            self.stop('board ingest answered without accepted/rejected lists; everything kept')
            return None
        by_id = {e['id']: e for e in batch}
        out = []
        for r in rej:
            if not isinstance(r, dict):
                continue
            ev = by_id.get(r.get('id'))
            if ev is None and isinstance(r.get('index'), int) and 0 <= r['index'] < len(batch):
                ev = batch[r['index']]                    # a rejection without an id: matched by index
            if ev is not None:
                out.append((ev, r))
        return [i for i in acc if i in by_id], out

    def ship(self, events):
        """Send events in batches; apply each response. -> False when the run stopped early."""
        queue = list(events)
        while queue:
            batch, total = [], 0
            while queue and len(batch) < BATCH_EVENTS and total + size(queue[0]) <= BATCH_BYTES:
                total += size(queue[0])
                batch.append(queue.pop(0))
            res = self.post(batch)
            if res is None:
                self.summary['kept'] += len(batch) + len(queue)
                return False
            accepted, rejections = res
            final, again, forbidden = [], [], None
            for ev, r in rejections:
                if r.get('retry') is False:
                    final.append((ev, str(r.get('reason') or 'rejected')))
                elif r.get('reason') == 'batch_limit':
                    again.append(ev)
                else:
                    if r.get('reason') == 'forbidden':
                        forbidden = ev
                    self.summary['kept'] += 1
            done = set(accepted) | {ev['id'] for ev, _ in final} | {ev['id'] for ev, _ in rejections}
            unanswered = [ev for ev in batch if ev['id'] not in done]   # the board answered nothing for these: keep
            self.summary['kept'] += len(unanswered)
            outbox.remove(self.root, accepted, rejected=final)
            self.summary['accepted'] += len(accepted)
            self.summary['rejected'] += len(final)
            acc = set(accepted)
            self.accepted_events += [ev for ev in batch if ev['id'] in acc]
            self.applied(batch, acc)
            if forbidden is not None:
                self.summary['kept'] += len(again) + len(queue)
                self.stop(FORBIDDEN.format(repo=forbidden.get('repo')))
                return False
            if again and not accepted and not final:     # no progress: never loop on the same events
                self.summary['kept'] += len(again) + len(queue)
                self.stop('board ingest made no progress (batch_limit); everything kept')
                return False
            queue = again + queue
        return True

    def applied(self, batch, accepted):
        """Hook after each applied response (the shipped record, SPEC-008)."""

    def run(self):
        events, bad = outbox.read_pending(self.root)
        if bad:
            outbox.remove(self.root, [], rejected=[(l, 'unparseable') for l in bad])
            self.summary['rejected'] += len(bad)
        send, losers = compact(events)
        if losers:
            outbox.remove(self.root, losers)
        big = [e for e in send if size(e) > BATCH_BYTES]
        if big:
            outbox.remove(self.root, [], rejected=[(e, 'too_large') for e in big])
            self.summary['rejected'] += len(big)
        self.ship([e for e in send if size(e) <= BATCH_BYTES])
        return self.finish()

    def finish(self):
        if self.reached:
            s = self.summary
            outbox.update_state(self.root, lambda state: state.update(last_ship=dict(
                at=outbox.now(), accepted=s['accepted'], rejected=s['rejected'], kept=s['kept'])))
        out = dict(self.summary)
        if self.warning:
            out['warning'] = self.warning
        return out


def main(argv):
    if argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        root = st.repo_root()
        cfg = outbox.board_config(root)
        if cfg is None:
            out = dict(skipped='no board')
        else:
            creds = board_http.credentials(cfg)
            if creds is None:
                out = dict(skipped='no credentials', warning=board_http.missing_credentials(cfg))
            else:
                out = Run(root, cfg, creds).run()
    except Exception as e:                            # noqa: BLE001 - never fails the caller
        outbox.warn(e)
        out = dict(skipped=outbox.one_line(str(e))[:300])
    print(json.dumps(out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
