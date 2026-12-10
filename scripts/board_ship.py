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
4. Record each accepted item.state in outbox.state `shipped["<item>\t<branch>"]` = {tip, tip_time, at, id},
   forward only: an older snapshot accepted later never replaces a newer one.
5. branch.gone (ADR-0005 decision 3, plan Decisions 7.8 and 8): every (item, branch) in `shipped`, or with a
   pending snapshot, whose branch has neither refs/heads/<b> nor refs/remotes/origin/<b> gets one branch.gone
   with the newest tip known for it; its pending snapshots are removed unsent, and once the board accepts
   the branch.gone the `shipped` entry is dropped.

The outbox only holds events not yet accepted, so a crash between a POST and its apply re-sends them, and
the board's idempotency on (repo, id) makes that a no-op.

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/board_ship.py
  python3 -I scripts/board_ship.py --backfill <item>
      for a board configured after the work started: for every local branch holding the item (never
      speclane/*), append a current item.state, one item.phase.recorded per phases/*.md record (at = the
      record commit's time, id as the live writer makes it) and one question.answered per answer imported
      from the board (`source: board`), then ship. It can't rebuild question.asked, lane.* or run.summary.
Prints one JSON summary {"sent", "accepted", "rejected", "kept", "gone"} (plus "warning" when the run
stopped early, and "backfilled" with --backfill), or {"skipped": "no board" | "no credentials"}.
Exits 0, or 2 on bad arguments (including an item no local branch holds).
"""
import datetime
import json
import os
import re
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


def entry_order(v):
    """The same order for a `shipped` entry {tip, tip_time, at, id}."""
    low = outbox.parse_time('0001-01-01T00:00:00Z')
    return (outbox.parse_time(v.get('tip_time')) or low, outbox.parse_time(v.get('at')) or low, str(v.get('id')))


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
        """Move `shipped` forward for accepted item.state; drop it for an accepted branch.gone."""
        snaps = [e for e in batch if e['id'] in accepted and e.get('type') == 'item.state']
        gones = [e for e in batch if e['id'] in accepted and e.get('type') == 'branch.gone']
        self.summary['gone'] += len(gones)
        if not snaps and not gones:
            return

        def fn(state):
            shipped = state['shipped']
            for e in snaps:
                k, d = key_of(e), e.get('data') or {}
                new = dict(tip=d.get('tip'), tip_time=d.get('tip_time'), at=e['at'], id=e['id'])
                if k not in shipped or entry_order(new) > entry_order(shipped[k]):
                    shipped[k] = new
            for e in gones:
                k, d = key_of(e), e.get('data') or {}
                gone = dict(tip=d.get('tip'), tip_time=d.get('tip_time'), at=e['at'], id=e['id'])
                # The gone covers every entry it is not older than: its tip may be a held snapshot's, newer than shipped.
                if k in shipped and (shipped[k].get('tip') == gone['tip'] or entry_order(gone) >= entry_order(shipped[k])):
                    del shipped[k]
        outbox.update_state(self.root, fn)

    def refs(self):
        """Branch names in refs/heads and refs/remotes/origin, or None when git failed or listed no local
        branch: then nothing can be called gone, so the gone step and the holding of snapshots are skipped."""
        code, out = outbox.git(self.root, 'for-each-ref', '--format=%(refname)', 'refs/heads', 'refs/remotes/origin')
        if code != 0 or not any(r.startswith('refs/heads/') for r in out.splitlines()):
            return None
        names = set()
        for r in out.splitlines():
            for pre in ('refs/heads/', 'refs/remotes/origin/'):
                if r.startswith(pre):
                    names.add(r[len(pre):])
        return names

    def gone(self, held, live):
        """Append and ship branch.gone for every (item, branch) whose branch is gone; drop its held snapshots."""
        state = outbox.read_state(self.root)
        events, _ = outbox.read_pending(self.root)
        queued = {key_of(e) for e in events if e.get('type') == 'branch.gone'}
        known = {}
        for k, v in state['shipped'].items():
            if isinstance(v, dict) and v.get('tip'):
                known.setdefault(k, []).append(v)
        for e in held:
            d = e.get('data') or {}
            known.setdefault(key_of(e), []).append(dict(tip=d.get('tip'), tip_time=d.get('tip_time'), at=e['at'], id=e['id']))
        new = []
        for k, entries in sorted(known.items()):
            item, _, branch = k.partition('\t')
            if branch in live or k in queued:
                continue
            best = max(entries, key=entry_order)
            try:
                new.append(outbox.event(self.root, branch, item, 'branch.gone',
                                        dict(tip=best['tip'], tip_time=best.get('tip_time')), {'tip': best['tip']}))
            except outbox.Invalid as x:
                outbox.warn(f'branch.gone for {item} on {branch}: {x}')
        if new:
            outbox.append(self.root, new)
        if held:
            outbox.remove(self.root, [e['id'] for e in held])
        events, _ = outbox.read_pending(self.root)
        self.ship([e for e in events if e.get('type') == 'branch.gone'])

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
        live = self.refs()
        held = [] if live is None else [e for e in send if e.get('type') == 'item.state' and e.get('branch') not in live]   # never sent: the branch is gone
        held_ids = {e['id'] for e in held}
        if self.ship([e for e in send if size(e) <= BATCH_BYTES and e['id'] not in held_ids]):
            if live is None:
                outbox.warn('could not list branches; branch.gone skipped this run')
            else:
                self.gone(held, live)
        else:
            self.summary['kept'] += len(held)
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


# ----------------------------------------------------------------------------- --backfill (ADR-0005 decision 4)
def utc_at(iso):
    t = outbox.parse_time(iso)
    t = t.astimezone(datetime.timezone.utc)
    return t.strftime('%Y-%m-%dT%H:%M:%S.') + f'{t.microsecond // 1000:03d}Z'


def item_branches(root, item):
    """Local branches (never speclane/*) whose tree holds {workDir}/items/<item>: [(branch, item path)]."""
    work_dir = st.load_config(root)['workDir']
    path = f'{work_dir.rstrip("/")}/items/{item}'
    _, refs = outbox.git(root, 'for-each-ref', '--format=%(refname)', 'refs/heads')
    out = []
    for ref in refs.splitlines():
        b = ref[len('refs/heads/'):]
        if b.startswith('speclane/'):
            continue
        code, ls = outbox.git(root, 'ls-tree', '--name-only', ref, '--', f'{path}/README.md')
        if code == 0 and ls.strip():
            out.append((b, path))
    return out


BOARD_LINE = re.compile(r'^[ \t]+(.*\bsource:[ \t]*board\b.*)$')


def board_answer_lines(text):
    """[(question id, answer text, continuation line)] for answered entries with a `source: board` line."""
    out, cur = [], None
    for line in text.splitlines():
        m = re.match(r'^\s*- \[[xX]\] (Q\d+)\b(.*)$', line)
        if m:
            ans = m.group(2).rsplit(' → ', 1)
            cur = (m.group(1), ans[1].strip() if len(ans) == 2 else '')
            continue
        if re.match(r'^\s*- \[ \] ', line) or not re.match(r'^[ \t]+\S', line):
            cur = None
            continue
        b = BOARD_LINE.match(line)
        if cur and b and cur[0] not in [q for q, _, _ in out]:
            out.append((cur[0], cur[1], line))
    return out


def parse_board_line(line):
    fields = {}
    for part in line.strip().split(' · '):
        k, sep, v = part.partition(': ')
        if sep:
            fields[k.strip()] = v.strip()
        elif part.strip().startswith(('http://', 'https://')):
            fields['thread_url'] = part.strip()
    return fields


def backfill_events(root, cfg, item):
    """-> (events, snapshot_keys) for --backfill."""
    events, keys = [], {}
    for e, k, dg in outbox.snapshot_events(root, item):
        if e['item'] == item:
            events.append(e)
            keys[e['id']] = (k, dg)
    for branch, path in item_branches(root, item):
        ref = f'refs/heads/{branch}'
        _, names = outbox.git(root, 'ls-tree', '--name-only', ref, '--', f'{path}/phases/')
        for rec in sorted(n for n in names.splitlines() if n.endswith('.md')):
            _, text = outbox.git(root, 'show', f'{ref}:{rec}')
            fm = st.parse_fm(text)
            sha = outbox.git(root, 'log', '-1', '--format=%H', ref, '--', rec)[1].strip()
            if not sha or not fm.get('exit'):
                continue
            when = outbox.git(root, 'log', '-1', '--format=%cI', sha)[1].strip()
            attempt = str(fm.get('attempt') or '')
            data = dict(phase=fm.get('phase') or os.path.basename(rec)[:-3], exit=fm['exit'],
                        attempt=int(attempt) if attempt.isdigit() else attempt or None, commit=sha,
                        checked_by=fm.get('checked_by'))
            try:
                events.append(outbox.event(root, branch, item, 'item.phase.recorded', data, {'commit': sha}, at=utc_at(when)))
            except outbox.Invalid as x:
                outbox.warn(f'{rec} on {branch}: {x}')
        qpath = f'{path}/questions.md'
        code, qtext = outbox.git(root, 'show', f'{ref}:{qpath}')
        for qid, answer, line in board_answer_lines(qtext if code == 0 else ''):
            _, shas = outbox.git(root, 'log', f'-S{line}', '--format=%H', '--reverse', ref, '--', qpath)
            sha = (shas.split() or [None])[0]
            if not sha:
                continue
            f = parse_board_line(line)
            data = dict(question=qid, answered_by=f.get('answered_by'), answered_at=f.get('answered_at'),
                        thread_url=f.get('thread_url'))
            if not cfg['redactAnswers']:
                data['answer'] = answer
            when = outbox.git(root, 'log', '-1', '--format=%cI', sha)[1].strip()
            try:
                events.append(outbox.event(root, branch, item, 'question.answered', data,
                                           {'commit': sha, 'question': qid}, at=utc_at(when)))
            except outbox.Invalid as x:
                outbox.warn(f'{qid} on {branch}: {x}')
    return events, keys


def main(argv):
    item = None
    if argv:
        if len(argv) != 2 or argv[0] != '--backfill':
            print(__doc__.strip(), file=sys.stderr)
            return 2
        item = argv[1]
    try:
        root = st.repo_root()
        if item is not None and (not outbox.ITEM_RE.match(item) or not item_branches(root, item)):
            print(json.dumps(dict(errors=[f'--backfill: no local branch holds an item {item!r}'])))
            return 2
        cfg = outbox.board_config(root)
        if cfg is None:
            out = dict(skipped='no board')
        else:
            backfilled = None
            if item is not None:
                evs, keys = backfill_events(root, cfg, item)
                backfilled = outbox.append(root, evs, keys)
            creds = board_http.credentials(cfg)
            if creds is None:
                out = dict(skipped='no credentials', warning=board_http.missing_credentials(cfg))
            else:
                out = Run(root, cfg, creds).run()
            if backfilled is not None:
                out['backfilled'] = backfilled
    except Exception as e:                            # noqa: BLE001 - never fails the caller
        outbox.warn(e)
        out = dict(skipped=outbox.one_line(str(e))[:300])
    print(json.dumps(out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
