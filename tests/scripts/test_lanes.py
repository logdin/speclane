"""Scratch-repo tests for the execute skill's lane helper (the `<<'LANEEOF'` heredoc, §9).

The helper is extracted from skills/execute/SKILL.md by its own delimiter, so the tests run exactly what the skill runs.
Run: python3 -m unittest discover -s tests/scripts -p test_lanes.py   (or tests/run.sh)
"""
import importlib.util
import json
import os
import re
import shutil
import tempfile
import unittest

from test_scripts import ROOT, Repo, S, heredocs, sh

(LANE,) = heredocs('execute', 'LANEEOF')
TWO = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', [])]


def two(tc, cfg=None):
    return Repo(tc, [S('SPEC-001', 'A', files=['src/a.txt', 'shared/x.txt']), S('SPEC-002', 'B', files=['./src/b.txt'])], TWO, cfg=cfg)


def lane(r, *a):
    return r.run(LANE, r.item, *a)


def wt_commit(path, rel, content, sid=None, slug='fx'):
    full = os.path.join(path, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    open(full, 'w').write(content)
    sh(path, 'git', 'add', '--', rel)
    sh(path, 'git', 'commit', '-qm', f'feat: {rel}\n\nwork\n\n' + (f'Spec: {slug}/{sid}\n' if sid else ''))
    return sh(path, 'git', 'rev-parse', 'HEAD').strip()


def merge_head(r):
    return sh(r.dir, 'git', 'rev-parse', '-q', '--verify', 'MERGE_HEAD', check=False).strip()


class Create(unittest.TestCase):
    def test_create_then_reuse_and_exclude_once(self):
        r = two(self)
        code, out = lane(r, 'create', 'A')
        self.assertEqual(code, 0, out)
        self.assertEqual((out['reused'], out['merged'], out['branch']), (False, False, 'speclane/fx/A'))
        self.assertTrue(out['path'].endswith(os.path.join('.speclane', 'worktrees', 'fx', 'A')))
        self.assertTrue(os.path.isdir(out['path']))
        self.assertEqual(out['base'], r.head())
        self.assertEqual(out['target'], sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip())
        code, again = lane(r, 'create', 'A')
        self.assertEqual((code, again['reused'], again['path']), (0, True, out['path']))
        exclude = open(r.p('.git', 'info', 'exclude')).read()
        self.assertEqual(exclude.splitlines().count('/.speclane/worktrees/'), 1)
        self.assertEqual(sh(r.dir, 'git', 'status', '--porcelain'), '')

    def test_worktree_dir_from_config(self):
        r = two(self, cfg={'worktreeDir': 'wt'})
        _, out = lane(r, 'create', 'B')
        self.assertEqual(os.path.realpath(out['path']), os.path.realpath(r.p('wt', 'fx', 'B')))
        self.assertIn('/wt/', open(r.p('.git', 'info', 'exclude')).read().splitlines())

    def test_setup_runs_once_and_reruns_without_marker(self):
        tmp = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, tmp, True)
        count = os.path.join(tmp, 'count')
        r = two(self, cfg={'commands': {'setup': {'run': f'pwd >> "{count}"', 'when': 'always'}}})
        _, out = lane(r, 'create', 'A')
        self.assertEqual((out['setup']['ran'], out['setup']['ok']), (True, True))
        self.assertEqual(os.path.realpath(open(count).read().strip()), os.path.realpath(out['path']), 'setup runs in the worktree')
        _, out = lane(r, 'create', 'A')
        self.assertEqual(out['setup']['ran'], False)
        # setup killed before its marker was written: the next create runs it again
        gd = sh(out['path'], 'git', 'rev-parse', '--absolute-git-dir').strip()
        os.remove(os.path.join(gd, 'speclane-setup-done'))
        _, out = lane(r, 'create', 'A')
        self.assertEqual(out['setup']['ran'], True)
        self.assertEqual(len(open(count).read().splitlines()), 2)

    def test_failed_setup_is_not_ok_and_writes_no_marker(self):
        r = two(self, cfg={'commands': {'setup': 'echo broken; exit 3'}})
        code, out = lane(r, 'create', 'A')
        self.assertEqual((code, out['ok'], out['setup']['ok']), (1, False, False))
        self.assertIn('broken', out['setup']['tail'])
        code, out = lane(r, 'create', 'A')
        self.assertEqual((code, out['setup']['ran']), (1, True))

    def test_already_merged_branch_creates_nothing(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        wt_commit(out['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        self.assertEqual(lane(r, 'merge', 'A')[1]['result'], 'ff')
        sh(r.dir, 'git', 'worktree', 'remove', out['path'])          # branch kept, worktree gone
        code, out = lane(r, 'create', 'A')
        self.assertEqual((code, out['merged']), (0, True))
        self.assertFalse(os.path.exists(out['path']))
        self.assertEqual(len(sh(r.dir, 'git', 'worktree', 'list').splitlines()), 1)

    def test_refuses_from_a_lane_branch(self):
        r = two(self)
        sh(r.dir, 'git', 'checkout', '-qb', 'speclane/fx/Z')
        code, out = lane(r, 'create', 'A')
        self.assertEqual(code, 1)
        self.assertIn('not a lane worktree', out['error'])


class Merge(unittest.TestCase):
    def test_fast_forward(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        tip = wt_commit(out['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        code, m = lane(r, 'merge', 'A')
        self.assertEqual((code, m['result'], m['head']), (0, 'ff', tip))
        self.assertEqual(r.head(), tip)

    def test_real_merge_has_no_spec_trailer(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        wt_commit(out['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        r.commit_spec('SPEC-002', path='src/b.txt')
        code, m = lane(r, 'merge', 'A')
        self.assertEqual((code, m['result']), (0, 'merge'))
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s'), 'speclane: merge lane A of fx\n')
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%(trailers:key=Spec,valueonly)').strip(), '')
        self.assertEqual(len(sh(r.dir, 'git', 'log', '-1', '--format=%P').split()), 2)

    def test_conflict_is_aborted(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        wt_commit(out['path'], 'src/a.txt', 'lane\n', 'SPEC-001')
        r.commit_spec('SPEC-002', path='src/a.txt', content='main\n')
        h = r.head()
        code, m = lane(r, 'merge', 'A')
        self.assertEqual((code, m['result']), (1, 'conflict'))
        self.assertIn('src/a.txt', m['paths'])
        self.assertEqual(merge_head(r), '')
        self.assertEqual(r.head(), h)
        self.assertEqual(sh(r.dir, 'git', 'status', '--porcelain'), '')

    def test_dirty_overlap_attempts_no_merge(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        wt_commit(out['path'], 'src/a.txt', 'lane\n', 'SPEC-001')
        os.makedirs(r.p('src'), exist_ok=True)
        open(r.p('src/a.txt'), 'w').write('uncommitted\n')
        h = r.head()
        code, m = lane(r, 'merge', 'A')
        self.assertEqual((code, m['result'], m['paths']), (1, 'dirty-overlap', ['src/a.txt']))
        self.assertEqual((r.head(), merge_head(r)), (h, ''))
        self.assertFalse(os.path.exists(r.p('.git', 'ORIG_HEAD')), 'no merge was attempted')
        self.assertEqual(open(r.p('src/a.txt')).read(), 'uncommitted\n')

    def test_wrong_branch(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        wt_commit(out['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        sh(r.dir, 'git', 'checkout', '-qb', 'other')
        h = r.head()
        code, m = lane(r, 'merge', 'A')
        self.assertEqual((code, m['result']), (1, 'wrong-branch'))
        self.assertEqual(r.head(), h)


class RemoveAndPrune(unittest.TestCase):
    def test_remove_refuses_unmerged_then_force_clears(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        sha = wt_commit(out['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        r.set_fm('SPEC-001', 'commits', f'[{sha[:12]}]')
        code, rm = lane(r, 'remove', 'A')
        self.assertEqual((code, rm['removed']), (1, False))
        self.assertTrue(os.path.isdir(out['path']))
        self.assertEqual(sh(r.dir, 'git', 'rev-parse', 'speclane/fx/A').strip(), sha)
        code, rm = lane(r, 'remove', 'A', '--force')
        self.assertEqual((code, rm['removed'], rm['cleared']), (0, True, ['SPEC-001']))
        self.assertFalse(os.path.exists(out['path']))
        self.assertEqual(sh(r.dir, 'git', 'branch', '--list', 'speclane/*'), '')

    def test_remove_merged_lane_needs_no_force(self):
        r = two(self)
        _, out = lane(r, 'create', 'A')
        wt_commit(out['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        lane(r, 'merge', 'A')
        code, rm = lane(r, 'remove', 'A')
        self.assertEqual((code, rm['removed'], rm['cleared']), (0, True, []))

    def test_prune_and_status(self):
        r = two(self)
        _, a = lane(r, 'create', 'A')
        lane(r, 'create', 'B')
        wt_commit(a['path'], 'src/a.txt', 'a\n', 'SPEC-001')
        _, st = lane(r, 'status')
        self.assertEqual([(l['lane'], l['exists'], l['merged'], l['ahead']) for l in st['lanes']], [('A', True, False, 1), ('B', True, False, 0)])
        code, pr = lane(r, 'prune')
        self.assertEqual((code, pr['removed']), (1, ['B']))
        self.assertEqual([x['lane'] for x in pr['refused']], ['A'])
        code, pr = lane(r, 'prune', '--force')
        self.assertEqual((code, pr['removed']), (0, ['A']))
        self.assertEqual(lane(r, 'status')[1]['lanes'], [])


class Baseline(unittest.TestCase):
    def test_compare_attributes_changes_to_lanes(self):
        r = two(self)
        os.makedirs(r.p('src'), exist_ok=True)
        open(r.p('notes.txt'), 'w').write('already dirty\n')   # dirty before the baseline, unchanged after
        code, b = lane(r, 'baseline')
        self.assertEqual((code, b['entries']), (0, ['notes.txt']))
        open(r.p('src/b.txt'), 'w').write('b\n')                # listed as ./src/b.txt in lane B's spec
        open(r.p('elsewhere.txt'), 'w').write('x\n')
        open(r.p(r.item, 'README.md'), 'a').write('\nedited\n')
        r.set_fm('SPEC-001', 'status', 'committed')
        code, c = lane(r, 'compare')
        self.assertEqual(code, 0)
        self.assertEqual(c['changed'], [{'path': 'elsewhere.txt', 'lane': None}, {'path': 'src/b.txt', 'lane': 'B'}])

    def test_compare_sees_a_changed_dirty_file(self):
        r = two(self)
        os.makedirs(r.p('src'), exist_ok=True)
        open(r.p('src/a.txt'), 'w').write('one\n')
        lane(r, 'baseline')
        self.assertEqual(lane(r, 'compare')[1]['changed'], [])
        open(r.p('src/a.txt'), 'w').write('two\n')
        self.assertEqual(lane(r, 'compare')[1]['changed'], [{'path': 'src/a.txt', 'lane': 'A'}])

    def test_compare_without_baseline(self):
        r = two(self)
        code, c = lane(r, 'compare')
        self.assertEqual(code, 1)
        self.assertIn('baseline', c['error'])


class Placement(unittest.TestCase):
    def test_state_script_is_still_the_first_pyeof_heredoc(self):
        spec = importlib.util.spec_from_file_location('item_state', os.path.join(ROOT, 'scripts', 'item_state.py'))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertTrue(mod.state_script().startswith('import json, os, re, subprocess, sys'))
        md = open(os.path.join(ROOT, 'skills', 'execute', 'SKILL.md')).read()
        self.assertGreater(md.index("<<'LANEEOF'"), md.rindex("<<'PYEOF'"), 'the helper comes after the four PYEOF heredocs')
        self.assertEqual(len(heredocs('execute')), 4)
        self.assertTrue(re.match(r'import json, os, re, shutil, subprocess, sys', LANE))


if __name__ == '__main__':
    unittest.main()
