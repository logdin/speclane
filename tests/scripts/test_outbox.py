"""Scratch-repo tests for scripts/outbox.py (ADR-0005 bridge: outbox core, snapshots).

Run: python3 -m unittest tests/scripts/test_outbox.py   (or tests/run.sh)
"""
import contextlib
import datetime
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run by path, not only via discover
from test_scripts import ROOT, S, sh
from test_item_state import ONE, Item

OUTBOX = os.path.join(ROOT, 'scripts', 'outbox.py')
BOARD = {'board': {'url': 'https://board.example'}}


def load():
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    spec = importlib.util.spec_from_file_location('outbox', OUTBOX)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def cli(cwd, *args):
    r = subprocess.run(['python3', '-I', OUTBOX, *args], cwd=cwd, capture_output=True, text=True)
    try:
        return r.returncode, json.loads(r.stdout), r.stderr
    except ValueError:
        raise AssertionError(f'non-JSON output (exit {r.returncode}): {r.stdout}\n{r.stderr}')


def scratch(tc, cfg=BOARD, origin='https://github.com/logdin/fixture.git'):
    d = tempfile.mkdtemp(prefix='speclane-test-')
    tc.addCleanup(shutil.rmtree, d, True)
    for a in (('init', '-q', '-b', 'main'), ('config', 'user.email', 't@t'), ('config', 'user.name', 't'),
              ('config', 'commit.gpgsign', 'false')):
        sh(d, 'git', *a)
    if origin:
        sh(d, 'git', 'remote', 'add', 'origin', origin)
    os.makedirs(os.path.join(d, '.claude'))
    if cfg is not None:
        open(os.path.join(d, '.claude', 'speclane.json'), 'w').write(json.dumps(cfg))
    open(os.path.join(d, 'f.txt'), 'w').write('x\n')
    sh(d, 'git', 'add', '-A')
    sh(d, 'git', 'commit', '-qm', 'init')
    return d


def common_dir(d):
    return os.path.abspath(os.path.join(d, sh(d, 'git', 'rev-parse', '--git-common-dir').strip()))


def outbox_lines(d):
    p = os.path.join(common_dir(d), 'speclane', 'outbox.jsonl')
    return open(p).read().splitlines() if os.path.exists(p) else []


class Gate(unittest.TestCase):
    def test_no_board_writes_nothing(self):
        d = scratch(self, cfg={})
        code, out, err = cli(d, 'lane', 'started', '--item', 'fx', '--lane', 'A', '--lane-branch', 'speclane/fx/A', '--sha', 'a' * 40)
        self.assertEqual(code, 0)
        self.assertEqual(out, {'appended': 0, 'skipped': 'no board'})
        self.assertFalse(os.path.exists(os.path.join(common_dir(d), 'speclane')))
        m = load()
        self.assertEqual(m.append(d, [{'id': 'x'}]), 0)
        self.assertFalse(os.path.exists(os.path.join(common_dir(d), 'speclane')))

    def test_lane_cli(self):
        d = scratch(self)
        code, out, err = cli(d, 'lane', 'merged', '--item', 'fx', '--lane', 'A', '--lane-branch', 'speclane/fx/A',
                             '--sha', 'b' * 40, '--result', 'ff')
        self.assertEqual((code, out), (0, {'appended': 1}), err)
        e = json.loads(outbox_lines(d)[0])
        self.assertEqual((e['v'], e['type'], e['branch'], e['repo'], e['item']), (1, 'lane.merged', 'main', 'github.com/logdin/fixture', 'fx'))
        self.assertEqual(e['data'], {'lane': 'A', 'lane_branch': 'speclane/fx/A', 'sha': 'b' * 40, 'result': 'ff'})
        m = load()
        self.assertEqual(e['id'], m.event_id(e['repo'], 'main', 'fx', 'lane.merged', {'lane': 'A', 'sha': 'b' * 40}))
        code, out, _ = cli(d, 'lane', 'merged', '--item', 'fx', '--lane', 'A', '--lane-branch', 'b', '--sha', 's')
        self.assertEqual((code, out['appended']), (0, 0))
        self.assertIn('--result', out['skipped'])
        sh(d, 'git', 'checkout', '-q', '--detach')
        code, out, _ = cli(d, 'lane', 'started', '--item', 'fx', '--lane', 'A', '--lane-branch', 'b', '--sha', 's')
        self.assertEqual((code, out), (0, {'appended': 0, 'skipped': 'detached HEAD'}))
        code, out, err = cli(d, 'lane', 'nope')
        self.assertEqual((code, out['appended']), (0, 0))


class Locking(unittest.TestCase):
    def test_parallel_appends_survive_compaction(self):
        d = scratch(self)
        prog = ('import sys; sys.path.insert(0, %r); import outbox as o\n'
                'tag = sys.argv[1]\n'
                'for i in range(200):\n'
                '    e = o.event(%r, "main", "fx", "lane.started", {"lane": "A", "lane_branch": "b", "sha": tag + str(i)}, {"lane": "A", "sha": tag + str(i)})\n'
                '    assert o.append(%r, [e]) == 1\n') % (os.path.join(ROOT, 'scripts'), d, d)
        compact = ('import sys, time; sys.path.insert(0, %r); import outbox as o\n'
                   'end = time.time() + 30\n'
                   'while time.time() < end and not __import__("os").path.exists(sys.argv[1]):\n'
                   '    o.remove(%r, [])\n') % (os.path.join(ROOT, 'scripts'), d)
        stop = os.path.join(d, 'stop')
        c = subprocess.Popen(['python3', '-I', '-c', compact, stop])
        ps = [subprocess.Popen(['python3', '-I', '-c', prog, t], stderr=subprocess.PIPE) for t in ('a', 'b')]
        errs = [p.communicate()[1] for p in ps]
        open(stop, 'w').close()
        c.wait()
        self.assertEqual([p.returncode for p in ps], [0, 0], errs)
        lines = outbox_lines(d)
        self.assertEqual(len(lines), 400)
        self.assertEqual(len({json.loads(l)['id'] for l in lines}), 400)

    def test_lock_timeout_drops_with_one_warning(self):
        d = scratch(self)
        m = load()
        lockdir = os.path.join(common_dir(d), 'speclane')
        os.makedirs(lockdir)
        # The holder keeps the lock until the test closes its stdin, not for a fixed time: a fixed sleep raced
        # the appender's own startup under load (the lock freed inside LOCK_WAIT and the append went through).
        holder = ('import fcntl, os, sys\n'
                  'fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n'
                  'fcntl.flock(fd, fcntl.LOCK_EX)\n'
                  'print("held", flush=True)\n'
                  'sys.stdin.read()\n')
        h = subprocess.Popen(['python3', '-I', '-c', holder, os.path.join(lockdir, 'outbox.lock')],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(h.wait)
        self.addCleanup(h.stdin.close)  # cleanups run last-in first-out: release the lock, then reap
        self.assertEqual(h.stdout.readline().strip(), 'held')
        prog = ('import sys; sys.path.insert(0, %r); import outbox as o\n'
                'e = o.event(%r, "main", "fx", "lane.started", {"lane": "A"}, {"lane": "A", "sha": "s"})\n'
                'print(o.append(%r, [e]))\n') % (os.path.join(ROOT, 'scripts'), d, d)
        r = subprocess.run(['python3', '-I', '-c', prog], capture_output=True, text=True)
        self.assertEqual(r.stdout.split(), ['0'])
        warnings = [l for l in r.stderr.splitlines() if l.startswith('speclane: board outbox:')]
        self.assertEqual(len(warnings), 1, r.stderr)
        self.assertEqual(r.stderr.strip(), warnings[0])
        self.assertEqual(outbox_lines(d), [])


class RepoId(unittest.TestCase):
    def test_remote_forms(self):
        for url in ('https://u:ghp_secret@GitHub.com:443/Logdin/Speclane.git/', 'git@github.com:logdin/speclane.git',
                    'ssh://git@github.com/logdin/speclane'):
            d = scratch(self, origin=url)
            m = load()
            self.assertEqual(m.repo_id(d), 'github.com/logdin/speclane', url)
            code, out, err = cli(d, 'lane', 'started', '--item', 'fx', '--lane', 'A', '--lane-branch', 'b', '--sha', 's')
            self.assertEqual(out, {'appended': 1})
            self.assertNotIn('ghp_secret', json.dumps(out) + err + '\n'.join(outbox_lines(d)))

    def test_path_origin_is_local(self):
        """A path or file:// origin gets the local: id, never a repo id built from a local path."""
        m = load()
        for url in ('/Users/someone/src/x.git', './x.git', 'file:///Users/someone/x.git', '~/x'):
            self.assertTrue(m.is_local_remote(url), url)
        for url in ('https://github.com/logdin/speclane.git', 'git@github.com:logdin/speclane.git',
                    'ssh://git@github.com/logdin/speclane'):
            self.assertFalse(m.is_local_remote(url), url)
        d = scratch(self, origin='/Users/someone/src/x.git')
        self.assertRegex(load().repo_id(d), r'^local:[0-9a-f]{16}$')

    def test_local_repo_same_from_a_linked_worktree(self):
        d = scratch(self, origin=None)
        wt = tempfile.mkdtemp(prefix='speclane-wt-')
        shutil.rmtree(wt)
        self.addCleanup(shutil.rmtree, wt, True)
        sh(d, 'git', 'worktree', 'add', '-q', wt, '-b', 'side')
        m = load()
        a = m.repo_id(d)
        self.assertRegex(a, r'^local:[0-9a-f]{16}$')
        self.assertEqual(load().repo_id(wt), a)


class Envelope(unittest.TestCase):
    def setUp(self):
        self.d = scratch(self)
        self.m = load()

    def ev(self, branch='main', item='fx', type='lane.started', data=None, at=None, repo=None):
        m = self.m
        if repo:
            m._repo_ids[os.path.realpath(self.d)] = repo
        try:
            return m.event(self.d, branch, item, type, data if data is not None else {'lane': 'A'}, {'x': 1}, at=at)
        finally:
            m._repo_ids.clear()

    def test_invalid(self):
        m = self.m
        ahead = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=25)).strftime('%Y-%m-%dT%H:%M:%SZ')
        cases = [dict(branch='b' * 256), dict(branch='a\x01b'), dict(item='Bad'), dict(repo='gitlab.com/a/b/c'),
                 dict(data={'open_questions': [{'id': 'q1`;x', 'text': 't'}]}), dict(data={'question': 'Q1 x'}),
                 dict(at='2026-12-09T10:00:00'),
                 dict(type='item.state', data={'tip_time': ahead}), dict(type='item.state', data={}),
                 dict(data={'blob': 'x' * 10_000})]
        for kw in cases:
            with self.assertRaises(m.Invalid, msg=repr(kw)[:80]):
                self.ev(**kw)

    def test_valid(self):
        m = self.m
        e = self.ev(branch='é' * 127 + 'a')       # 255 bytes
        self.assertEqual(len(e['branch'].encode()), 255)
        self.assertRegex(e['id'], r'^[0-9a-f]{64}$')
        self.assertEqual(e['id'], self.ev(branch='é' * 127 + 'a')['id'])
        self.assertEqual(m.event_id('r', 'b', 'i', 't', {'b': 1, 'a': 2}), m.event_id('r', 'b', 'i', 't', {'a': 2, 'b': 1}))
        self.assertRegex(m.now(), r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$')
        self.ev(type='item.state', data={'tip_time': '2026-12-09T10:00:00+01:00', 'open_questions': [{'id': 'Q1'}]})
        self.ev(repo='local:0123456789abcdef')


class Files(unittest.TestCase):
    def test_bad_lines_remove_and_rejected(self):
        d = scratch(self)
        m = load()
        e1 = m.event(d, 'main', 'fx', 'lane.started', {'lane': 'A'}, {'n': 1})
        e2 = m.event(d, 'main', 'fx', 'lane.started', {'lane': 'B'}, {'n': 2})
        self.assertEqual(m.append(d, [e1]), 1)
        p = os.path.join(common_dir(d), 'speclane', 'outbox.jsonl')
        open(p, 'a').write('{not json\n')
        self.assertEqual(m.append(d, [e2]), 1)
        events, bad = m.read_pending(d)
        self.assertEqual([e['id'] for e in events], [e1['id'], e2['id']])
        self.assertEqual(bad, ['{not json'])
        m.remove(d, [e1['id']], rejected=[('{not json', 'unparseable')])
        self.assertEqual([json.loads(l)['id'] for l in outbox_lines(d)], [e2['id']])
        rej = [json.loads(l) for l in open(os.path.join(common_dir(d), 'speclane', 'outbox.rejected.jsonl'))]
        self.assertEqual((rej[0]['reason'], rej[0]['line']), ('unparseable', '{not json'))
        self.assertIn('at', rej[0])
        m.remove(d, [], rejected=[(e2, 'invalid')])
        self.assertEqual(outbox_lines(d), [])

    def test_corrupt_state_moved_aside(self):
        d = scratch(self)
        m = load()
        sd = os.path.join(common_dir(d), 'speclane')
        os.makedirs(sd)
        open(os.path.join(sd, 'outbox.state'), 'w').write('{broken')
        r = subprocess.run(['python3', '-I', '-c', 'import sys, json; sys.path.insert(0, %r); import outbox as o\n'
                            'print(json.dumps(o.update_state(%r, lambda s: s)))' % (os.path.join(ROOT, 'scripts'), d)],
                           capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)['v'], 1)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)
        self.assertTrue(os.path.exists(os.path.join(sd, 'outbox.state.bad')))
        s = m.update_state(d, lambda s: s['last_ship'].update(at='x'))
        self.assertEqual(s['last_ship'], {'at': 'x'})
        open(os.path.join(sd, 'outbox.state'), 'w').write('{"v": 2}')
        self.assertEqual(m.update_state(d, lambda s: s)['v'], 1)


class Config(unittest.TestCase):
    def test_board_config(self):
        m = load()
        bad = ['https://user@b.example', 'https://u:p@b.example', 'https://b.example?x=1', 'https://b.example/path',
               'http://b.example', 'https://b.example#f', 'ftp://b.example', '']
        for url in bad:
            d = scratch(self, cfg={'board': {'url': url}})
            r = subprocess.run(['python3', '-I', '-c', 'import sys; sys.path.insert(0, %r); import outbox as o\n'
                                'print(o.board_config(%r))' % (os.path.join(ROOT, 'scripts'), d)], capture_output=True, text=True)
            self.assertEqual(r.stdout.strip(), 'None', url)
            self.assertEqual(len(r.stderr.strip().splitlines()), 1, (url, r.stderr))
            self.assertTrue(r.stderr.startswith('speclane: board outbox:'), r.stderr)
        for cfg, want in (({'board': {'url': 'https://b.example/'}}, {'url': 'https://b.example', 'redactAnswers': False}),
                          ({'board': {'url': 'http://127.0.0.1:8787', 'redactAnswers': True}}, {'url': 'http://127.0.0.1:8787', 'redactAnswers': True}),
                          ({'board': {'url': 'http://localhost'}}, {'url': 'http://localhost', 'redactAnswers': False}),
                          ({}, None)):
            self.assertEqual(m.board_config(scratch(self, cfg=cfg)), want, cfg)
        for cfg in ({'board': {'url': 'https://b', 'redactAnswers': 'yes'}}, {'board': {'url': 'https://b', 'x': 1}}, {'board': 'x'}):
            self.assertIsNone(m.board_config(scratch(self, cfg=cfg)), cfg)


def snap(cwd, *args, env=None):
    r = subprocess.run(['python3', '-I', OUTBOX, 'snapshot', *args], cwd=cwd, capture_output=True, text=True,
                       env=dict(os.environ, **env) if env else None)
    return r.returncode, json.loads(r.stdout), r.stderr


def board_item(tc, specs=None, **kw):
    r = Item(tc, specs or [S('SPEC-001', 'A')], ONE, cfg=BOARD, **kw)
    sh(r.dir, 'git', 'remote', 'add', 'origin', 'https://github.com/logdin/fixture.git')
    return r


class Snapshots(unittest.TestCase):
    def test_one_per_branch_then_unchanged(self):
        r = board_item(self)
        sh(r.dir, 'git', 'branch', 'side')
        code, out, err = snap(r.dir)
        self.assertEqual((code, out), (0, {'appended': 2, 'unchanged': 0}), err)
        lines = outbox_lines(r.dir)
        evs = sorted((json.loads(l) for l in lines), key=lambda e: e['branch'])
        cur = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        self.assertEqual(sorted(e['branch'] for e in evs), sorted([cur, 'side']))
        head = r.head()
        for e in evs:
            self.assertEqual((e['type'], e['item'], e['data']['tip'], e['data']['dirty']), ('item.state', 'fx', head, False))
            self.assertEqual(e['data']['tip_time'], sh(r.dir, 'git', 'log', '-1', '--format=%cI', head).strip())
            self.assertEqual(set(e['data']), {'title', 'type', 'phase', 'state', 'why', 'waived', 'open_questions', 'specs',
                                              'board_answers', 'tip', 'tip_time', 'dirty', 'timeline'})
        self.assertEqual(evs[0]['data']['specs'], {'approved': 1})
        code, out, err = snap(r.dir)
        self.assertEqual(out, {'appended': 0, 'unchanged': 2})
        self.assertEqual(outbox_lines(r.dir), lines)
        self.assertEqual(sh(r.dir, 'git', 'status', '--porcelain'), '')

    def test_clones_agree_on_clean_ids(self):
        r = board_item(self)
        ids = []
        for _ in range(2):
            c = tempfile.mkdtemp(prefix='speclane-clone-')
            self.addCleanup(shutil.rmtree, c, True)
            sh(c, 'git', 'clone', '-q', r.dir, 'repo')
            cd = os.path.join(c, 'repo')
            sh(cd, 'git', 'remote', 'set-url', 'origin', 'git@github.com:logdin/fixture.git')
            code, out, err = snap(cd, 'fx')
            self.assertEqual(out['appended'], 1, err)
            ids.append(json.loads(outbox_lines(cd)[0])['id'])
        self.assertEqual(ids[0], ids[1])

    def test_dirty_a_b_a_appends_three(self):
        r = board_item(self)
        q = r.p(r.item, 'questions.md')
        for text in ('A?', 'B?', 'A?'):
            open(q, 'w').write(f'- [ ] Q1: {text}\n')
            code, out, err = snap(r.dir, 'fx')
            self.assertEqual(out['appended'], 1, (text, out, err))
        evs = [json.loads(l) for l in outbox_lines(r.dir)]
        self.assertEqual(len(evs), 3)
        self.assertTrue(evs[0]['data']['dirty'])
        self.assertEqual(evs[0]['data'], evs[2]['data'])
        self.assertNotEqual(evs[0]['id'], evs[2]['id'])
        self.assertEqual(evs[0]['data']['open_questions'], [{'id': 'Q1', 'text': 'A?'}])

    def test_size_cap(self):
        r = board_item(self, [S('SPEC-001', 'A', status='blocked', reason='"' + 'x' * 2000 + '"')])
        open(r.p(r.item, 'questions.md'), 'w').write(''.join(f'- [ ] Q{i}: ' + 'q' * 300 + '\n' for i in range(1, 41)))
        r.commit_all()
        code, out, err = snap(r.dir, 'fx')
        self.assertEqual(out['appended'], 1, err)
        e = json.loads(outbox_lines(r.dir)[0])
        m = load()
        self.assertLessEqual(len(m.feed_body(e['type'], e['at'], e['id'], e['data'])), 10_000)
        self.assertEqual(len(e['data']['open_questions']), 40)
        self.assertTrue(all(set(q) == {'id'} for q in e['data']['open_questions']))
        self.assertLessEqual(len(e['data']['why']), 500)

    def test_bad_branch_and_lane_worktree(self):
        r = board_item(self)
        sh(r.dir, 'git', 'checkout', '-q', '-b', 'bad')
        open(r.p('.claude', 'speclane.json'), 'w').write('{nope')
        r.commit_all('bad config')
        sh(r.dir, 'git', 'checkout', '-q', '-')
        code, out, err = snap(r.dir)
        self.assertEqual((code, out['appended'], err), (0, 1, ''))
        self.assertEqual(json.loads(outbox_lines(r.dir)[0])['branch'], sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip())
        wt = tempfile.mkdtemp(prefix='speclane-lane-')
        shutil.rmtree(wt)
        self.addCleanup(shutil.rmtree, wt, True)
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'speclane/x/A', wt)
        code, out, err = snap(wt)
        self.assertEqual((code, out['appended']), (0, 0))
        self.assertEqual(len(err.strip().splitlines()), 1, err)
        self.assertTrue(err.startswith('speclane: board outbox:'))

    def test_no_board_does_not_scan(self):
        bindir = tempfile.mkdtemp(prefix='speclane-bin-')
        self.addCleanup(shutil.rmtree, bindir, True)
        log = os.path.join(bindir, 'calls.log')
        real = shutil.which('git')
        open(os.path.join(bindir, 'git'), 'w').write(f'#!/bin/sh\necho "$*" >> {log}\nexec {real} "$@"\n')
        os.chmod(os.path.join(bindir, 'git'), 0o755)
        env = {'PATH': bindir + os.pathsep + os.environ['PATH']}
        r = board_item(self)
        sh(r.dir, 'git', 'branch', 'side')                   # a ref-only branch: the scan reads it through a temp worktree
        snap(r.dir, env=env)
        self.assertIn('worktree add', open(log).read())     # control: with a board, the scan runs
        os.remove(log)
        open(r.p('.claude', 'speclane.json'), 'w').write('{}')
        code, out, err = snap(r.dir, env=env)
        self.assertEqual((code, out, err), (0, {'appended': 0, 'skipped': 'no board'}, ''))
        self.assertNotIn('worktree add', open(log).read() if os.path.exists(log) else '')
        self.assertNotIn('speclane-inbox-', open(log).read() if os.path.exists(log) else '')



# ======================================================================= item-pipeline-view SPEC-007: compact timeline
B = 1_790_000_000                     # in the past: the board refuses a tip_time over 24 h ahead
BASE_KEYS = {'title', 'type', 'phase', 'state', 'why', 'waived', 'open_questions', 'specs', 'board_answers', 'tip', 'tip_time', 'dirty'}


def timed_board_item(tc):
    """A board-configured legacy item in execute: lane A (2 specs, one committed and done), lane B (1 spec)."""
    from test_item_timeline import TL
    r = TL(tc, [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001']),
                S('SPEC-003', 'B', status='draft')],
           [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', [])], cfg=BOARD, drafts_at=B)
    sh(r.dir, 'git', 'remote', 'add', 'origin', 'https://github.com/logdin/fixture.git')
    r.status_at(B + 600, 'approved', 'SPEC-001', 'SPEC-002', 'SPEC-003', msg='chore(items): fx approve')
    r.code_at(B + 900, 'SPEC-001')
    r.status_at(B + 1200, 'done', 'SPEC-001', started=B + 700)
    return r


class SnapshotTimeline(unittest.TestCase):
    def test_compact_timeline_with_no_time_dependent_key(self):
        r = timed_board_item(self)
        code, out, err = snap(r.dir, 'fx')
        self.assertEqual(out, {'appended': 1, 'unchanged': 0}, err)
        e = json.loads(outbox_lines(r.dir)[0])
        self.assertEqual(e['data']['phase'], 'execute')
        self.assertEqual(e['data']['timeline'], [
            {'phase': 'spec', 'state': 'done', 'actor': 'human', 'start': B, 'end': B, 'agent': 0, 'wait': 0},
            {'phase': 'approve', 'state': 'done', 'actor': 'human', 'start': B, 'end': B + 600, 'agent': 0, 'wait': 600},
            {'phase': 'execute', 'state': 'current', 'actor': 'agent', 'start': B + 600,
             'lanes': {'done': 0, 'total': 2}, 'specs': {'done': 1, 'total': 3}, 'estimate': True},
            {'phase': 'finalize', 'state': 'pending', 'actor': 'agent'},
        ])
        m = load()
        m.validate(e)
        time.sleep(1.1)                                       # minutes apart, in spirit: no key follows the clock
        code, out, err = snap(r.dir, 'fx')
        self.assertEqual(out, {'appended': 0, 'unchanged': 1}, err)
        self.assertEqual(len(outbox_lines(r.dir)), 1)

    def test_too_large_ships_without_timeline(self):
        r = timed_board_item(self)
        open(r.p(r.item, 'questions.md'), 'w').write(''.join(f'- [ ] Q{i}: ' + 'q' * 290 + '\n' for i in range(1, 25)))
        r.set_fm('SPEC-003', 'blocked_reason', '"' + 'w' * 3000 + '"')
        r.commit_at(B + 1300, 'chore: long')
        m = load()
        cwd = os.getcwd()
        os.chdir(r.dir)
        try:
            (e, _, _), = m.snapshot_events(r.dir, 'fx')
            tl = m._timeline(r.dir, e['branch'], dict(st_row(r), branch=e['branch'], worktree=r.dir))
        finally:
            os.chdir(cwd)
        self.assertIsNotNone(tl)                              # a timeline exists, but would make the body too long
        self.assertGreater(len(m.feed_body('item.state', e['at'], e['id'], dict(e['data'], timeline=tl))), 8_000)
        self.assertNotIn('timeline', e['data'])
        self.assertEqual(set(e['data']), BASE_KEYS)
        self.assertEqual(len(e['data']['open_questions']), 24)
        self.assertTrue(all('text' in q for q in e['data']['open_questions']))     # fits without the timeline: kept whole
        code, out, err = snap(r.dir, 'fx')
        self.assertEqual((out['appended'], err), (1, ''))
        self.assertNotIn('timeline', json.loads(outbox_lines(r.dir)[0])['data'])

    def test_timeline_error_leaves_the_key_out_quietly(self):
        r = timed_board_item(self)
        m = load()
        self.addCleanup(setattr, m.st, 'timeline', m.st.timeline)     # item_state is shared by every module here
        m.st.timeline = lambda *a: {'error': 'git log failed (exit 128)'}
        err = io.StringIO()
        cwd = os.getcwd()
        os.chdir(r.dir)
        try:
            with contextlib.redirect_stderr(err):
                snaps = m.snapshot_events(r.dir, 'fx')
                m.st.timeline = lambda *a: 1 / 0                  # an exception, too
                snaps2 = m.snapshot_events(r.dir, 'fx')
        finally:
            os.chdir(cwd)
        for s in (snaps, snaps2):
            self.assertEqual(len(s), 1)
            self.assertEqual(set(s[0][0]['data']), BASE_KEYS)
        self.assertEqual(err.getvalue(), '')
        self.assertEqual(snaps[0][2], snaps2[0][2])

    def test_no_board_computes_nothing(self):
        r = timed_board_item(self)
        open(r.p('.claude', 'speclane.json'), 'w').write('{}')
        m = load()
        self.addCleanup(setattr, m.st, 'timeline', m.st.timeline)
        called = []
        m.st.timeline = lambda *a: called.append(a)
        cwd = os.getcwd()
        os.chdir(r.dir)
        try:
            out = m.snapshot_cli(['fx'])
        finally:
            os.chdir(cwd)
        self.assertEqual((out, called), ({'appended': 0, 'skipped': 'no board'}, []))
        self.assertFalse(os.path.exists(os.path.join(common_dir(r.dir), 'speclane')))


def st_row(r):
    import item_state
    return item_state.reconcile(r.dir, r.p(r.item), item_state.load_config(r.dir))


if __name__ == '__main__':
    unittest.main()
