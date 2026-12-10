"""Tests for scripts/board_ship.py against tests/scripts/fake_board.py (ADR-0005 bridge SPEC-007, 008, 012).

Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from test_scripts import ROOT, sh
from fake_board import FakeBoard

sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import outbox  # noqa: E402

SHIP = os.path.join(ROOT, 'scripts', 'board_ship.py')
CID, SECRET = 'id-ship', 'secret-ship'
REPO = 'github.com/logdin/fixture'


class Hooked(FakeBoard):
    """A fake board with a hook run inside each ingest, before it answers."""

    def __init__(self, hook=None, **kw):
        super().__init__(**kw)
        self.hook, self.ingests = hook, 0

    def ingest(self, h, body):
        self.ingests += 1
        if self.hook:
            self.hook(self)
        return super().ingest(h, body)


def scratch(tc, url, origin='https://github.com/logdin/fixture.git'):
    d = tempfile.mkdtemp(prefix='speclane-test-')
    tc.addCleanup(shutil.rmtree, d, True)
    for a in (('init', '-q', '-b', 'main'), ('config', 'user.email', 't@t'), ('config', 'user.name', 't'),
              ('config', 'commit.gpgsign', 'false')):
        sh(d, 'git', *a)
    if origin:
        sh(d, 'git', 'remote', 'add', 'origin', origin)
    os.makedirs(os.path.join(d, '.claude'))
    with open(os.path.join(d, '.claude', 'speclane.json'), 'w') as f:
        f.write(json.dumps({'board': {'url': url}} if url else {}))
    with open(os.path.join(d, 'f.txt'), 'w') as f:
        f.write('x\n')
    sh(d, 'git', 'add', '-A')
    sh(d, 'git', 'commit', '-qm', 'init')
    return d


def fake(tc, cls=FakeBoard, **kw):
    b = cls(tokens={CID: SECRET}, **kw)
    b.start()
    tc.addCleanup(b.stop)
    return b


def ship(d, url, *args, creds=True):
    env = dict(os.environ)
    for k in ('SPECLANE_BOARD_URL', 'SPECLANE_BOARD_CLIENT_ID', 'SPECLANE_BOARD_CLIENT_SECRET'):
        env.pop(k, None)
    if creds:
        env.update(SPECLANE_BOARD_URL=url, SPECLANE_BOARD_CLIENT_ID=CID, SPECLANE_BOARD_CLIENT_SECRET=SECRET)
    r = subprocess.run(['python3', '-I', SHIP, *args], cwd=d, capture_output=True, text=True, env=env)
    try:
        out = json.loads(r.stdout) if r.stdout.strip() else None
    except ValueError:
        raise AssertionError(f'non-JSON output (exit {r.returncode}): {r.stdout}\n{r.stderr}')
    return r.returncode, out, r.stderr


def sdir(d):
    return os.path.join(os.path.abspath(os.path.join(d, sh(d, 'git', 'rev-parse', '--git-common-dir').strip())), 'speclane')


def pending(d):
    p = os.path.join(sdir(d), 'outbox.jsonl')
    if not os.path.exists(p):
        return []
    with open(p) as f:
        return [json.loads(l) for l in f if l.strip()]


def rejected(d):
    p = os.path.join(sdir(d), 'outbox.rejected.jsonl')
    if not os.path.exists(p):
        return []
    with open(p) as f:
        return [json.loads(l) for l in f if l.strip()]


def raw_line(d, e):
    os.makedirs(sdir(d), exist_ok=True)
    with open(os.path.join(sdir(d), 'outbox.jsonl'), 'a') as f:
        f.write(json.dumps(e, separators=(',', ':'), ensure_ascii=False) + '\n')


def feed(d, n, item='fx', branch='main', pad=''):
    evs = [outbox.event(d, branch, item, 'lane.started', {'lane': 'A', 'sha': str(i), 'pad': pad}, {'lane': 'A', 'sha': str(i)})
           for i in range(n)]
    assert outbox.append(d, evs) == n
    return evs


def state_event(d, tip_time, item='fx', branch='main', tip='a' * 40, at=None):
    data = dict(title='FX', type='legacy', phase='execute', state='active', why='', waived=[], open_questions=[],
                specs={}, board_answers=[], tip=tip, tip_time=tip_time, dirty=False)
    return outbox.event(d, branch, item, 'item.state', data, data, at=at)


def posted(b):
    return [json.loads(r['body'])['events'] for r in b.requests if r['path'] == '/v1/ingest']


class Gate(unittest.TestCase):
    def test_no_board_and_no_credentials(self):
        b = fake(self)
        d = scratch(self, None)
        self.assertEqual(ship(d, b.url)[1], {'skipped': 'no board'})
        d2 = scratch(self, b.url)
        code, out, err = ship(d2, b.url, creds=False)
        self.assertEqual((code, out['skipped']), (0, 'no credentials'))
        self.assertIn('SPECLANE_BOARD_URL', out['warning'])
        code, out, err = ship(d2, 'https://elsewhere.example')
        self.assertEqual(out['skipped'], 'no credentials')
        self.assertEqual(b.requests, [])
        self.assertEqual(ship(d2, b.url, '--nope')[0], 2)


class Batches(unittest.TestCase):
    def test_1050_events_in_three_posts(self):
        b = fake(self)
        d = scratch(self, b.url)
        feed(d, 1050)
        code, out, err = ship(d, b.url)
        self.assertEqual(code, 0, err)
        self.assertEqual(out, {'sent': 1050, 'accepted': 1050, 'rejected': 0, 'kept': 0, 'gone': 0})
        batches = posted(b)
        self.assertEqual([len(x) for x in batches], [400, 400, 250])
        for x in batches:
            self.assertLessEqual(sum(len(outbox.line(e).encode()) for e in x), 900_000)
        self.assertEqual(pending(d), [])
        st = outbox.read_state(d)
        self.assertEqual({k: st['last_ship'][k] for k in ('accepted', 'rejected', 'kept')}, {'accepted': 1050, 'rejected': 0, 'kept': 0})
        self.assertIn('at', st['last_ship'])

    def test_byte_limit(self):
        b = fake(self)
        d = scratch(self, b.url)
        feed(d, 120, pad='é' * 8000)                   # ~16 KB each, under 10,000 code points
        code, out, err = ship(d, b.url)
        self.assertEqual(out['accepted'], 120, err)
        sizes = [sum(len(outbox.line(e).encode()) for e in x) for x in posted(b)]
        self.assertGreater(len(sizes), 2)
        self.assertTrue(all(s <= 900_000 for s in sizes), sizes)

    def test_invalid_forbidden_and_unparseable(self):
        b = fake(self, granted_repos=['github.com/logdin/'])
        d = scratch(self, b.url)
        good = feed(d, 3)
        bad = dict(good[0], id='b' * 64, item='Bad')
        other = dict(good[1], id='c' * 64, repo='github.com/other/repo')
        raw_line(d, bad)
        raw_line(d, other)
        with open(os.path.join(sdir(d), 'outbox.jsonl'), 'a') as f:
            f.write('{torn line\n')
        code, out, err = ship(d, b.url)
        self.assertEqual(code, 0)
        self.assertEqual(out['accepted'], 3)
        self.assertEqual(out['rejected'], 2)               # invalid + unparseable
        self.assertIn('ingest grant', out['warning'])
        self.assertEqual(len([l for l in err.splitlines() if l.startswith('speclane: board outbox:')]), 1, err)
        self.assertEqual([e['id'] for e in pending(d)], [other['id']])
        reasons = {(r.get('event') or {}).get('id', r.get('line')): r['reason'] for r in rejected(d)}
        self.assertEqual(reasons, {bad['id']: 'invalid', '{torn line': 'unparseable'})

    def test_snapshots_compacted_to_the_winner(self):
        b = fake(self)
        d = scratch(self, b.url)
        evs = [state_event(d, t) for t in ('2026-12-01T10:00:00Z', '2026-12-03T10:00:00+01:00', '2026-12-02T10:00:00Z')]
        outbox.append(d, evs)
        code, out, err = ship(d, b.url)
        self.assertEqual((out['sent'], out['accepted']), (1, 1), err)
        self.assertEqual([e['id'] for x in posted(b) for e in x], [evs[1]['id']])
        self.assertEqual(pending(d), [])

    def test_board_dies_after_the_first_batch(self):
        def hook(board):
            if board.ingests == 2:
                board.mode, board.die_after = 'die_after_bytes', 0
        b = fake(self, Hooked, hook=hook)
        d = scratch(self, b.url)
        evs = feed(d, 1050)
        code, out, err = ship(d, b.url)
        self.assertEqual(code, 0)
        self.assertEqual((out['accepted'], out['kept']), (400, 650), out)
        self.assertEqual(len([l for l in err.splitlines() if l.startswith('speclane: board outbox:')]), 1, err)
        self.assertEqual([e['id'] for e in pending(d)], [e['id'] for e in evs[400:]])
        code, out, err = ship(d, b.url)
        self.assertEqual(out['accepted'], 650, err)
        self.assertEqual(pending(d), [])
        self.assertEqual(len(b.feed), 1050)
        self.assertEqual(len({(e['repo'], e['id']) for e in b.feed}), 1050)

    def test_line_appended_during_the_post_is_kept(self):
        d_holder = {}

        def hook(board):
            if board.ingests == 1:
                late = outbox.event(d_holder['d'], 'main', 'fx', 'lane.started', {'lane': 'Z'}, {'lane': 'Z', 'sha': 'late'})
                outbox.append(d_holder['d'], [late])
                d_holder['late'] = late
        b = fake(self, Hooked, hook=hook)
        d = scratch(self, b.url)
        d_holder['d'] = d
        feed(d, 5)
        code, out, err = ship(d, b.url)
        self.assertEqual(out['accepted'], 5, err)
        self.assertEqual([e['id'] for e in pending(d)], [d_holder['late']['id']])


class Gone(unittest.TestCase):
    """SPEC-008: branch.gone and the forward-only shipped record."""

    def setUp(self):
        self.b = fake(self)
        self.d = scratch(self, self.b.url)
        self.tip = sh(self.d, 'git', 'rev-parse', 'HEAD').strip()

    def shipped(self):
        return outbox.read_state(self.d)['shipped']

    def test_deleted_branch_gets_one_gone(self):
        d, b = self.d, self.b
        for br in ('b1', 'b2'):
            sh(d, 'git', 'branch', br)
            outbox.append(d, [state_event(d, '2026-12-01T10:00:00Z', branch=br, tip=self.tip)])
        self.assertEqual(ship(d, b.url)[1]['accepted'], 2)
        self.assertEqual(set(self.shipped()), {'fx\tb1', 'fx\tb2'})
        sh(d, 'git', 'branch', '-D', 'b2')
        code, out, err = ship(d, b.url)
        self.assertEqual((out['gone'], out['accepted']), (1, 1), (out, err))
        g = [e for e in b.feed if e['type'] == 'branch.gone']
        self.assertEqual([(e['item'], e['branch'], e['data']['tip']) for e in g], [('fx', 'b2', self.tip)])
        self.assertIn((REPO, 'fx', 'b2'), b.gone)
        self.assertEqual(g[0]['id'], outbox.event_id(REPO, 'b2', 'fx', 'branch.gone', {'tip': self.tip}))
        self.assertEqual(set(self.shipped()), {'fx\tb1'})
        self.assertEqual(ship(d, b.url)[1]['sent'], 0)

    def test_two_items_on_one_deleted_branch(self):
        d, b = self.d, self.b
        sh(d, 'git', 'branch', 'b2')
        outbox.append(d, [state_event(d, '2026-12-01T10:00:00Z', item=i, branch='b2', tip=self.tip) for i in ('fx', 'fy')])
        ship(d, b.url)
        sh(d, 'git', 'branch', '-D', 'b2')
        out = ship(d, b.url)[1]
        self.assertEqual(out['gone'], 2)
        ids = {e['id'] for e in b.feed if e['type'] == 'branch.gone'}
        self.assertEqual(len(ids), 2)

    def test_remote_branch_keeps_it(self):
        d, b = self.d, self.b
        sh(d, 'git', 'branch', 'b2')
        outbox.append(d, [state_event(d, '2026-12-01T10:00:00Z', branch='b2', tip=self.tip)])
        ship(d, b.url)
        sh(d, 'git', 'update-ref', 'refs/remotes/origin/b2', 'HEAD')
        sh(d, 'git', 'branch', '-D', 'b2')
        out = ship(d, b.url)[1]
        self.assertEqual((out['gone'], out['sent']), (0, 0))
        self.assertIn('fx\tb2', self.shipped())

    def test_shipped_never_moves_backwards(self):
        d, b = self.d, self.b
        sh(d, 'git', 'branch', 'b2')
        t2 = state_event(d, '2026-12-05T10:00:00Z', branch='b2', tip='2' * 40)
        outbox.append(d, [t2])
        ship(d, b.url)
        t1 = state_event(d, '2026-12-01T10:00:00Z', branch='b2', tip='1' * 40)
        outbox.append(d, [t1])
        self.assertEqual(ship(d, b.url)[1]['accepted'], 1)
        self.assertEqual(self.shipped()['fx\tb2']['tip'], '2' * 40)
        sh(d, 'git', 'branch', '-D', 'b2')
        ship(d, b.url)
        g = [e for e in b.feed if e['type'] == 'branch.gone']
        self.assertEqual([e['data']['tip'] for e in g], ['2' * 40])

    def test_branch_deleted_before_its_first_ship(self):
        d, b = self.d, self.b
        sh(d, 'git', 'branch', 'b3')
        snap = state_event(d, '2026-12-01T10:00:00Z', branch='b3', tip='3' * 40)
        outbox.append(d, [snap])
        self.assertEqual(ship(d, b.url, creds=False)[1]['skipped'], 'no credentials')
        sh(d, 'git', 'branch', '-D', 'b3')
        code, out, err = ship(d, b.url)
        self.assertEqual(out['gone'], 1, (out, err))
        sent = [e for x in posted(b) for e in x]
        self.assertNotIn(snap['id'], [e['id'] for e in sent])
        g = [e for e in b.feed if e['type'] == 'branch.gone']
        self.assertEqual([(e['branch'], e['data']['tip']) for e in g], [('b3', '3' * 40)])
        self.assertEqual(pending(d), [])


if __name__ == '__main__':
    unittest.main()
