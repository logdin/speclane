"""Tests for scripts/board_http.py against tests/scripts/fake_board.py (ADR-0005 bridge SPEC-006).

Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import contextlib
import io
import json
import os
import sys
import unittest
import urllib.request

from test_scripts import ROOT
from fake_board import FakeBoard
import fake_board

sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import board_http  # noqa: E402
import outbox  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures')
CID, SECRET = 'id-SECRET1', 'sec-SECRET2'


@contextlib.contextmanager
def env(**kw):
    old = {k: os.environ.get(k) for k in kw}
    try:
        for k, v in kw.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def board(tc, **kw):
    b = FakeBoard(tokens={CID: SECRET}, **kw)
    url = b.start()
    tc.addCleanup(b.stop)
    return b, {'url': url, 'redactAnswers': False}


class Credentials(unittest.TestCase):
    def test_bound_to_the_configured_origin(self):
        cfg = {'url': 'https://board.example', 'redactAnswers': False}
        with env(SPECLANE_BOARD_URL=None, SPECLANE_BOARD_CLIENT_ID=CID, SPECLANE_BOARD_CLIENT_SECRET=SECRET):
            self.assertIsNone(board_http.credentials(cfg))
        with env(SPECLANE_BOARD_URL='https://evil.example', SPECLANE_BOARD_CLIENT_ID=CID, SPECLANE_BOARD_CLIENT_SECRET=SECRET):
            self.assertIsNone(board_http.credentials(cfg))
        with env(SPECLANE_BOARD_URL='https://board.example/', SPECLANE_BOARD_CLIENT_ID=CID, SPECLANE_BOARD_CLIENT_SECRET=SECRET):
            self.assertEqual(board_http.credentials(cfg), (CID, SECRET))
        with env(SPECLANE_BOARD_URL='https://board.example', SPECLANE_BOARD_CLIENT_ID=None, SPECLANE_BOARD_CLIENT_SECRET=SECRET):
            self.assertIsNone(board_http.credentials(cfg))
        self.assertIsNone(board_http.credentials(None))
        self.assertNotIn(SECRET, board_http.missing_credentials(cfg))


class Requests(unittest.TestCase):
    def setUp(self):
        self.errors = []
        self.out, self.err = io.StringIO(), io.StringIO()
        stack = contextlib.ExitStack()
        stack.enter_context(contextlib.redirect_stdout(self.out))
        stack.enter_context(contextlib.redirect_stderr(self.err))
        self.addCleanup(stack.close)

    def tearDown(self):
        texts = [str(e) for e in self.errors] + [repr(e) for e in self.errors] + [self.out.getvalue(), self.err.getvalue()]
        for t in texts:
            self.assertNotIn(CID, t)
            self.assertNotIn(SECRET, t)

    def fails(self, cfg, kind, **kw):
        with self.assertRaises(board_http.BoardError) as e:
            board_http.request(cfg, (CID, SECRET), kw.pop('method', 'POST'), kw.pop('path', '/v1/ingest'),
                               body=kw.pop('body', {'events': []}), **kw)
        self.errors.append(e.exception)
        self.assertEqual(e.exception.kind, kind, str(e.exception))
        return e.exception

    def test_post_headers(self):
        b, cfg = board(self)
        self.assertEqual(board_http.request(cfg, (CID, SECRET), 'POST', '/v1/ingest', body={'events': []}),
                         {'accepted': [], 'rejected': []})
        h = b.requests[-1]['headers']
        self.assertEqual(h['content-type'], 'application/json')
        self.assertEqual(h['accept'], 'application/json')
        self.assertEqual(h['user-agent'], f'speclane/{board_http.version()}')
        self.assertEqual((h['cf-access-client-id'], h['cf-access-client-secret']), (CID, SECRET))
        for k in h:
            self.assertFalse(k == 'origin' or k.startswith('sec-fetch-'), k)

    def test_redirect_never_followed(self):
        second, _ = board(self)
        b, cfg = board(self, mode='redirect', redirect_to=second.url)
        e = self.fails(cfg, 'auth')
        self.assertEqual(e.status, 302)
        self.assertEqual(second.requests, [])
        self.assertEqual(len(b.requests), 1)

    def test_html_500_415_and_auth(self):
        _, cfg = board(self, mode='html')
        self.fails(cfg, 'auth')
        _, cfg = board(self, mode='500')
        self.fails(cfg, 'network')
        b, cfg = board(self)
        req = urllib.request.Request(cfg['url'] + '/v1/ingest', data=b'{"events": []}', method='POST',
                                     headers={'content-type': 'text/plain', 'CF-Access-Client-Id': CID, 'CF-Access-Client-Secret': SECRET})
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        self.assertEqual(e.exception.code, 415)
        self.assertEqual(json.loads(e.exception.read())['error']['code'], 'unsupported_media_type')
        e = self.fails(cfg, 'client', body=None, method='POST')     # no body: no content-type, so the guard says 415
        self.assertEqual((e.status, e.code), (415, 'unsupported_media_type'))
        e = self.fails(cfg, 'client', method='GET', path='/v1/answers', body=None, query={'repo': 'x'})
        self.assertEqual((e.status, e.code), (400, 'missing_parameter'))
        with self.assertRaises(board_http.BoardError) as x:
            board_http.request(cfg, ('nobody', 'x'), 'GET', '/v1/questions')
        self.errors.append(x.exception)
        self.assertEqual((x.exception.kind, x.exception.code), ('auth', 'unmapped_principal'))
        with self.assertRaises(board_http.BoardError) as x:
            board_http.request(cfg, (CID, 'wrong'), 'GET', '/v1/questions')
        self.assertEqual((x.exception.kind, x.exception.status), ('auth', 401))

    def test_network(self):
        b, cfg = board(self)
        b.stop()
        self.fails(cfg, 'network', timeout=2)
        _, cfg = board(self, mode='die_after_bytes', die_after=0)
        self.fails(cfg, 'network')

    def test_query_is_encoded(self):
        b, cfg = board(self)
        board_http.request(cfg, (CID, SECRET), 'GET', '/v1/questions', query={'repo': 'a/b c', 'item': 'fx', 'state': 'open'})
        self.assertEqual(b.requests[-1]['query'], {'repo': 'a/b c', 'item': 'fx', 'state': 'open'})


class Golden(unittest.TestCase):
    def test_golden_events(self):
        golden = json.load(open(os.path.join(FIXTURES, 'board_events.json')))
        self.assertTrue(any(any(ord(c) > 127 for c in json.dumps(g['event'], ensure_ascii=False)) for g in golden))
        b, cfg = board(self)
        for g in golden:
            e = g['event']
            self.assertEqual(outbox.event_id(e['repo'], e['branch'], e['item'], e['type'], g['content']), e['id'])
            outbox.validate(e)
            self.assertEqual(len(outbox.feed_body(e['type'], e['at'], e['id'], e['data'])), g['body_length'])
            self.assertEqual(len(fake_board.render_feed_body(e)), g['body_length'])
        out = board_http.request(cfg, (CID, SECRET), 'POST', '/v1/ingest', body={'events': [g['event'] for g in golden]})
        self.assertEqual(out, {'accepted': [g['event']['id'] for g in golden], 'rejected': []})

    def test_fake_board_checks(self):
        b, cfg = board(self, granted_repos=['github.com/logdin/'])
        g = json.load(open(os.path.join(FIXTURES, 'board_events.json')))[1]['event']
        bad = [dict(g, id='x' * 129), dict(g, v=2), dict(g, repo='gitlab.com/a/b/c'), dict(g, item='Bad'),
               dict(g, repo='github.com/other/repo'), dict(g, data={'x': 'y' * 10_000}), dict(g, branch='')]
        out = board_http.request(cfg, (CID, SECRET), 'POST', '/v1/ingest', body={'events': bad + [g, g]})
        self.assertEqual([r['reason'] for r in out['rejected']],
                         ['invalid', 'unsupported_version', 'invalid', 'invalid', 'forbidden', 'too_large', 'invalid'])
        self.assertEqual(out['accepted'], [g['id'], g['id']])
        self.assertEqual(len(b.feed), 1)                       # deduped on (repo, id)
        many = [dict(g, id=f'{i:064x}') for i in range(501)]
        out = board_http.request(cfg, (CID, SECRET), 'POST', '/v1/ingest', body={'events': many})
        self.assertEqual(len(out['accepted']), 500)
        self.assertEqual(out['rejected'], [{'id': many[500]['id'], 'index': 500, 'reason': 'batch_limit', 'retry': True}])


if __name__ == '__main__':
    unittest.main()
