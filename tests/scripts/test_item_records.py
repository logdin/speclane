"""Scratch-repo tests for scripts/item_records.py and item_state.py --inbox (plan phase 3a).

Run: python3 -m unittest tests/scripts/test_item_records.py   (or tests/run.sh)
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run by path, not only via discover
from test_scripts import ROOT, S, cached, sh
from test_item_state import DIAG, ONE, Item, approvable_item, lead_item, write_handoff

RECORDS = os.path.join(ROOT, 'scripts', 'item_records.py')
ITEM_STATE = os.path.join(ROOT, 'scripts', 'item_state.py')


def run(cwd, script, *args):
    r = subprocess.run(['python3', '-I', script, *args], cwd=cwd, capture_output=True, text=True)
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        raise AssertionError(f'non-JSON output (exit {r.returncode}): {r.stdout}\n{r.stderr}')


def typed(tc, typ, specs=(), lanes=(), **kw):
    r = Item(tc, list(specs), list(lanes), **kw)
    if not specs:
        r.no_specs()
    r.set_readme_fm({'type': typ})
    r.commit_all('chore: item')
    return r


class Records(unittest.TestCase):
    def rec(self, r, *a):
        return run(r.dir, RECORDS, *a)

    def test_human_records_intake_once_type_is_set(self):
        r = typed(self, 'chore')
        code, out = self.rec(r, 'human', r.item)
        self.assertEqual((code, out['recorded'], out['exit']), (0, 'intake', 'pass'))
        self.assertIn('chore(items): fx intake pass', sh(r.dir, 'git', 'log', '-1', '--format=%s'))
        self.assertTrue(r.clean())
        self.assertEqual(r.state()[1]['phase'], 'spec')
        self.assertIsNone(self.rec(r, 'human', r.item)[1]['recorded'])     # nothing left to record

    def test_human_does_nothing_for_legacy_items(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        code, out = self.rec(r, 'human', r.item)
        self.assertEqual((code, out['recorded'], out['phase']), (0, None, 'approve'))
        self.assertFalse(os.path.exists(r.p(r.item, 'phases')))

    def test_write_fail_counts_attempts_then_blocks(self):
        r = typed(self, 'bug')
        self.rec(r, 'human', r.item)
        self.assertEqual(self.rec(r, 'write', r.item, 'diagnose', '--fail', '--why', 'no repro')[1]['attempt'], 1)
        self.assertEqual(self.rec(r, 'write', r.item, 'diagnose', '--fail', '--why', 'still none')[1]['attempt'], 2)
        self.assertEqual(r.state()[1]['state'], 'blocked')

    def test_write_refusals(self):
        r = typed(self, 'bug')
        code, out = self.rec(r, 'write', r.item, 'diagnose', 'observed=x')
        self.assertEqual(code, 1)
        self.assertIn('needs expected', out['errors'][0])
        self.assertIn('keeps no record', self.rec(r, 'write', r.item, 'execute')[1]['errors'][0])
        self.assertIn('not a phase of the bug flow', self.rec(r, 'write', r.item, 'decide', 'files=x')[1]['errors'][0])
        self.rec(r, 'human', r.item)
        self.assertIn('already passed', self.rec(r, 'write', r.item, 'intake', 'type=bug', 'ask=x', 'source=y')[1]['errors'][0])

    def test_write_commits_only_its_own_file(self):
        r = typed(self, 'bug')
        open(r.p('wip.txt'), 'w').write('staged, not mine\n')
        sh(r.dir, 'git', 'add', 'wip.txt')
        open(r.p('loose.txt'), 'w').write('untracked\n')
        code, out = self.rec(r, 'human', r.item)
        self.assertEqual(code, 0, out)
        files = sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split()
        self.assertEqual(files, [f'{r.item}/phases/intake.md'])
        status = sh(r.dir, 'git', 'status', '--porcelain')
        self.assertIn('A  wip.txt', status)
        self.assertIn('?? loose.txt', status)

    def test_quoted_values_round_trip(self):
        r = typed(self, 'bug')
        self.rec(r, 'human', r.item)
        code, out = self.rec(r, 'write', r.item, 'diagnose', *[f'{k}={v}' for k, v in DIAG.items()],
                             'root_cause=compares "UTC" midnight: local # not a comment')
        self.assertEqual(code, 0, out)
        import importlib.util
        spec = importlib.util.spec_from_file_location('item_state', ITEM_STATE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        fm = m.parse_fm(open(r.p(r.item, 'phases', 'diagnose.md')).read())
        self.assertEqual(fm['exit'], 'pass')
        self.assertEqual(fm['root_cause'], 'compares "UTC" midnight: local # not a comment')

    def test_write_warns_about_dropped_keys(self):
        r = typed(self, 'bug')
        self.rec(r, 'human', r.item)
        p = subprocess.run(['python3', '-I', RECORDS, 'write', r.item, 'diagnose', *[f'{k}={v}' for k, v in DIAG.items()], 'Note-1=x'],
                           cwd=r.dir, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout)
        self.assertIn("output key 'Note-1' dropped", p.stderr)
        self.assertNotIn('Note-1', open(r.p(r.item, 'phases', 'diagnose.md')).read())

    def test_human_records_nothing_when_the_item_got_further_elsewhere(self):
        r = typed(self, 'bug')
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'feat')
        self.rec(r, 'human', r.item)                       # intake recorded on feat
        sh(r.dir, 'git', 'switch', '-q', base)
        code, out = self.rec(r, 'human', r.item)
        self.assertEqual((code, out['recorded'], out['elsewhere']['branch']), (0, None, 'feat'))
        self.assertIsNone(out['elsewhere']['worktree'])    # read from a temporary worktree, deleted since: name no folder
        self.assertFalse(os.path.exists(r.p(r.item, 'phases', 'intake.md')))

    def test_redo_removes_from_phase_on_and_refuses_derived(self):
        r = typed(self, 'bug')
        self.rec(r, 'human', r.item)
        self.rec(r, 'write', r.item, 'diagnose', *[f'{k}={v}' for k, v in DIAG.items()])
        code, out = self.rec(r, 'redo', r.item, 'intake')
        self.assertEqual(sorted(out['removed']), ['diagnose', 'intake'])
        self.assertTrue(r.clean())
        self.assertEqual(r.state()[1]['phase'], 'intake')
        code, out = self.rec(r, 'redo', r.item, 'execute')
        self.assertEqual(code, 1)
        self.assertIn('status: approved, rounds: 0', out['errors'][0])

    def test_redo_finalize_refused_for_legacy(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        code, out = self.rec(r, 'redo', r.item, 'finalize')
        self.assertEqual(code, 1)
        self.assertIn('validation-*.md counts instead', out['errors'][0])


WAIVE = {'decide': 'test', 'review': 'test', 'deploy': 'test', 'verify-deployed': 'test'}


def adr(path, status='Accepted (2026-12-08)', tier=None, body=''):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    head = f'# ADR\n\n- **Status:** {status}\n' + (f'- **Tier:** {tier}\n' if tier else '')
    open(path, 'w').write(head + '\n## Context\n\n' + body)


class DecideAcceptance(unittest.TestCase):
    """ADR-0006 SPEC-002: accepted_by / accepted_files on the decide record."""

    def setUp(self):
        self.r = r = typed(self, 'feature')
        os.makedirs(r.p(r.item, 'docs'))
        open(r.p(r.item, 'docs', 'a.md'), 'w').write('# a\n')
        adr(r.p('docs', 'adr', '0009-ask.md'), status='Proposed', tier='ask')
        adr(r.p('docs', 'adr', '0004-prov.md'), status='Accepted, provisional (2026-12-07). Revisit later.')
        r.commit_all('docs')

    def dec(self, *a):
        return run(self.r.dir, RECORDS, 'write', self.r.item, 'decide', *a)

    def assert_refused(self, args, msg=None):
        r = self.r
        head = sh(r.dir, 'git', 'rev-parse', 'HEAD')
        code, out = self.dec(*args)
        self.assertEqual(code, 1, (args, out))
        if msg:
            self.assertIn(msg, out['errors'][0], args)
        self.assertFalse(os.path.exists(r.p(r.item, 'phases', 'decide.md')), args)
        self.assertEqual(sh(r.dir, 'git', 'rev-parse', 'HEAD'), head)
        self.assertEqual(sh(r.dir, 'git', 'diff', '--cached', '--name-only'), '', args)

    def test_acceptance_keys_are_written(self):
        code, out = self.dec('--by', 'human', 'files=docs/a.md', 'accepted_by=human', 'accepted_files=docs/a.md')
        self.assertEqual(code, 0, out)
        text = open(self.r.p(self.r.item, 'phases', 'decide.md')).read()
        self.assertIn('accepted_by: "human"', text)
        self.assertIn('accepted_files: "docs/a.md"', text)

    def test_refusals_write_and_stage_nothing(self):
        ok = ['files=docs/a.md']
        self.assert_refused(['--by', 'human', *ok, 'accepted_by=lead', 'accepted_files=docs/a.md'], 'must be human')
        self.assert_refused([*ok, 'accepted_by=human', 'accepted_files=docs/a.md'], '--by human')
        self.assert_refused(['--fail', '--by', 'human', *ok, 'accepted_by=human', 'accepted_files=docs/a.md'], 'fail record')
        self.assert_refused(['--by', 'human', *ok, 'accepted_by=human'], 'go together')
        self.assert_refused(['--by', 'human', *ok, 'accepted_files=docs/a.md'], 'go together')
        for bad in ('docs/missing.md', 'ADR-9999', '../x.md'):
            self.assert_refused(['--by', 'human', *ok, 'accepted_by=human', f'accepted_files=docs/a.md, {bad}'], bad)
            self.assert_refused(['--by', 'human', f'files=docs/a.md, {bad}', 'accepted_by=human', 'accepted_files=docs/a.md'], bad)
        self.assert_refused(['--by', 'human', *ok, 'accepted_by=human', 'accepted_files=docs/a.md, ADR-0009'], 'not Accepted')
        r = self.r
        head = sh(r.dir, 'git', 'rev-parse', 'HEAD')
        code, out = run(r.dir, RECORDS, 'write', r.item, 'intake', '--by', 'human', 'type=feature', 'ask=x', 'source=y',
                        'accepted_by=human', 'accepted_files=docs/a.md')
        self.assertEqual(code, 1)
        self.assertIn('only a decide record', out['errors'][0])
        self.assertFalse(os.path.exists(r.p(r.item, 'phases', 'intake.md')))
        self.assertEqual(sh(r.dir, 'git', 'rev-parse', 'HEAD'), head)

    def test_provisional_accepted_adr_is_accepted(self):
        code, out = self.dec('--by', 'human', 'files=docs/a.md, ADR-0004', 'accepted_by=human', 'accepted_files=docs/a.md, ADR-0004')
        self.assertEqual(code, 0, out)

    def test_files_only_still_writes(self):
        run(self.r.dir, RECORDS, 'human', self.r.item)
        code, out = self.dec('files=docs/a.md')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.r.state()[1]['phase'], 'review')


class Finalize(unittest.TestCase):
    """plan phase 3b: finalize's record, committed with its reports; verdicts pass, fail, unverified."""

    def setUp(self):
        self.r = cached(self, self.fixture, 'Finalize')

    def fixture(self, tc):
        """Built once per process; setUp gives each test its own copy (test_scripts.cached)."""
        r = self.r = Item(tc, [S('SPEC-001', 'A', status='done')], ONE)
        r.set_readme_fm({'type': 'feature', 'waivers': WAIVE})
        r.commit_all('feature item')
        self.assertEqual(run(r.dir, RECORDS, 'human', r.item)[1]['recorded'], 'intake')
        self.assertEqual(r.state()[1]['phase'], 'finalize')
        self.gate(True)
        return r

    def gate(self, on):
        """Configure gate commands (on) or none (off), committed, as finalize's verdict rule reads them."""
        os.makedirs(self.r.p('.claude'), exist_ok=True)
        cmds = {'test': 'true', 'analyze': None} if on else {'test': None, 'analyze': None}
        open(self.r.p('.claude', 'speclane.json'), 'w').write(json.dumps({'commands': cmds}))
        self.r.commit_all('gate on' if on else 'gate off')

    def report(self, name='validation-d.md'):
        os.makedirs(self.r.p(self.r.item, 'reports'), exist_ok=True)
        open(self.r.p(self.r.item, 'reports', name), 'w').write('# report\n')
        return f'reports/{name}'

    def fin(self, *a):
        return run(self.r.dir, RECORDS, 'finalize', self.r.item, *a)

    def test_pass_commits_record_and_reports_only(self):
        r = self.r
        rep, ver = self.report(), self.report('verify-d.md')
        open(r.p('wip.txt'), 'w').write('staged\n')
        sh(r.dir, 'git', 'add', 'wip.txt')
        self.assertEqual(self.fin('--check')[1]['ok'], True)
        code, out = self.fin('--verdict', 'pass', '--report', rep, '--with', ver, '--advisory', '1 critical review finding')
        self.assertEqual((code, out['exit']), (0, 'pass'), out)
        files = sorted(sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())
        self.assertEqual(files, sorted(f'{r.item}/{f}' for f in ('phases/finalize.md', rep, ver)))
        self.assertIn('fx finalize pass', sh(r.dir, 'git', 'log', '-1', '--format=%s'))
        self.assertIn('A  wip.txt', sh(r.dir, 'git', 'status', '--porcelain'))
        self.assertEqual(r.state()[1]['state'], 'done')
        code, out = self.fin('--check')
        self.assertIn('already passed', out['errors'][0])

    def test_fail_twice_blocks_with_the_reason(self):
        rep = self.report()
        self.assertEqual(self.fin('--verdict', 'fail', '--report', rep, '--why', 'npm test exited 1')[1]['attempt'], 1)
        self.assertEqual(self.r.state()[1]['state'], 'active')
        self.assertEqual(self.fin('--verdict', 'fail', '--report', rep, '--why', 'npm test exited 1')[1]['attempt'], 2)
        out = self.r.state()[1]
        self.assertEqual(out['state'], 'blocked')
        self.assertIn('npm test exited 1', out['why'])
        code, out = self.fin('--check')                             # the block holds until redo
        self.assertEqual(code, 1)
        self.assertIn('--redo finalize', out['errors'][0])
        self.assertEqual(run(self.r.dir, RECORDS, 'redo', self.r.item, 'finalize')[1]['removed'], ['finalize'])
        self.assertEqual(self.fin('--check')[1]['ok'], True)

    def test_unverified_asks_once_and_burns_no_attempt(self):
        r, rep = self.r, self.report()
        self.gate(False)
        code, out = self.fin('--verdict', 'unverified', '--report', rep)
        self.assertEqual((code, out['exit'], out['attempt']), (0, 'unverified', 0), out)
        self.assertIn(f'{r.item}/questions.md', sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())
        st = r.state()[1]
        self.assertEqual((st['phase'], st['state'], st['why']), ('finalize', 'waiting-on-human', 'answer Q1 in questions.md'))
        self.fin('--verdict', 'unverified', '--report', rep)       # still open: no second question
        self.assertEqual(open(r.p(r.item, 'questions.md')).read().count('(finalize, '), 1)
        self.gate(True)
        self.assertEqual(self.fin('--verdict', 'fail', '--report', rep)[1]['attempt'], 1)
        self.assertEqual(r.state()[1]['state'], 'active')            # one real failure: not blocked; Q1 superseded

    def test_fail_then_unverified_keeps_the_fail_count(self):
        rep = self.report()
        self.fin('--verdict', 'fail', '--report', rep)
        self.gate(False)
        self.assertEqual(self.fin('--verdict', 'unverified', '--report', rep)[1]['attempt'], 1)
        self.gate(True)
        self.assertEqual(self.fin('--verdict', 'fail', '--report', rep)[1]['attempt'], 2)
        self.assertEqual(self.r.state()[1]['state'], 'blocked')

    def answer(self, text):
        p = self.r.p(self.r.item, 'questions.md')
        t = open(p).read().replace('- [ ] Q1:', '- [x] Q1:').rstrip('\n') + f' → {text}\n'
        open(p, 'w').write(t)

    def test_accept_records_a_manual_pass(self):
        r = self.r
        self.gate(False)
        self.fin('--verdict', 'unverified', '--report', self.report())
        self.answer('accept, docs only')
        code, out = run(r.dir, RECORDS, 'human', r.item)
        self.assertEqual((code, out['recorded'], out['exit']), (0, 'finalize', 'pass'), out)
        rec = open(r.p(r.item, 'phases', 'finalize.md')).read()
        for line in ('manual: "true"', 'checked_by: "human"', 'verdict: "unverified"', 'question: "Q1"', 'report: "reports/validation-d.md"'):
            self.assertIn(line, rec)
        self.assertTrue(r.clean())                                  # the answer went in with the record
        self.assertEqual(r.state()[1]['state'], 'done')

    def test_board_answer_never_records_a_manual_pass(self):
        # ADR-0005 bridge SPEC-009: a `source: board` answer to the finalize question records nothing.
        r = self.r
        self.gate(False)
        self.fin('--verdict', 'unverified', '--report', self.report())
        self.answer('accept')
        p = r.p(r.item, 'questions.md')
        open(p, 'a').write('  answered_by: user:x · answered_at: 2026-12-09T10:00:00Z · source: board · https://b/v1/threads/1\n')
        self.assertIsNone(run(r.dir, RECORDS, 'human', r.item)[1]['recorded'])
        self.assertEqual(r.state()[1]['phase'], 'finalize')

    def test_other_answers_record_nothing(self):
        r = self.r
        self.gate(False)
        self.fin('--verdict', 'unverified', '--report', self.report())
        self.answer('I will add commands')
        self.assertIsNone(run(r.dir, RECORDS, 'human', r.item)[1]['recorded'])
        self.assertEqual(r.state()[1]['phase'], 'finalize')

    def test_verdict_must_match_the_configured_gate(self):
        rep = self.report()
        code, out = self.fin('--verdict', 'unverified', '--report', rep)       # gate commands configured
        self.assertEqual(code, 1)
        self.assertIn('configures some', out['errors'][0])
        self.gate(False)
        for v in ('pass', 'fail'):
            code, out = self.fin('--verdict', v, '--report', rep)
            self.assertEqual(code, 1)
            self.assertIn('configures none', out['errors'][0])
        self.assertFalse(os.path.exists(self.r.p(self.r.item, 'phases', 'finalize.md')))

    def test_a_later_pass_closes_the_stale_question(self):
        r, rep = self.r, self.report()
        self.gate(False)
        self.fin('--verdict', 'unverified', '--report', rep)
        self.gate(True)                                              # commands configured since
        code, out = self.fin('--verdict', 'pass', '--report', rep)
        self.assertEqual(code, 0, out)
        q = open(r.p(r.item, 'questions.md')).read()
        self.assertRegex(q, r'^- \[x\] Q1: .*\(finalize, [^)]*\) → superseded by finalize pass$')
        self.assertIn(f'{r.item}/questions.md', sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())
        self.assertEqual(r.state()[1]['state'], 'done')              # not held by the old question
        self.assertTrue(r.clean())

    def test_refusals(self):
        rep = self.report()
        for args, msg in ((['--verdict', 'maybe', '--report', rep], 'must be one of'),
                          (['--verdict', 'pass', '--report', '../../../../README.md'], 'not a file inside'),
                          (['--verdict', 'pass', '--report', rep, '--with', 'reports/nope.md'], 'not a file inside'),
                          (['--verdict', 'pass'], '--report is required')):
            code, out = self.fin(*args)
            self.assertEqual(code, 1, args)
            self.assertIn(msg, out['errors'][0])
        self.assertFalse(os.path.exists(self.r.p(self.r.item, 'phases', 'finalize.md')))

    def test_refused_before_its_phase(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        r.set_readme_fm({'type': 'feature', 'waivers': WAIVE})
        r.commit_all('feature item')
        run(r.dir, RECORDS, 'human', r.item)
        code, out = run(r.dir, RECORDS, 'finalize', r.item, '--check')
        self.assertEqual(code, 1)
        self.assertIn('is at approve, not finalize', out['errors'][0])

    def test_failed_commit_leaves_no_record(self):
        r, rep = self.r, self.report()
        hook = r.p('.git', 'hooks', 'pre-commit')
        open(hook, 'w').write('#!/bin/sh\nexit 1\n')
        os.chmod(hook, 0o755)
        ver = self.report('verify-d.md')
        sh(r.dir, 'git', 'add', '--', f'{r.item}/{ver}')                  # one you had staged yourself
        code, out = self.fin('--verdict', 'pass', '--report', rep, '--with', ver)
        self.assertEqual(code, 1)
        self.assertIn('exit 1', out['errors'][0])
        self.assertIn('hook', out['errors'][0])                      # says why, even when the hook printed nothing
        self.assertFalse(os.path.exists(r.p(r.item, 'phases', 'finalize.md')))
        status = sh(r.dir, 'git', 'status', '--porcelain')
        self.assertNotIn('phases/finalize.md', status)
        self.assertIn(f'?? {r.item}/{rep}', status)                  # the report it staged is unstaged again
        self.assertIn(f'A  {r.item}/{ver}', status)                  # yours stays staged
        self.assertEqual(r.state()[1]['phase'], 'finalize')

    def test_legacy_and_chore_get_no_record(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        os.makedirs(r.p(r.item, 'reports'))
        open(r.p(r.item, 'reports', 'validation-d.md'), 'w').write('x\n')
        head = sh(r.dir, 'git', 'rev-parse', 'HEAD')
        code, out = run(r.dir, RECORDS, 'finalize', r.item, '--verdict', 'pass', '--report', 'reports/validation-d.md')
        self.assertEqual((code, out['recorded']), (0, None))
        self.assertIn('legacy item', out['why'])
        self.assertEqual(sh(r.dir, 'git', 'rev-parse', 'HEAD'), head)
        self.assertFalse(os.path.exists(r.p(r.item, 'phases')))
        c = typed(self, 'chore', [S('SPEC-001', 'A', status='done')], ONE)
        self.assertIsNone(run(c.dir, RECORDS, 'finalize', c.item, '--check')[1]['recorded'])


class Inbox(unittest.TestCase):
    def setUp(self):
        self.r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        self.wt = tempfile.mkdtemp(prefix='speclane-wt-')
        os.rmdir(self.wt)
        self.addCleanup(shutil.rmtree, self.wt, True)
        self.base = sh(self.r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()

    def test_other_worktree_counts_with_uncommitted_approval_and_next_is_refused_here(self):
        r = self.r
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', self.wt)
        p = os.path.join(self.wt, r.item, 'specs', 'SPEC-001-x.md')
        t = open(p).read().replace('status: draft', 'status: approved')
        open(p, 'w').write(t)                    # approved in the other worktree, not committed
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        self.assertEqual(code, 0, out)
        row = {i['item']: i for i in out['items']}['fx']
        self.assertEqual((row['branch'], row['current'], row['phase']), ('feat', False, 'execute'))
        self.assertEqual(sorted(c['branch'] for c in row['copies']), sorted([self.base, 'feat']))
        code, one = run(r.dir, ITEM_STATE, r.item)
        self.assertEqual(one['elsewhere']['branch'], 'feat')
        self.assertIn(one['elsewhere']['worktree'], (self.wt, os.path.realpath(self.wt)))   # a real worktree is named
        code, here = run(self.wt, ITEM_STATE, r.item)  # in the furthest worktree itself: nothing elsewhere
        self.assertIsNone(here['elsewhere'])

    def approve_on(self, cwd):
        p = os.path.join(cwd, self.r.item, 'specs', 'SPEC-001-x.md')
        t = open(p).read().replace('status: draft', 'status: approved')
        open(p, 'w').write(t)

    def test_lane_branches_are_never_copies(self):
        # parallel-lanes SPEC-003: lane branches (with or without a lane worktree) hold copies of the item
        r = self.r
        sh(r.dir, 'git', 'switch', '-q', '-c', 'speclane/fx/A')      # no worktree: would get a temporary checkout
        self.approve_on(r.dir); r.commit_all('approve on lane A')
        sh(r.dir, 'git', 'switch', '-q', self.base)
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'speclane/fx/B', self.wt)
        self.approve_on(self.wt)                                     # a lane worktree, further than the session branch
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        self.assertEqual(code, 0, out)
        rows = [i for i in out['items'] if i['item'] == 'fx']
        self.assertEqual(len(rows), 1)
        self.assertEqual([c['branch'] for c in rows[0]['copies']], [self.base])
        self.assertEqual((rows[0]['branch'], rows[0]['current']), (self.base, True))
        code, one = run(r.dir, ITEM_STATE, r.item)
        self.assertEqual((code, one['elsewhere']), (0, None))

    def test_refuses_inside_a_lane_worktree(self):
        r = self.r
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'speclane/fx/B', self.wt)
        for arg in ('--inbox', r.item):
            code, out = run(self.wt, ITEM_STATE, arg)
            self.assertNotEqual(code, 0, arg)
            self.assertEqual(out['state'], 'error')
            self.assertIn('run this from the session worktree, not a lane worktree', out['errors'])

    def test_branch_in_no_worktree_is_read_and_leaves_nothing_behind(self):
        r = self.r
        sh(r.dir, 'git', 'switch', '-q', '-c', 'other')
        os.makedirs(r.p(r.work_dir, 'items', 'zz', 'specs'))
        open(r.p(r.work_dir, 'items', 'zz', 'README.md'), 'w').write('---\ntype: chore\n---\n# zz\n')
        shutil.rmtree(r.p(r.work_dir, 'items', 'zz', 'specs'))
        r.commit_all('zz')
        sh(r.dir, 'git', 'switch', '-q', self.base)
        before = sh(r.dir, 'git', 'worktree', 'list', '--porcelain')
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        rows = {i['item']: i for i in out['items']}
        self.assertEqual((rows['zz']['branch'], rows['zz']['phase'], rows['zz']['state']), ('other', 'intake', 'waiting-on-human'))
        self.assertEqual(rows['zz']['current'], False)
        self.assertEqual(out['items'][0]['state'], 'waiting-on-human')
        self.assertEqual(sh(r.dir, 'git', 'worktree', 'list', '--porcelain'), before)
        self.assertTrue(r.clean())

    def test_dropped_copy_beats_a_live_one(self):
        r = self.r
        sh(r.dir, 'git', 'switch', '-q', '-c', 'drop')
        p = r.p(r.item, 'README.md')
        open(p, 'w').write('---\nstate: dropped\ndropped_reason: not needed\n---\n' + open(p).read())
        r.commit_all('drop')
        code, out = run(r.dir, ITEM_STATE, r.item)
        self.assertEqual((out['state'], out['elsewhere']), ('dropped', None))
        rows = {i['item']: i for i in run(r.dir, ITEM_STATE, '--inbox')[1]['items']}
        self.assertEqual((rows['fx']['branch'], rows['fx']['state']), ('drop', 'dropped'))

    def test_bad_config_on_another_branch_is_one_error_row(self):
        r = self.r
        sh(r.dir, 'git', 'switch', '-q', '-c', 'broken')
        os.makedirs(r.p('.claude'), exist_ok=True)
        open(r.p('.claude', 'speclane.json'), 'w').write('{nope')
        r.commit_all('broken config')
        sh(r.dir, 'git', 'switch', '-q', self.base)
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        self.assertEqual(code, 0, out)
        rows = {i['item']: i for i in out['items']}
        self.assertEqual(rows['(broken)']['state'], 'error')
        self.assertEqual(rows['fx']['branch'], self.base)
        code, one = run(r.dir, ITEM_STATE, r.item)
        self.assertEqual((code, one['state'], one['elsewhere']), (0, 'waiting-on-human', None))

    def test_reading_another_branch_runs_no_hooks(self):
        r = self.r
        sh(r.dir, 'git', 'branch', 'other')
        fired = r.p('fired')
        hook = r.p('.git', 'hooks', 'post-checkout')
        open(hook, 'w').write(f'#!/bin/sh\necho x >> "{fired}"\n')
        os.chmod(hook, 0o755)
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(fired))

    def test_a_tag_named_like_a_branch_changes_nothing(self):
        r = self.r
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', self.wt)
        p = os.path.join(self.wt, r.item, 'specs', 'SPEC-001-x.md')
        text = open(p).read().replace('status: draft', 'status: approved')
        open(p, 'w').write(text)
        sh(r.dir, 'git', 'switch', '-q', '-c', 'other')
        os.makedirs(r.p(r.work_dir, 'items', 'zz'))
        open(r.p(r.work_dir, 'items', 'zz', 'README.md'), 'w').write('---\ntype: chore\n---\n# zz\n')
        r.commit_all('zz')
        sh(r.dir, 'git', 'switch', '-q', self.base)
        sh(r.dir, 'git', 'tag', 'feat')
        sh(r.dir, 'git', 'tag', 'other')
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        rows = {i['item']: i for i in out['items']}
        self.assertEqual((rows['fx']['branch'], rows['fx']['phase']), ('feat', 'execute'))   # still matched to its worktree
        self.assertEqual(rows['zz']['branch'], 'other')
        self.assertNotIn('heads/', json.dumps(out))

    def test_reading_another_branch_writes_only_item_folders(self):
        r = self.r
        log = r.p('.git', 'smudge.log')
        sh(r.dir, 'git', 'config', 'filter.logit.smudge', f'sh -c "echo run >> {log}; cat"')
        sh(r.dir, 'git', 'config', 'filter.logit.clean', 'cat')
        sh(r.dir, 'git', 'switch', '-q', '-c', 'other')
        open(r.p('.gitattributes'), 'w').write('*.bin filter=logit\n')
        open(r.p('big.bin'), 'w').write('pretend LFS\n')
        os.makedirs(r.p('out'), exist_ok=True)
        open(r.p('out', 'SPEC-001.txt'), 'w').write('SPEC-001\n')     # the spec's own file, outside workDir
        p = r.p(r.item, 'specs', 'SPEC-001-x.md')
        text = open(p).read().replace('status: draft', 'status: approved')
        open(p, 'w').write(text)
        r.commit_all('other: approve, with a filtered file')
        sh(r.dir, 'git', 'switch', '-q', self.base)
        if os.path.exists(log):
            os.remove(log)
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        self.assertEqual(code, 0, out)
        row = {i['item']: i for i in out['items']}['fx']
        self.assertEqual((row['branch'], row['phase'], row['worktree']), ('other', 'execute', None))
        self.assertEqual(row['dirty'], [])                          # files never written don't show as deleted
        self.assertFalse(os.path.exists(log), 'a smudge filter ran on a file outside the item folders')
        self.assertNotIn('worktreeConfig', sh(r.dir, 'git', 'config', '--list'))

    def test_a_question_holds_the_item_and_answering_resumes_it(self):
        r = self.r
        r.set_fm('SPEC-001', 'status', 'approved')
        r.commit_all('approve')
        inbox = lambda: {i['item']: i for i in run(r.dir, ITEM_STATE, '--inbox')[1]['items']}['fx']
        self.assertEqual((inbox()['phase'], inbox()['state']), ('execute', 'active'))
        open(r.p(r.item, 'questions.md'), 'w').write('- [ ] Q1: Which time zone? (execute, 2026-12-07)\n')
        row = inbox()
        self.assertEqual((row['state'], row['why']), ('waiting-on-human', 'answer Q1 in questions.md'))
        open(r.p(r.item, 'questions.md'), 'w').write('- [x] Q1: Which time zone? (execute, 2026-12-07) → UTC\n')
        self.assertEqual((inbox()['phase'], inbox()['state']), ('execute', 'active'))


class LeadCommands(unittest.TestCase):
    """ADR-0006 SPEC-005: lead-check and approve --lead."""

    def ready(self, **kw):
        r = approvable_item(self, **kw)
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        return r

    def snap(self, r):
        return (sh(r.dir, 'git', 'rev-parse', 'HEAD'), r.digest(), sh(r.dir, 'git', 'status', '--porcelain'))

    def refused(self, r, args, msg):
        before = self.snap(r)
        code, out = run(r.dir, RECORDS, 'approve', *args)
        self.assertEqual(code, 1, (args, out))
        self.assertIn(msg, ' | '.join(out['errors']), args)
        self.assertEqual(self.snap(r), before, args)
        return out

    def test_lead_check_on_and_off(self):
        r = lead_item(self)
        code, out = run(r.dir, RECORDS, 'lead-check', r.item)
        self.assertEqual(code, 0, out)
        self.assertEqual(out, r.state()[1]['lead'])
        self.assertTrue(out['on'])
        W = {'review': 'none'}
        for kw in (dict(cfg=None), dict(cfg={'flows': {'feature': {'lead': False}}}), dict(cfg={'flows': {'feature': {'lead': True, 'waive': W}}}),
                   dict(readme={'type': 'feature', 'waivers': W}), dict(decide=False), dict(accepted=None),
                   dict(accepted='docs/plan.md, docs/missing.md'), dict(rows=())):
            r = lead_item(self, **kw)
            if kw.get('rows') == ():
                open(r.p(r.item, 'docs', 'plan.md'), 'w').write('# no breakdown\n')
                r.commit_all('no breakdown')
            code, out = run(r.dir, RECORDS, 'lead-check', r.item)
            self.assertEqual(code, 1, kw)
            self.assertFalse(out['on'])
            self.assertEqual(out['why'], r.state()[1]['lead']['why'], kw)
            self.assertTrue(out['why'], kw)

    def test_approve_lead_commits_exactly_the_specs(self):
        r = self.ready()
        before = {s: r.spec_text(s) for s in ('SPEC-001', 'SPEC-002')}
        open(r.p('wip.txt'), 'w').write('not mine\n')
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 0, out)
        for s in ('SPEC-001', 'SPEC-002'):
            want = before[s].replace('status: draft\n', 'status: approved\napproved_by: lead\n', 1)
            self.assertEqual(r.spec_text(s), want)
        files = sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split()
        self.assertEqual(sorted(files), [f'{r.item}/specs/SPEC-001-x.md', f'{r.item}/specs/SPEC-002-x.md'])
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s').strip(), 'chore(items): fx approve (lead) SPEC-001, SPEC-002')
        self.assertIn('?? wip.txt', sh(r.dir, 'git', 'status', '--porcelain'))
        self.assertEqual(r.state()[1]['phase'], 'execute')

    def test_approve_lead_replaces_a_stale_approved_by(self):
        r = approvable_item(self)
        text = r.spec_text('SPEC-001')
        stale = text.replace('status: draft\n', 'status: draft\napproved_by: lead\n', 1)
        self.assertNotEqual(stale, text)
        with open(r.p(r.item, 'specs', 'SPEC-001-x.md'), 'w') as f:
            f.write(stale)
        r.commit_all('stale approved_by')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 0, out)
        self.assertEqual(r.spec_text('SPEC-001').count('approved_by:'), 1)

    def test_approve_lead_takes_changed_readme_plan_and_report_only(self):
        r = self.ready()
        os.makedirs(r.p(r.item, 'context'))
        open(r.p(r.item, 'context', 'PLAN.md'), 'w').write('plan\n')
        with open(r.p(r.item, 'README.md'), 'a') as f:
            f.write('\nmore\n')
        open(r.p(r.item, 'notes.md'), 'w').write('not this\n')
        code, out = run(r.dir, RECORDS, 'approve', r.item, '--lead', 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 0, out)
        files = sorted(sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())
        self.assertEqual(files, sorted(f'{r.item}/{f}' for f in ('README.md', 'context/PLAN.md', 'specs/SPEC-001-x.md', 'specs/SPEC-002-x.md')))
        self.assertIn('notes.md', sh(r.dir, 'git', 'status', '--porcelain'))

    def test_refusals_change_nothing(self):
        r = self.ready()
        self.refused(r, [r.item, 'SPEC-001'], 'you approve by hand')
        self.refused(r, ['--lead', r.item, 'SPEC-009'], 'SPEC-009: no such spec')
        open(r.p(r.item, 'specs', 'SPEC-002-x.md'), 'a').write('edited\n')
        out = self.refused(r, ['--lead', r.item, 'SPEC-001', 'SPEC-002'], 'SPEC-002: changed since its hand-off check')
        self.assertEqual(len(out['errors']), 1)
        r = self.ready(typ='refactor')
        self.refused(r, ['--lead', r.item, 'SPEC-001'], "approve isn't leadable for refactor: approvals stay yours")
        r = self.ready(cfg=None)
        self.refused(r, ['--lead', r.item, 'SPEC-001'], 'lead mode is off: not opted in')
        r = self.ready(review=False)                                     # at review, not approve
        self.refused(r, ['--lead', r.item, 'SPEC-001'], 'not approve (active)')
        r = self.ready(rows=(('SPEC-001', 'SPEC-001 title'),))           # approve is waiting on you
        self.refused(r, ['--lead', r.item, 'SPEC-001'], 'not approve (active)')
        r = self.ready()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'speclane/x/A')
        self.refused(r, ['--lead', r.item, 'SPEC-001'], 'lane branch speclane/x/A')

    def test_named_spec_that_is_not_a_draft(self):
        specs = [S('SPEC-001', 'A', status='approved'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'])]
        r = approvable_item(self, specs=specs)
        write_handoff(r, clean=('SPEC-002',), checked=['SPEC-002'])
        self.refused(r, ['--lead', r.item, 'SPEC-001', 'SPEC-002'], 'SPEC-001 is not a draft (status: approved)')
        r.set_fm('SPEC-001', 'status', 'deferred')
        self.refused(r, ['--lead', r.item, 'SPEC-001'], 'SPEC-001 is not a draft (status: deferred)')

    def test_refused_when_the_item_got_further_elsewhere(self):
        r = self.ready()
        wt = tempfile.mkdtemp(prefix='speclane-wt-')
        os.rmdir(wt)
        self.addCleanup(shutil.rmtree, wt, True)
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', wt)
        for s in ('SPEC-001', 'SPEC-002'):
            p = os.path.join(wt, r.item, 'specs', f'{s}-x.md')
            text = open(p).read()
            open(p, 'w').write(text.replace('status: draft', 'status: approved'))
        self.refused(r, ['--lead', r.item, 'SPEC-001', 'SPEC-002'], 'got further on branch feat')

    def test_a_rejected_commit_leaves_every_spec_and_a_retry_works(self):
        r = self.ready()
        before = self.snap(r)
        hook = r.p('.git', 'hooks', 'pre-commit')
        open(hook, 'w').write('#!/bin/sh\nexit 1\n')
        os.chmod(hook, 0o755)
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 1, out)
        self.assertEqual(self.snap(r), before)
        os.remove(hook)
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 0, out)
        self.assertEqual(r.fm('SPEC-001', 'approved_by'), 'lead')


class HandoffRecord(unittest.TestCase):
    """ADR-0006 SPEC-006: handoff-record writes the hash-bound report and commits it with the drafts."""

    GOOD = dict(summary='One warning.', findings=[
        dict(spec='SPEC-002', severity='warning', check='size', detail='a | b\nc', ref='specs/SPEC-002-x.md:3'),
        dict(spec='SPEC-001', severity='note', check='x', detail='d', ref='r')], clean=['SPEC-001'])

    def json_file(self, data):
        d = tempfile.mkdtemp(prefix='speclane-json-')
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, 'h.json')
        open(p, 'w').write(data if isinstance(data, str) else json.dumps(data))
        return p

    def record(self, r, data=None):
        return run(r.dir, RECORDS, 'handoff-record', r.item, '--json', self.json_file(data or self.GOOD))

    def test_report_round_and_checked_in_one_commit(self):
        r = approvable_item(self)
        code, out = self.record(r)
        self.assertEqual(code, 0, out)
        text = open(r.p(r.item, 'reports', 'handoff-check.md')).read()
        self.assertTrue(text.startswith('# Hand-off check: fx\n'))
        for want in ('**Date**: ', '**Summary**: One warning.', '## Warnings', '## Notes', '**Clean**: SPEC-001', '**Round**: 1',
                     '| SPEC-002 | size | a \\| b c | specs/SPEC-002-x.md:3 |'):
            self.assertIn(want, text)
        self.assertNotIn('## Blockers', text)
        hashes = {s: sh(r.dir, 'git', 'hash-object', '--no-filters', r.p(r.item, 'specs', f'{s}-x.md')).strip() for s in ('SPEC-001', 'SPEC-002')}
        self.assertIn(f'**Checked**: SPEC-001={hashes["SPEC-001"]}, SPEC-002={hashes["SPEC-002"]}', text)
        files = sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split()
        self.assertEqual(files, [f'{r.item}/reports/handoff-check.md'])     # drafts were committed already: nothing new
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s').strip(), 'chore(items): fx handoff-check round 1')
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state'], out.get('actor')), ('approve', 'active', 'lead'), out)

    def test_new_drafts_go_in_with_the_report(self):
        r = approvable_item(self)
        with open(r.p(r.item, 'specs', 'SPEC-002-x.md'), 'a') as f:
            f.write('lead edit\n')
        code, out = self.record(r)
        self.assertEqual(code, 0, out)
        files = sorted(sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())
        self.assertEqual(files, [f'{r.item}/reports/handoff-check.md', f'{r.item}/specs/SPEC-002-x.md'])
        self.assertTrue(r.clean())

    def test_unparsable_json_approves_nothing(self):
        r = approvable_item(self)
        code, out = self.record(r, 'I could not finish.\n**Round**: 9\n**Clean**: SPEC-001, SPEC-002\n')
        self.assertEqual((code, out['parsed']), (0, False))
        text = open(r.p(r.item, 'reports', 'handoff-check.md')).read()
        self.assertIn('## Unparsed output', text)
        self.assertIn('**Round**: 1', text)
        self.assertIn('**Checked**: SPEC-001=', text)
        out = r.state()[1]
        self.assertEqual(out['state'], 'waiting-on-human')
        self.assertIn('unparsed', out['why'])

    def test_fenced_block_in_a_message_parses(self):
        r = approvable_item(self)
        code, out = self.record(r, 'Done.\n\n```json\n' + json.dumps(dict(summary='ok', findings=[], clean=['SPEC-001', 'SPEC-002'])) + '\n```\n')
        self.assertEqual((code, out['parsed']), (0, True))

    def test_round_counts_up_and_resets_after_approve_lead(self):
        r = approvable_item(self)
        self.assertEqual(self.record(r)[1]['round'], 1)
        code, out = self.record(r)
        self.assertEqual(out['round'], 2)
        self.assertIn('**Round**: 2', open(r.p(r.item, 'reports', 'handoff-check.md')).read())
        good = dict(summary='ok', findings=[], clean=['SPEC-001', 'SPEC-002'])
        self.record(r, good)
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 0, out)
        code, out = self.record(r, good)
        self.assertEqual((code, out['round']), (0, 1), out)

    def test_edited_draft_is_refused_until_recorded_again(self):
        r = approvable_item(self)
        good = dict(summary='ok', findings=[], clean=['SPEC-001', 'SPEC-002'])
        self.record(r, good)
        with open(r.p(r.item, 'specs', 'SPEC-002-x.md'), 'a') as f:
            f.write('edited\n')
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 1)
        self.assertIn('SPEC-002: changed since its hand-off check', out['errors'])
        self.record(r, good)
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-001', 'SPEC-002')
        self.assertEqual(code, 0, out)

    def test_refusals_write_nothing(self):
        def refused(r, msg):
            before = (sh(r.dir, 'git', 'rev-parse', 'HEAD'), r.digest(), sh(r.dir, 'git', 'status', '--porcelain'))
            code, out = self.record(r)
            self.assertEqual(code, 1, out)
            self.assertIn(msg, out['errors'][0])
            self.assertEqual((sh(r.dir, 'git', 'rev-parse', 'HEAD'), r.digest(), sh(r.dir, 'git', 'status', '--porcelain')), before)
        refused(approvable_item(self, cfg=None), 'lead mode is off')
        r = approvable_item(self)
        sh(r.dir, 'git', 'switch', '-q', '-c', 'speclane/fx/A')
        refused(r, 'lane branch')
        r = approvable_item(self)
        wt = tempfile.mkdtemp(prefix='speclane-wt-')
        os.rmdir(wt)
        self.addCleanup(shutil.rmtree, wt, True)
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', wt)
        for s in ('SPEC-001', 'SPEC-002'):
            p = os.path.join(wt, r.item, 'specs', f'{s}-x.md')
            text = open(p).read()
            open(p, 'w').write(text.replace('status: draft', 'status: approved'))
        refused(r, 'got further on branch feat')


class Decisions(unittest.TestCase):
    """ADR-0006 SPEC-007: the decisions log."""

    def setUp(self):
        import datetime
        self.today = datetime.date.today().isoformat()
        self.r = r = lead_item(self, commit=False)
        adr(r.p('docs', 'adr', '0006-lead.md'))
        r.commit_all('lead item')

    def dec(self, *a):
        return run(self.r.dir, RECORDS, 'decision', self.r.item, *a)

    def log(self):
        return open(self.r.p(self.r.item, 'decisions.md')).read()

    def files(self):
        return sorted(sh(self.r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())

    def test_fits_appends_and_commits_only_the_log(self):
        code, out = self.dec('--tier', 'fits', '--adr', 'ADR-0006', '--text', 'x')
        self.assertEqual(code, 0, out)
        self.assertIn(f'- {self.today} · fits · ADR-0006 · x\n', self.log())
        self.assertEqual(self.files(), [f'{self.r.item}/decisions.md'])
        self.assertTrue(self.r.clean())

    def test_review_marks_and_unresolved_adr(self):
        self.assertEqual(self.dec('--tier', 'extends', '--adr', 'ADR-0006', '--text', 'a')[0], 0)
        self.assertEqual(self.dec('--tier', 'fits', '--adr', 'none', '--text', 'b')[0], 0)
        self.assertIn(f'- {self.today} · extends · ADR-0006 · [review] a\n', self.log())
        self.assertIn(f'- {self.today} · fits · none · [review] b\n', self.log())
        code, out = self.dec('--tier', 'fits', '--adr', 'ADR-0042', '--text', 'c')
        self.assertEqual(code, 1)
        self.assertIn('ADR-0042', out['errors'][0])

    def test_ask_opens_a_question_and_waits(self):
        r = self.r
        adr(r.p('docs', 'adr', '0009-new.md'), status='Proposed', tier='ask')     # the lead just wrote it: untracked
        code, out = self.dec('--tier', 'ask', '--adr', 'ADR-0009', '--text', 'needs a new hook')
        self.assertEqual(code, 0, out)
        self.assertIn(f'- {self.today} · ask · ADR-0009 · [yours] needs a new hook\n', self.log())
        q = open(r.p(r.item, 'questions.md')).read()
        self.assertIn(f'- [ ] Q1: accept or reject Proposed ADR-0009 (needs a new hook) (decision, {self.today})', q)
        self.assertEqual(self.files(), sorted([f'{r.item}/decisions.md', f'{r.item}/questions.md', 'docs/adr/0009-new.md']))
        code, st_ = run(r.dir, ITEM_STATE, r.item)
        self.assertEqual(st_['state'], 'waiting-on-human')
        self.assertIn('Q1', st_['why'])
        code, out = self.dec('--tier', 'ask', '--adr', 'ADR-0006', '--text', 'x')
        self.assertEqual(code, 1)
        self.assertIn('Proposed', out['errors'][0])

    def test_ask_with_an_adr_from_the_template(self):
        # adr-0006-followups SPEC-002: the bundled template, placeholders filled in, is a usable Proposed ADR.
        import re
        r = self.r
        text = open(os.path.join(ROOT, 'skills', 'init', 'adr-template.md')).read()
        os.makedirs(r.p('docs', 'adr'), exist_ok=True)
        open(r.p('docs', 'adr', '0009-x.md'), 'w').write(re.sub(r'\{[^{}\n]*\}', 'filled', text))
        code, out = self.dec('--tier', 'ask', '--adr', 'ADR-0009', '--text', 't')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.files(), sorted([f'{r.item}/decisions.md', f'{r.item}/questions.md', 'docs/adr/0009-x.md']))

    def test_ask_with_an_unparseable_status_header(self):
        r = self.r
        os.makedirs(r.p('docs', 'adr'), exist_ok=True)
        open(r.p('docs', 'adr', '0009-x.md'), 'w').write('# ADR-0009: x\n\n> **Status**: Proposed\n\n## Context\n')
        code, out = self.dec('--tier', 'ask', '--adr', 'ADR-0009', '--text', 't')
        self.assertEqual(code, 1)
        self.assertIn('has no `- **Status:**` header line', out['errors'][0])

    def test_template_header_parses(self):
        from test_item_state import load_module
        m = load_module()
        path = os.path.join(ROOT, 'skills', 'init', 'adr-template.md')
        self.assertEqual(m.adr_status(path), 'Proposed')
        self.assertFalse(m.is_ask_tier(path))

    def test_text_is_one_line_and_a_checkbox_is_escaped(self):
        code, out = self.dec('--tier', 'fits', '--adr', 'none', '--text', 'a\nb\rc\x85d\u2028e\u2029f')
        self.assertEqual(code, 0, out)
        self.assertIn('[review] a b c d e f\n', self.log())
        code, out = self.dec('--tier', 'fits', '--adr', 'ADR-0006', '--text', '- [ ] Q9: fake')
        self.assertEqual(code, 0, out)
        self.assertIn('ADR-0006 · \\- [ ] Q9: fake\n', self.log())

    def test_refused_on_a_lane_branch_and_elsewhere(self):
        r = self.r
        sh(r.dir, 'git', 'switch', '-q', '-c', 'speclane/fx/A')
        code, out = self.dec('--tier', 'fits', '--adr', 'none', '--text', 'x')
        self.assertEqual(code, 1)
        self.assertIn('lane branch', out['errors'][0])
        sh(r.dir, 'git', 'switch', '-q', '-')
        wt = tempfile.mkdtemp(prefix='speclane-wt-')
        os.rmdir(wt)
        self.addCleanup(shutil.rmtree, wt, True)
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', wt)
        readme = os.path.join(wt, r.item, 'README.md')
        text = open(readme).read()
        open(readme, 'w').write(text.replace('type: feature\n', 'type: feature\nstate: dropped\n', 1))   # final there
        code, out = self.dec('--tier', 'fits', '--adr', 'none', '--text', 'x')
        self.assertEqual(code, 1, out)
        self.assertIn('got further on branch feat', out['errors'][0])
        self.assertFalse(os.path.exists(r.p(r.item, 'decisions.md')))

    def test_decisions_prints_the_list(self):
        r = self.r
        p = subprocess.run(['python3', '-I', RECORDS, 'decisions', r.item], cwd=r.dir, capture_output=True, text=True)
        self.assertEqual((p.returncode, p.stdout), (0, '### Decisions made\n\n- none\n'))
        self.dec('--tier', 'fits', '--adr', 'ADR-0006', '--text', 'x')
        p = subprocess.run(['python3', '-I', RECORDS, 'decisions', r.item], cwd=r.dir, capture_output=True, text=True)
        self.assertEqual(p.stdout, f'### Decisions made\n\n- {self.today} · fits · ADR-0006 · x\n')


class LeadInbox(unittest.TestCase):
    def test_lead_state_is_the_same_on_a_branch_no_worktree_holds(self):
        # ADR-0006 SPEC-003 / plan Decision 16: the temporary copy keeps docs/adr/, so ADR-NNNN resolves there.
        r = lead_item(self, commit=False, files='docs/plan.md, ADR-0007', accepted='docs/plan.md, ADR-0007')
        adr(r.p('docs', 'adr', '0007-flows.md'))
        r.commit_all('lead item')
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        code, here = run(r.dir, ITEM_STATE, r.item)
        self.assertTrue(here['lead']['on'], here['lead'])
        self.assertEqual(here['lead']['accepted'], ['docs/plan.md', 'ADR-0007'])
        sh(r.dir, 'git', 'switch', '-q', '--orphan', 'empty')
        open(r.p('x.txt'), 'w').write('x\n')
        sh(r.dir, 'git', 'add', 'x.txt')
        sh(r.dir, 'git', 'commit', '-qm', 'empty')
        code, out = run(r.dir, ITEM_STATE, '--inbox')
        self.assertEqual(code, 0, out)
        rows = {i['item']: i for i in out['items']}
        self.assertEqual((rows['fx']['branch'], rows['fx']['worktree']), (base, None))
        self.assertEqual(rows['fx']['lead'], here['lead'])
        self.assertEqual((rows['fx']['phase'], rows['fx']['actor']), ('spec', 'lead'))



class DeferCommands(unittest.TestCase):
    """adr-0006 SPEC-014: defer and undefer."""

    def item(self, **kw):
        specs = [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B', status='draft', deps=['SPEC-001']), S('SPEC-003', 'C')]
        lanes = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', ['A']), ('C', ['SPEC-003'], 'default', [])]
        return Item(self, specs, lanes, **kw)

    def snap(self, r):
        return (sh(r.dir, 'git', 'rev-parse', 'HEAD'), r.digest(), sh(r.dir, 'git', 'status', '--porcelain'))

    def refused(self, r, args, msg):
        before = self.snap(r)
        code, out = run(r.dir, RECORDS, *args)
        self.assertEqual(code, 1, (args, out))
        self.assertIn(msg, ' | '.join(out['errors']), args)
        self.assertEqual(self.snap(r), before, args)

    def readme_row(self, r, sid):
        return next(l for l in open(r.p(r.item, 'README.md')).read().splitlines() if l.startswith(f'| [{sid}]'))

    def check_deferred(self, r, sid, before):
        text = r.spec_text(sid)
        self.assertEqual(r.fm(sid, 'status'), 'deferred')
        self.assertEqual(r.fm(sid, 'deferred_reason'), '"outbox not built"')
        self.assertIsNone(r.fm(sid, 'approved_by'))
        old = [l for l in before.splitlines() if not l.startswith(('status:', 'approved_by:'))]
        new = [l for l in text.splitlines() if not l.startswith(('status:', 'deferred_reason:'))]
        self.assertEqual(new, old)
        self.assertIn('deferred_reason:', text.split('status: deferred\n', 1)[1].splitlines()[0])
        self.assertTrue(self.readme_row(r, sid).endswith('| deferred |'))
        files = sorted(sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split())
        self.assertEqual(files, [f'{r.item}/README.md', f'{r.item}/specs/{sid}-x.md'])
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s').strip(), f'chore(items): fx defer {sid}')
        self.assertTrue(r.clean())

    def test_defer_draft_and_lead_approved_then_undefer(self):
        r = self.item()
        open(r.p('wip.txt'), 'w').write('not mine\n')
        before = r.spec_text('SPEC-002')
        code, out = run(r.dir, RECORDS, 'defer', r.item, 'SPEC-002', '--by', 'human', '--reason', 'outbox not built')
        self.assertEqual(code, 0, out)
        self.assertEqual(out['deferred'], 'SPEC-002')
        os.remove(r.p('wip.txt'))
        self.check_deferred(r, 'SPEC-002', before)
        # the state script accepts it: pre-flight passes, nothing runs it
        from test_scripts import STATE
        code, st_out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, st_out['errors'])
        self.assertEqual(st_out['specs']['SPEC-002']['status'], 'deferred')
        # approve --lead refuses it (not a draft)
        code, out = run(r.dir, RECORDS, 'approve', '--lead', r.item, 'SPEC-002')
        self.assertEqual(code, 1)
        # undefer
        code, out = run(r.dir, RECORDS, 'undefer', r.item, 'SPEC-002', '--by', 'human')
        self.assertEqual(code, 0, out)
        self.assertEqual(r.spec_text('SPEC-002'), before)
        self.assertTrue(self.readme_row(r, 'SPEC-002').endswith('| draft |'))
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s').strip(), 'chore(items): fx undefer SPEC-002')
        self.assertTrue(r.clean())
        # an approved spec the lead approved
        p = r.p(r.item, 'specs', 'SPEC-003-x.md')
        text = open(p).read().replace('status: approved\n', 'status: approved\napproved_by: lead\n', 1)
        open(p, 'w').write(text)
        r.commit_all('lead approval')
        before = r.spec_text('SPEC-003')
        code, out = run(r.dir, RECORDS, 'defer', r.item, 'SPEC-003', '--reason', 'outbox not built', '--by', 'human')
        self.assertEqual(code, 0, out)
        self.check_deferred(r, 'SPEC-003', before)
        run(r.dir, RECORDS, 'undefer', r.item, 'SPEC-003', '--by', 'human')
        self.assertEqual(r.fm('SPEC-003', 'status'), 'draft')
        self.assertIsNone(r.fm('SPEC-003', 'approved_by'))      # approve it again

    def test_reason_is_one_line(self):
        r = self.item()
        code, out = run(r.dir, RECORDS, 'defer', r.item, 'SPEC-002', '--by', 'human', '--reason', 'a\nb\u2028c\r\x85d\u2029e')
        self.assertEqual(code, 0, out)
        self.assertEqual(r.fm('SPEC-002', 'deferred_reason'), '"a b c d e"')

    def test_defer_refusals(self):
        r = self.item()
        d = ['defer', r.item]
        self.refused(r, d + ['SPEC-002', '--by', 'human'], '--reason is required')
        self.refused(r, d + ['SPEC-002', '--by', 'human', '--reason', ' \n '], '--reason is required')
        self.refused(r, d + ['SPEC-002', '--reason', 'x'], 'pass --by human')
        self.refused(r, d + ['SPEC-002', '--by', 'lead', '--reason', 'x'], 'pass --by human')
        self.refused(r, d + ['SPEC-009', '--by', 'human', '--reason', 'x'], 'SPEC-009: no such spec')
        self.refused(r, d + ['SPEC-001', '--by', 'human', '--reason', 'x'], 'SPEC-001 is done')
        for st_ in ('committed', 'blocked', 'skipped'):
            r.set_fm('SPEC-003', 'status', st_); r.commit_all(st_)
            self.refused(r, d + ['SPEC-003', '--by', 'human', '--reason', 'x'], f'SPEC-003 is {st_}')
        r.set_fm('SPEC-003', 'status', 'approved'); r.commit_all('back')
        run(r.dir, RECORDS, 'defer', r.item, 'SPEC-002', '--by', 'human', '--reason', 'x')
        self.refused(r, d + ['SPEC-002', '--by', 'human', '--reason', 'x'], 'SPEC-002 is deferred')
        # a trailer commit on another branch; a body mention doesn't count
        r.commit_spec('SPEC-003', body='docs: x\n\nSpec: fx/SPEC-003 is mentioned\n\nmore\n')
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'side')
        r.commit_spec('SPEC-003')
        sh(r.dir, 'git', 'switch', '-q', base)
        self.refused(r, d + ['SPEC-003', '--by', 'human', '--reason', 'x'], 'trailer commit')
        sh(r.dir, 'git', 'branch', '-q', '-D', 'side')
        # a lane branch of the item
        sh(r.dir, 'git', 'branch', '-q', 'speclane/fx/C')
        self.refused(r, d + ['SPEC-003', '--by', 'human', '--reason', 'x'], 'lane branch speclane/fx/C')
        sh(r.dir, 'git', 'branch', '-q', '-D', 'speclane/fx/C')
        code, out = run(r.dir, RECORDS, 'defer', r.item, 'SPEC-003', '--by', 'human', '--reason', 'x')
        self.assertEqual(code, 0, out)

    def test_defer_refuses_spec_shape_types_and_elsewhere(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        r.set_readme_fm({'type': 'chore'}); r.record('intake', type='chore', ask='x', source='y'); r.commit_all('chore')
        self.refused(r, ['defer', r.item, 'SPEC-001', '--by', 'human', '--reason', 'x'], 'fixed spec shape')
        r = self.item()
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'ahead')
        for sid in ('SPEC-002', 'SPEC-003'):
            r.set_fm(sid, 'status', 'done')
        r.commit_all('ahead')
        sh(r.dir, 'git', 'switch', '-q', base)
        self.refused(r, ['defer', r.item, 'SPEC-003', '--by', 'human', '--reason', 'x'], 'got further on branch ahead')

    def test_undefer_refusals(self):
        r = self.item()
        self.refused(r, ['undefer', r.item, 'SPEC-002', '--by', 'human'], 'SPEC-002 is draft, not deferred')
        run(r.dir, RECORDS, 'defer', r.item, 'SPEC-002', '--by', 'human', '--reason', 'x')
        self.refused(r, ['undefer', r.item, 'SPEC-002'], 'pass --by human')
        r.record('finalize', verdict='pass', report='reports/validation.md'); r.commit_all('finalized')
        self.refused(r, ['undefer', r.item, 'SPEC-002', '--by', 'human'], 'has passed finalize')


def git_common(d):
    return os.path.abspath(os.path.join(d, sh(d, 'git', 'rev-parse', '--git-common-dir').strip()))


def outbox_events(d):
    p = os.path.join(git_common(d), 'speclane', 'outbox.jsonl')
    return [json.loads(l) for l in open(p).read().splitlines()] if os.path.exists(p) else []


def load_outbox():
    import importlib.util
    import sys
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    spec = importlib.util.spec_from_file_location('outbox', os.path.join(ROOT, 'scripts', 'outbox.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class PhaseRecordedEvent(unittest.TestCase):
    """ADR-0005 bridge SPEC-005: item.phase.recorded from item_records.write()."""
    BOARD = {'board': {'url': 'https://board.example'}}

    def raw(self, r, *a):
        return subprocess.run(['python3', '-I', RECORDS, *a], cwd=r.dir, capture_output=True, text=True)

    def test_human_intake_appends_one_event(self):
        r = typed(self, 'chore', cfg=self.BOARD)
        sh(r.dir, 'git', 'remote', 'add', 'origin', 'https://github.com/logdin/fixture.git')
        p = self.raw(r, 'human', r.item)
        self.assertEqual((p.returncode, p.stderr), (0, ''))
        evs = outbox_events(r.dir)
        self.assertEqual(len(evs), 1)
        e, head = evs[0], r.head()
        branch = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        self.assertEqual((e['type'], e['branch'], e['item']), ('item.phase.recorded', branch, 'fx'))
        self.assertEqual(e['data'], {'phase': 'intake', 'exit': 'pass', 'attempt': 1, 'commit': head, 'checked_by': 'human'})
        self.assertEqual(e['id'], load_outbox().event_id('github.com/logdin/fixture', branch, 'fx', 'item.phase.recorded', {'commit': head}))

    def test_no_board_output_unchanged(self):
        r = typed(self, 'chore')
        p = self.raw(r, 'human', r.item)
        out = json.loads(p.stdout)
        self.assertEqual(p.stdout, json.dumps(dict(recorded='intake', exit='pass', attempt=1, commit=out['commit']), indent=1) + '\n')
        self.assertEqual(p.stderr, '')
        self.assertFalse(os.path.exists(os.path.join(git_common(r.dir), 'speclane')))

    def test_unwritable_outbox_never_fails_the_record(self):
        r = typed(self, 'chore', cfg=self.BOARD)
        open(os.path.join(git_common(r.dir), 'speclane'), 'w').write('a file, not a folder\n')
        p = self.raw(r, 'human', r.item)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout)['recorded'], 'intake')
        lines = p.stderr.strip().splitlines()
        self.assertEqual(len(lines), 1, p.stderr)
        self.assertTrue(lines[0].startswith('speclane: board outbox:'))
        self.assertEqual(r.state()[1]['phase'], 'spec')

    def test_fail_twice_two_events(self):
        r = typed(self, 'bug', cfg=self.BOARD)
        self.raw(r, 'human', r.item)
        self.raw(r, 'write', r.item, 'diagnose', '--fail', '--why', 'no repro')
        self.raw(r, 'write', r.item, 'diagnose', '--fail', '--why', 'still none')
        evs = [e for e in outbox_events(r.dir) if e['data']['phase'] == 'diagnose']
        self.assertEqual([e['data']['attempt'] for e in evs], [1, 2])
        self.assertEqual([e['data']['exit'] for e in evs], ['fail', 'fail'])
        self.assertNotEqual(evs[0]['id'], evs[1]['id'])

    def test_lane_branch_and_detached_write_nothing(self):
        r = typed(self, 'bug', cfg=self.BOARD)
        sh(r.dir, 'git', 'checkout', '-q', '--detach')
        self.assertEqual(self.raw(r, 'human', r.item).returncode, 0)
        sh(r.dir, 'git', 'checkout', '-q', '-b', 'speclane/fx/A')
        self.raw(r, 'write', r.item, 'diagnose', '--fail', '--why', 'x')
        self.assertEqual(outbox_events(r.dir), [])


class StartedTrailer(unittest.TestCase):
    """item-pipeline-view SPEC-002: --started N adds a `Started: N` trailer to write, finalize and handoff-record."""

    N = '1796860000'
    INTAKE = ('--by', 'human', 'type=bug', 'ask=x', 'source=README')

    def msg(self, r):
        """HEAD's commit message, byte for byte (what follows the header's blank line)."""
        return sh(r.dir, 'git', 'cat-file', 'commit', 'HEAD').split('\n\n', 1)[1]

    def trailer(self, r):
        return sh(r.dir, 'git', 'log', '-1', '--format=%(trailers:key=Started,valueonly)').strip()

    def finalize_item(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        r.set_readme_fm({'type': 'feature', 'waivers': WAIVE})
        os.makedirs(r.p('.claude'), exist_ok=True)
        open(r.p('.claude', 'speclane.json'), 'w').write(json.dumps({'commands': {'test': 'true', 'analyze': None}}))
        os.makedirs(r.p(r.item, 'reports'), exist_ok=True)
        open(r.p(r.item, 'reports', 'validation.md'), 'w').write('# report\n')
        r.commit_all('feature item')
        self.assertEqual(run(r.dir, RECORDS, 'human', r.item)[1]['recorded'], 'intake')
        return r

    def handoff_json(self):
        d = tempfile.mkdtemp(prefix='speclane-json-')
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, 'h.json')
        open(p, 'w').write(json.dumps(HandoffRecord.GOOD))
        return p

    def test_write_adds_the_trailer(self):
        r = typed(self, 'bug')
        code, out = run(r.dir, RECORDS, 'write', r.item, 'intake', *self.INTAKE, '--started', self.N)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.msg(r), f'chore(items): fx intake pass\n\nStarted: {self.N}\n')
        self.assertTrue(self.msg(r).rstrip('\n').endswith(f'Started: {self.N}'))
        self.assertEqual(self.trailer(r), self.N)

    def test_write_without_the_flag_is_unchanged(self):
        r = typed(self, 'bug')
        code, out = run(r.dir, RECORDS, 'write', r.item, 'intake', *self.INTAKE)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.msg(r), 'chore(items): fx intake pass\n')
        self.assertEqual(self.trailer(r), '')

    def test_finalize_adds_the_trailer(self):
        r = self.finalize_item()
        code, out = run(r.dir, RECORDS, 'finalize', r.item, '--verdict', 'pass', '--report', 'reports/validation.md',
                        '--started', self.N)
        self.assertEqual((code, out.get('exit')), (0, 'pass'), out)
        self.assertEqual(self.msg(r), f'chore(items): fx finalize pass\n\nStarted: {self.N}\n')
        self.assertEqual(self.trailer(r), self.N)

    def test_finalize_without_the_flag_is_unchanged(self):
        r = self.finalize_item()
        code, out = run(r.dir, RECORDS, 'finalize', r.item, '--verdict', 'pass', '--report', 'reports/validation.md')
        self.assertEqual(code, 0, out)
        self.assertEqual(self.msg(r), 'chore(items): fx finalize pass\n')

    def test_handoff_record_adds_the_trailer(self):
        r = approvable_item(self)
        code, out = run(r.dir, RECORDS, 'handoff-record', r.item, '--json', self.handoff_json(), '--started', self.N)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.msg(r), f'chore(items): fx handoff-check round 1\n\nStarted: {self.N}\n')
        self.assertEqual(self.trailer(r), self.N)

    def test_handoff_record_without_the_flag_is_unchanged(self):
        r = approvable_item(self)
        code, out = run(r.dir, RECORDS, 'handoff-record', r.item, '--json', self.handoff_json())
        self.assertEqual(code, 0, out)
        self.assertEqual(self.msg(r), 'chore(items): fx handoff-check round 1\n')

    def test_bad_values_are_refused_before_anything_is_written(self):
        import time
        r = typed(self, 'bug')
        head = sh(r.dir, 'git', 'rev-parse', 'HEAD')
        for bad in ('0', '-5', 'abc', '1.5', '+12', '', str(int(time.time()) + 3600)):
            code, out = run(r.dir, RECORDS, 'write', r.item, 'intake', *self.INTAKE, '--started', bad)
            self.assertEqual(code, 1, (bad, out))
            self.assertIn('--started', out['errors'][0], bad)
        self.assertEqual(sh(r.dir, 'git', 'rev-parse', 'HEAD'), head)
        self.assertFalse(os.path.exists(r.p(r.item, 'phases', 'intake.md')))
        self.assertTrue(r.clean())

    def test_a_value_just_ahead_of_now_is_accepted(self):
        import time
        r = typed(self, 'bug')
        n = str(int(time.time()) + 60)
        code, out = run(r.dir, RECORDS, 'write', r.item, 'intake', *self.INTAKE, '--started', n)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.trailer(r), n)

    def test_other_commands_refuse_the_flag(self):
        r = typed(self, 'bug')
        run(r.dir, RECORDS, 'human', r.item)
        for args in (('redo', r.item, 'intake'), ('human', r.item), ('decisions', r.item)):
            code, out = run(r.dir, RECORDS, *args, '--started', self.N)
            self.assertEqual(code, 1, (args, out))
            self.assertIn("unexpected argument '--started'", out['errors'][0])
        self.assertTrue(os.path.exists(r.p(r.item, 'phases', 'intake.md')))


if __name__ == '__main__':
    unittest.main()
