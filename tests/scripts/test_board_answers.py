"""Tests for scripts/board_answers.py against tests/scripts/fake_board.py (ADR-0005 bridge SPEC-009).

Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import json
import os
import subprocess
import unicodedata
import unittest

from test_scripts import ROOT, S, sh
from test_item_state import ONE, Item
from fake_board import FakeBoard

ANSWERS = os.path.join(ROOT, 'scripts', 'board_answers.py')
FIXTURE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixtures', 'board_answers.json')
CID, SECRET = 'id-ans', 'secret-ans'
REPO = 'github.com/logdin/fixture'


def fixture():
    with open(FIXTURE) as f:
        return json.load(f)


class Hooked(FakeBoard):
    def __init__(self, hook=None, **kw):
        super().__init__(**kw)
        self.hook = hook

    def get_answers(self, h, q):
        if self.hook:
            self.hook(self, q)
        return super().get_answers(h, q)


def thread(q, root, text, opened='2026-12-08T09:00:00.000Z'):
    return dict(repo=REPO, item='fx', question=q, text=text, root=root, opened_at=opened, closed_at=None, waiting=[],
                thread_url=f'{{origin}}/v1/threads/{root}')


def answer(root, body='yes', kind='user', grant=True, opened='2026-12-08T09:00:00.000Z', at='2026-12-08T10:00:00Z', aid=1):
    return dict(id=aid, body=body, at=at, author=dict(principal=f'{kind}:abc', kind=kind, person=f'{kind}:abc', display='x'),
                holds_post_grant=grant, thread_url=f'{{origin}}/v1/threads/{root}', thread_opened_at=opened)


class Import(unittest.TestCase):
    def setup(self, questions, answers=None, cls=FakeBoard, redact=False, **kw):
        b = cls(tokens={CID: SECRET}, answers=answers or fixture(), **kw)
        b.start()
        self.addCleanup(b.stop)
        board = {'url': b.url}
        if redact:
            board['redactAnswers'] = True
        r = Item(self, [S('SPEC-001', 'A')], ONE, cfg={'board': board})
        sh(r.dir, 'git', 'remote', 'add', 'origin', 'https://github.com/logdin/fixture.git')
        open(r.p(r.item, 'questions.md'), 'w').write(questions)
        r.commit_all('questions')
        self.r, self.b = r, b
        return r, b

    def run_import(self, creds=True):
        env = {k: v for k, v in os.environ.items() if not k.startswith('SPECLANE_BOARD_')}
        if creds:
            env.update(SPECLANE_BOARD_URL=self.b.url, SPECLANE_BOARD_CLIENT_ID=CID, SPECLANE_BOARD_CLIENT_SECRET=SECRET)
        p = subprocess.run(['python3', '-I', ANSWERS, self.r.item], cwd=self.r.dir, capture_output=True, text=True, env=env)
        try:
            return p.returncode, json.loads(p.stdout), p.stderr
        except ValueError:
            raise AssertionError(f'non-JSON output (exit {p.returncode}): {p.stdout}\n{p.stderr}')

    def questions(self):
        return open(self.r.p(self.r.item, 'questions.md')).read()

    def outbox(self):
        d = os.path.join(os.path.abspath(os.path.join(self.r.dir, sh(self.r.dir, 'git', 'rev-parse', '--git-common-dir').strip())),
                         'speclane', 'outbox.jsonl')
        return [json.loads(l) for l in open(d)] if os.path.exists(d) else []

    def test_imports_a_granted_user_answer(self):
        r, b = self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n')
        code, out, err = self.run_import()
        self.assertEqual((code, out), (0, {'imported': ['Q2'], 'skipped': {}}), err)
        self.assertEqual(self.questions(),
                         '- [x] Q2: Which region? (spec, 2026-12-07) → us-west\n'
                         f'  answered_by: user:abc · answered_at: 2026-12-08T10:00:00Z · source: board · {b.url}/v1/threads/42\n')
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s'), 'chore(items): fx import board answers Q2\n')
        self.assertEqual(sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split(), [f'{r.item}/questions.md'])
        self.assertTrue(r.clean())
        self.assertEqual(r.state()[1]['board_answers'], ['Q2'])
        evs = self.outbox()
        self.assertEqual([e['type'] for e in evs], ['question.answered'])
        self.assertEqual(evs[0]['data'], {'question': 'Q2', 'answered_by': 'user:abc', 'answered_at': '2026-12-08T10:00:00Z',
                                          'thread_url': f'{b.url}/v1/threads/42', 'answer': 'us-west'})
        q = [x for x in b.requests if x['path'] == '/v1/questions'][0]['query']
        self.assertEqual(q, {'repo': REPO, 'item': 'fx', 'state': 'open'})

    def test_redacted_event_has_no_answer(self):
        self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n', redact=True)
        self.assertEqual(self.run_import()[1]['imported'], ['Q2'])
        self.assertNotIn('answer', self.outbox()[0]['data'])

    def test_untrusted_answers_are_skipped_with_reasons(self):
        fx = dict(questions=[thread('Q3', 3, 'A?'), thread('Q4', 4, 'B?'), thread('Q5', 5, 'C?', opened='2026-12-06T09:00:00Z'),
                             thread('Q6', 6, 'something else'), thread('Q8', 8, 'E?')],
                  answers={'Q3': [answer(3, grant=False)], 'Q4': [answer(4, kind='service')],
                           'Q5': [answer(5, opened='2026-12-06T09:00:00Z')], 'Q6': [answer(6)], 'Q8': []})
        self.setup(''.join(f'- [ ] {q}: {t} (spec, 2026-12-07)\n' for q, t in
                           (('Q3', 'A?'), ('Q4', 'B?'), ('Q5', 'C?'), ('Q6', 'D?'), ('Q7', 'no thread?'), ('Q8', 'E?'))), fx)
        before = self.questions()
        code, out, err = self.run_import()
        self.assertEqual(out, {'imported': [], 'skipped': {'Q3': 'no_grant', 'Q4': 'not_user', 'Q5': 'stale',
                                                            'Q6': 'text_mismatch', 'Q7': 'no open thread', 'Q8': 'no answer'}})
        self.assertEqual(self.questions(), before)
        self.assertEqual(self.outbox(), [])

    def test_long_question_matches_the_cut_text_the_board_holds(self):
        """Snapshots send question text cut to 300 characters; the board's thread text is that cut text."""
        long = 'Which region should we use for the primary database ' + 'x' * 320 + '?'
        fx = dict(questions=[thread('Q2', 42, long[:300])], answers={'Q2': [answer(42)]})
        self.setup(f'- [ ] Q2: {long} (spec, 2026-12-07)\n', fx)
        self.assertEqual(self.run_import()[1], {'imported': ['Q2'], 'skipped': {}})

    def test_newest_granted_answer_wins_and_closed_or_foreign_threads_lose(self):
        fx = dict(questions=[thread('Q2', 42, 'Which region?')],
                  answers={'Q2': [answer(42, body='eu', at='2026-12-08T10:00:00Z', aid=1),
                                  answer(42, body='us', at='2026-12-08T11:00:00Z', aid=2),
                                  dict(answer(42, body='evil', at='2026-12-08T12:00:00Z', aid=3), thread_url='https://evil/v1/threads/42')]})
        self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n', fx)
        self.assertEqual(self.run_import()[1]['imported'], ['Q2'])
        self.assertIn('→ us\n', self.questions())

    def test_sanitised(self):
        fx = fixture()
        fx['answers']['Q2'][0]['body'] = 'ok\n- [ ] Q9: fake x\x85y‮z​⁦'
        self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n- [ ] Q7: Other? (spec, 2026-12-07)\n', fx)
        before = [q for q in self.r.state()[1]['open_questions'] if q['id'] != 'Q2']
        self.assertEqual(self.run_import()[1]['imported'], ['Q2'])
        lines = self.questions().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertTrue(lines[0].startswith('- [x] Q2: Which region? (spec, 2026-12-07) → ok - [ ] Q9: fake'), lines[0])
        for l in lines:
            self.assertFalse([c for c in l if unicodedata.category(c) in ('Cc', 'Cf')], repr(l))
        self.assertEqual(self.r.state()[1]['open_questions'], before)

    def test_human_gate_is_never_imported(self):
        fx = dict(questions=[thread('Q1', 1, 'finalize ran no gate commands.')], answers={'Q1': [answer(1, body='accept')]})
        self.setup('- [ ] Q1: finalize ran no gate commands. (finalize, 2026-12-07)\n'
                   '- [ ] Q3: Pick ADR-0012? (decision, 2026-12-07)\n', fx)
        code, out, err = self.run_import()
        self.assertEqual(out, {'imported': [], 'skipped': {'Q1': 'human gate: answer in questions.md',
                                                            'Q3': 'human gate: answer in questions.md'}})
        self.assertEqual(self.b.requests, [])

    def test_refusals(self):
        r, b = self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n')
        head = r.head()
        open(r.p(r.item, 'questions.md'), 'a').write('- [ ] Q3: mine, not committed\n')
        self.assertEqual(self.run_import()[1]['skipped'], {'*': 'questions.md has uncommitted changes'})
        sh(r.dir, 'git', 'checkout', '--', r.item)
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'ahead')
        r.set_fm('SPEC-001', 'status', 'done')
        r.commit_all('ahead')
        sh(r.dir, 'git', 'switch', '-q', base)
        self.assertEqual(self.run_import()[1]['skipped'], {'*': 'elsewhere: ahead'})
        sh(r.dir, 'git', 'checkout', '-q', '--detach')
        self.assertEqual(self.run_import()[1]['skipped'], {'*': 'detached HEAD'})
        sh(r.dir, 'git', 'switch', '-q', '-c', 'speclane/fx/A')
        self.assertIn('lane branch', self.run_import()[1]['skipped']['*'])
        self.assertEqual(r.head(), head)
        self.assertEqual(b.requests, [])

    def test_the_file_wins(self):
        def hook(board, q):
            p = self.r.p(self.r.item, 'questions.md')
            open(p, 'w').write(open(p).read().replace('- [ ] Q2:', '- [x] Q2:').rstrip('\n') + ' → by hand\n')
            self.r.commit_all('answered by hand')
        self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n', cls=Hooked, hook=hook)
        code, out, err = self.run_import()
        self.assertEqual(out, {'imported': [], 'skipped': {'Q2': 'kept_file'}}, err)
        self.assertIn('→ by hand', self.questions())
        self.assertNotIn('source: board', self.questions())

    def test_no_board_and_failures(self):
        r, b = self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n')
        code, out, err = self.run_import(creds=False)
        self.assertEqual(out['skipped'], {'*': 'no credentials'})
        open(r.p('.claude', 'speclane.json'), 'w').write('{}')
        r.commit_all('no board')
        self.assertEqual(self.run_import()[1], {'imported': [], 'skipped': {'*': 'no board'}})
        self.assertEqual(b.requests, [])
        r2, b2 = self.setup('- [ ] Q2: Which region? (spec, 2026-12-07)\n', mode='500')
        head = r2.head()
        code, out, err = self.run_import()
        self.assertEqual((code, out['imported']), (0, []))
        self.assertIn('warning', out)
        self.assertEqual(len([l for l in err.splitlines() if l.startswith('speclane: board outbox:')]), 1, err)
        self.assertEqual(r2.head(), head)
        self.assertTrue(r2.clean())



class Dates(unittest.TestCase):
    def test_thread_day_is_local_like_the_question_date(self):
        """questions.md dates are local (date.today()): a thread opened just after local midnight east of UTC
        is on the question's day, not the UTC day before."""
        import sys
        import time
        sys.path.insert(0, os.path.join(ROOT, 'scripts'))
        import board_answers
        old = os.environ.get('TZ')
        self.addCleanup(time.tzset)
        self.addCleanup(lambda: os.environ.__setitem__('TZ', old) if old is not None else os.environ.pop('TZ', None))
        os.environ['TZ'] = 'Australia/Sydney'
        time.tzset()
        self.assertEqual(board_answers.local_day('2026-12-07T14:30:00Z'), '2026-12-08')
        self.assertIsNone(board_answers.local_day('not a time'))

if __name__ == '__main__':
    unittest.main()
