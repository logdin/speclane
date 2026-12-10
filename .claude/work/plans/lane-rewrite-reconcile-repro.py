"""Regression tests: rewritten spec SHAs, and a main-tree commit during a wave (bug item lane-rewrite-reconcile).

Both run the scripts embedded in skills/execute/SKILL.md (the state script and the §9 lane helper).
Run: python3 -m unittest discover -s tests/scripts -p test_lane_rewrites.py   (or tests/run.sh)
"""
import json
import os
import unittest

from test_scripts import STATE, Repo, S, heredocs, on_lane_branch, sh

(LANE,) = heredocs('execute', 'LANEEOF')
AB = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', [])]
PAR = {'maxParallelLanes': 2}


def branch(r):
    return sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()


def rev(r, ref):
    return sh(r.dir, 'git', 'rev-parse', ref).strip()


def record_done(r, *shas):
    r.set_fm('SPEC-001', 'status', 'done'); r.set_fm('SPEC-001', 'commits', f'[{", ".join(shas)}]'); r.set_fm('SPEC-001', 'converge', 'pass')
    r.commit_all('chore(specs): fx status')


def main_moves_on(r):
    r.commit_spec('SPEC-001', path='notes.txt', content='main\n', trailer=False, body='chore: main moves on')


def rebase_lane(r, lane='A'):
    base = branch(r)
    sh(r.dir, 'git', 'rebase', '-q', base, f'speclane/{r.slug}/{lane}')
    sh(r.dir, 'git', 'checkout', '-q', base)
    return rev(r, f'speclane/{r.slug}/{lane}')


def on_lane(r, fn):
    """Run fn() with speclane/fx/A checked out in the main tree; return the lane tip."""
    base = branch(r)
    sh(r.dir, 'git', 'checkout', '-q', 'speclane/fx/A')
    fn()
    tip = rev(r, 'HEAD')
    sh(r.dir, 'git', 'checkout', '-q', base)
    return tip


def ab(tc):
    return Repo(tc, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], AB, cfg=PAR)


class RewrittenShas(unittest.TestCase):
    def reconcile(self, r):
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(code, 0, out['errors'])
        return out

    def test_rebased_lane_keeps_done_spec_done(self):
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old); main_moves_on(r)
        new = rebase_lane(r)
        self.assertNotEqual(old, new, 'the rebase rewrote the sha')
        out = self.reconcile(r)
        self.assertNotIn('SPEC-001', out.get('unreachable', {}))
        self.assertEqual(out['rewritten'], {'SPEC-001': {old: new}})
        self.assertEqual((r.fm('SPEC-001', 'status'), r.fm('SPEC-001', 'commits')), ('done', f'[{new}]'))
        self.assertIn(f'SPEC-001: recorded commit {old[:7]} rewritten as {new[:7]} (patch-id), done kept', out['changes'])

    def test_reworded_commit_matches_by_patch_id(self):
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old)
        new = on_lane(r, lambda: sh(r.dir, 'git', 'commit', '-q', '--amend', '-m', 'feat: reworded\n\nwork\n\nSpec: fx/SPEC-001\n'))
        out = self.reconcile(r)
        self.assertEqual(out['rewritten'], {'SPEC-001': {old: new}})
        self.assertIn(f'SPEC-001: recorded commit {old[:7]} rewritten as {new[:7]} (patch-id), done kept', out['changes'])
        self.assertEqual(r.fm('SPEC-001', 'status'), 'done')

    def test_changed_patch_matches_by_subject(self):
        # a conflict resolved inside the commit during the rebase: the patch changes, the message doesn't
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old)
        def amend():
            open(r.p('out', 'SPEC-001.txt'), 'a').write('resolved\n')
            sh(r.dir, 'git', 'commit', '-q', '-a', '--amend', '--no-edit')
        new = on_lane(r, amend)
        out = self.reconcile(r)
        self.assertEqual(out['rewritten'], {'SPEC-001': {old: new}})
        self.assertIn(f'SPEC-001: recorded commit {old[:7]} rewritten as {new[:7]} (subject), done kept', out['changes'])
        self.assertEqual((r.fm('SPEC-001', 'status'), r.fm('SPEC-001', 'commits')), ('done', f'[{new}]'))

    def test_rebased_item_branch_keeps_done_spec_done(self):
        # the usual case: you rebase the item branch itself onto a newer main
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        item_branch = branch(r)
        sh(r.dir, 'git', 'branch', 'upstream')
        old = r.commit_spec('SPEC-001'); record_done(r, old)
        sh(r.dir, 'git', 'checkout', '-q', 'upstream'); main_moves_on(r); sh(r.dir, 'git', 'checkout', '-q', item_branch)
        sh(r.dir, 'git', 'rebase', '-q', 'upstream')
        new = sh(r.dir, 'git', 'log', '-1', '--format=%H', '--grep=^Spec: fx/SPEC-001$').strip()
        self.assertNotEqual(old, new)
        out = self.reconcile(r)
        self.assertEqual((r.fm('SPEC-001', 'status'), r.fm('SPEC-001', 'commits')), ('done', f'[{new}]'))
        self.assertEqual(out['rewritten'], {'SPEC-001': {old: new}})

    def test_rewritten_copy_recorded_earlier_still_matches(self):
        # a backup branch kept the old sha reachable for one run, so both shas were recorded; then the backup goes
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old); main_moves_on(r)
        sh(r.dir, 'git', 'branch', 'backup', 'speclane/fx/A')
        new = rebase_lane(r)
        self.reconcile(r)
        self.assertEqual(r.fm('SPEC-001', 'commits'), f'[{old}, {new}]')
        r.commit_all('chore(specs): fx status')
        sh(r.dir, 'git', 'branch', '-D', 'backup')
        self.reconcile(r)
        self.assertEqual((r.fm('SPEC-001', 'status'), r.fm('SPEC-001', 'commits')), ('done', f'[{new}]'))

    def test_several_commits_with_one_subject_pair_one_to_one(self):
        r = ab(self)
        base = branch(r)
        sh(r.dir, 'git', 'checkout', '-q', '-b', 'speclane/fx/A')
        a = r.commit_spec('SPEC-001'); b = r.commit_spec('SPEC-001', content='round 1\n')   # same subject `feat: SPEC-001`
        sh(r.dir, 'git', 'checkout', '-q', base)
        record_done(r, a, b); main_moves_on(r)
        rebase_lane(r)
        a2, b2 = sh(r.dir, 'git', 'rev-list', '--reverse', f'{base}..speclane/fx/A').split()
        out = self.reconcile(r)
        self.assertEqual(out['rewritten'], {'SPEC-001': {a: a2, b: b2}})
        self.assertEqual((r.fm('SPEC-001', 'status'), r.fm('SPEC-001', 'commits')), ('done', f'[{a2}, {b2}]'))

    # ---- controls: today's move back to approved stays where there is no match
    def test_unmatched_trailer_commit_goes_back_to_approved(self):
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old)
        def replace():
            sh(r.dir, 'git', 'reset', '-q', '--hard', 'HEAD~1')
            r.commit_spec('SPEC-001', path='other.txt', body='feat: something else\n\nSpec: fx/SPEC-001\n')
        on_lane(r, replace)
        out = self.reconcile(r)
        self.assertEqual(out['unreachable'], {'SPEC-001': [old]})
        self.assertNotIn('rewritten', out)
        self.assertEqual(r.fm('SPEC-001', 'status'), 'approved')

    def test_deleted_branch_goes_back_to_approved(self):
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old)
        sh(r.dir, 'git', 'branch', '-D', 'speclane/fx/A')
        out = self.reconcile(r)
        self.assertEqual(out['unreachable'], {'SPEC-001': [old]})
        self.assertEqual(r.fm('SPEC-001', 'status'), 'approved')

    def test_pruned_old_object_goes_back_to_approved(self):
        r = ab(self)
        old = on_lane_branch(r, 'A', 'SPEC-001'); record_done(r, old); main_moves_on(r)
        rebase_lane(r)
        sh(r.dir, 'git', 'reflog', 'expire', '--expire=now', '--all')
        sh(r.dir, 'git', 'gc', '-q', '--prune=now')
        out = self.reconcile(r)
        self.assertEqual(out['unreachable'], {'SPEC-001': [old]})
        self.assertEqual(r.fm('SPEC-001', 'status'), 'approved')


# ======================================================================= main-tree commits during a wave
def lane(r, *a):
    return r.run(LANE, r.item, *a)


def wt_commit(path, rel, content, sid):
    full = os.path.join(path, rel)
    os.makedirs(os.path.dirname(full), exist_ok=True)
    open(full, 'w').write(content)
    sh(path, 'git', 'add', '--', rel)
    sh(path, 'git', 'commit', '-qm', f'feat: {rel}\n\nwork\n\nSpec: fx/{sid}\n')


def main_commit(r, rel, content='edited on main\n', msg='fix: main edit'):
    return r.commit_spec('SPEC-001', path=rel, content=content, trailer=False, body=msg)


class MainMovesDuringWave(unittest.TestCase):
    def wave(self, work=False):
        r = Repo(self, [S('SPEC-001', 'A', files=['src/a.txt']), S('SPEC-002', 'B', files=['src/b.txt'])], AB, cfg=PAR)
        code, b = lane(r, 'baseline'); self.assertEqual(code, 0, b)
        for l, sid in (('A', 'SPEC-001'), ('B', 'SPEC-002')):
            code, c = lane(r, 'create', l); self.assertEqual(code, 0, c)
            if work: wt_commit(c['path'], f'src/{l.lower()}.txt', f'{l}\n', sid)
        return r

    def test_compare_reports_a_main_commit_to_a_lane_path(self):
        r = self.wave()
        sha = main_commit(r, 'src/a.txt')
        code, c = lane(r, 'compare', 'A,B')
        self.assertEqual(code, 0, c)
        self.assertEqual(c['moved'], [{'commit': sha, 'path': 'src/a.txt', 'lane': 'A'}])
        self.assertIn('src/a.txt', c['message'])
        self.assertIn('lane A', c['message'])

    def test_compare_sees_a_change_made_by_a_merge_on_main(self):
        r = self.wave()
        here = branch(r)
        sh(r.dir, 'git', 'checkout', '-q', '-b', 'side')
        main_commit(r, 'src/b.txt')
        sh(r.dir, 'git', 'checkout', '-q', here)
        sh(r.dir, 'git', 'merge', '-q', '--no-ff', '-m', 'merge side', 'side')
        code, c = lane(r, 'compare', 'A,B')
        self.assertEqual(code, 0, c)
        self.assertIn('src/b.txt', {m['path'] for m in c.get('moved', [])})
        self.assertEqual({m['lane'] for m in c['moved']}, {'B'})

    def test_compare_sees_a_rewound_branch(self):
        r = Repo(self, [S('SPEC-001', 'A', files=['src/a.txt']), S('SPEC-002', 'B', files=['src/b.txt'])], AB, cfg=PAR)
        main_commit(r, 'src/a.txt', msg='feat: before the wave')
        lane(r, 'baseline'); lane(r, 'create', 'A'); lane(r, 'create', 'B')
        sh(r.dir, 'git', 'reset', '-q', '--hard', 'HEAD~1')
        code, c = lane(r, 'compare', 'A,B')
        self.assertEqual(code, 0, c)
        self.assertEqual(c['moved'], [{'commit': None, 'path': 'src/a.txt', 'lane': 'A'}])
        self.assertIn('rewound', c['message'])

    def test_merge_refuses_after_a_main_commit_to_the_lane_path(self):
        r = self.wave(work=True)
        main_commit(r, 'src/b.txt')
        before = r.head()
        code, m = lane(r, 'merge', 'B')
        self.assertEqual((code, m['result'], m['paths']), (1, 'main-moved', ['src/b.txt']))
        self.assertIn('lane B', m['error'])
        self.assertEqual(r.head(), before, 'nothing merged')

    def test_merge_sees_a_commit_that_lands_between_two_merges(self):
        r = self.wave(work=True)
        self.assertEqual(lane(r, 'merge', 'A')[1]['result'], 'ff')
        main_commit(r, 'src/b.txt')
        code, m = lane(r, 'merge', 'B')
        self.assertEqual((code, m['result']), (1, 'main-moved'))

    # ---- controls
    def test_the_waves_own_merges_are_not_outside_commits(self):
        r = self.wave(work=True)
        self.assertEqual(lane(r, 'merge', 'A')[1]['result'], 'ff')
        code, m = lane(r, 'merge', 'B')
        self.assertEqual((code, m['result']), (0, 'merge'), m)

    def test_main_commit_outside_lane_paths_does_not_stop_the_wave(self):
        r = self.wave()
        main_commit(r, 'docs/other.md')
        code, c = lane(r, 'compare', 'A,B')
        self.assertEqual(code, 0, c)
        self.assertEqual(c.get('moved', []), [])

    def test_compare_checks_only_the_lanes_it_is_given(self):
        r = self.wave()
        main_commit(r, 'src/b.txt')
        code, c = lane(r, 'compare', 'A')
        self.assertEqual(code, 0, c)
        self.assertEqual(c.get('moved', []), [])

    def test_state_without_a_recorded_head_skips_the_check(self):
        r = self.wave(work=True)
        p = os.path.join(r.dir, '.git', 'speclane', 'fx.json')
        st = json.load(open(p)); st.pop('head', None); json.dump(st, open(p, 'w'))
        main_commit(r, 'src/a.txt')
        self.assertEqual(lane(r, 'compare', 'A,B')[1].get('moved', []), [])
        code, m = lane(r, 'merge', 'B')
        self.assertEqual(code, 0, m)


if __name__ == '__main__':
    unittest.main()
