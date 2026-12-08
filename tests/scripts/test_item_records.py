"""Scratch-repo tests for scripts/item_records.py and item_state.py --inbox (plan phase 3a).

Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from test_scripts import ROOT, S, sh
from test_item_state import DIAG, ONE, Item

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


if __name__ == '__main__':
    unittest.main()
