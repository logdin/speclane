"""Scratch-repo tests for item_state.timeline() and `item_state.py <item> --timeline` (plan Decision 2).

Commits carry fixed author times (GIT_AUTHOR_DATE), so every phase end is checked to the second.
Run: python3 tests/run_scripts.py   (or tests/run.sh)
"""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run by path, not only via discover
from test_scripts import ROOT, S, sh
from test_item_state import ITEM_STATE, Item

sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import item_state as st  # noqa: E402

B = 1_800_000_000
ONE = [('A', ['SPEC-001'], 'default', [])]
TWO = [('A', ['SPEC-001', 'SPEC-002'], 'default', [])]


class TL(Item):
    """An Item whose history is written by the test: nothing committed until commit_at()."""

    def __init__(self, tc, specs, lanes, cfg=None, plan_at=None, drafts_at=B, fm=None):
        super().__init__(tc, specs, lanes, cfg=cfg)
        sh(self.dir, 'git', 'update-ref', '-d', 'HEAD')          # unborn again; the files stay on disk
        sh(self.dir, 'git', 'rm', '-rq', '--cached', '.')
        if fm:
            self.set_readme_fm(fm)
        if plan_at is not None:
            os.makedirs(self.p('.claude', 'work', 'plans'), exist_ok=True)
            open(self.p('.claude', 'work', 'plans', f'{self.slug}.md'), 'w').write('# plan\n')
            self.commit_at(plan_at, 'docs: plan', '.claude/work/plans')
        self.drafts = self.commit_at(drafts_at, f'chore(items): {self.slug} init (drafts)')

    def commit_at(self, t, msg, *paths, started=None, spec=None):
        env = dict(os.environ, GIT_CONFIG_NOSYSTEM='1', GIT_AUTHOR_DATE=f'@{t} +0000', GIT_COMMITTER_DATE=f'@{t} +0000')
        trailers = [f'Spec: {self.slug}/{spec}'] if spec else []
        trailers += [f'Started: {started}'] if started is not None else []
        msg = msg + ('\n\n' + '\n'.join(trailers) if trailers else '')
        run = lambda *a: subprocess.run(['git', '-c', 'gc.auto=0', *a], cwd=self.dir, env=env, check=True,
                                        capture_output=True, text=True)
        run('add', '-A', '--', *(paths or ['.']))
        run('commit', '-q', '--allow-empty', '-m', msg)
        return sh(self.dir, 'git', 'rev-parse', '--short', 'HEAD').strip()

    def code_at(self, t, sid, started=None):
        os.makedirs(self.p('out'), exist_ok=True)
        open(self.p('out', f'{sid}.txt'), 'a').write(sid + '\n')
        return self.commit_at(t, f'feat: {sid}', 'out', spec=sid, started=started)

    def status_at(self, t, status, *sids, msg=None, started=None):
        for sid in sids:
            self.set_fm(sid, 'status', status)
        return self.commit_at(t, msg or f'chore(specs): {self.slug} status', self.item, started=started)

    def row(self):
        return st.reconcile(self.dir, self.p(self.item), st.load_config(self.dir))

    def timeline(self, ref='HEAD', now=None, row=None):
        return st.timeline(self.dir, ref, self.item, row or self.row(), now)


def by_phase(tl):
    return {p['phase']: p for p in tl['phases']}


class PhaseEnds(unittest.TestCase):
    def test_legacy_item_end_to_end(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'])], TWO,
               plan_at=B, drafts_at=B + 600)
        appr = r.status_at(B + 1200, 'approved', 'SPEC-001', 'SPEC-002', msg='chore(items): fx approve')
        r.code_at(B + 1800, 'SPEC-001')
        r.code_at(B + 2400, 'SPEC-002')
        done = r.status_at(B + 3000, 'done', 'SPEC-001', 'SPEC-002')
        os.makedirs(r.p(r.item, 'reports'), exist_ok=True)
        open(r.p(r.item, 'reports', 'validation-2026-12-09.md'), 'w').write('ok\n')
        val = r.commit_at(B + 3600, 'docs: validation report')
        row = r.row()
        self.assertEqual(row['state'], 'done')
        tl = r.timeline(row=row)
        self.assertEqual([p['phase'] for p in tl['phases']], ['plan', 'spec', 'approve', 'execute', 'finalize'])
        self.assertTrue(all(p['state'] == 'done' for p in tl['phases']), tl)
        ph = by_phase(tl)
        self.assertEqual([ph[k]['end'] for k in ('spec', 'approve', 'execute', 'finalize')], [B + 600, B + 1200, B + 3000, B + 3600])
        self.assertEqual([ph[k]['commit'] for k in ('spec', 'approve', 'execute', 'finalize')], [r.drafts, appr, done, val])
        self.assertEqual(ph['plan']['start'], B)
        for a, b in zip(tl['phases'], tl['phases'][1:]):
            self.assertEqual(b['start'], a['end'], b['phase'])
        self.assertNotIn('total', tl)                       # now is None
        self.assertIsNone(tl['now'])
        # No Started: trailers anywhere: agent phases have no split, human phases are all wait.
        self.assertEqual((ph['execute']['agent'], ph['execute']['wait'], ph['execute']['runs']), (None, None, 0))
        self.assertEqual((ph['approve']['agent'], ph['approve']['wait']), (0, 1200 - 600))

    def test_record_phase_end_and_redo(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, fm={'type': 'chore'})
        r.record('intake', type='chore', ask='x', source='chat')
        rec = r.commit_at(B + 300, 'chore(items): fx intake')
        ph = by_phase(r.timeline())
        self.assertEqual((ph['intake']['state'], ph['intake']['end'], ph['intake']['commit']), ('done', B + 300, rec))
        self.assertEqual(ph['spec']['start'], B + 300)
        os.remove(r.p(r.item, 'phases', 'intake.md'))        # /speclane:next fx --redo intake
        r.commit_at(B + 900, 'chore(items): fx redo intake')
        ph = by_phase(r.timeline())
        # A redone record phase is pending again, with no times, even when now is given.
        self.assertEqual((ph['intake']['state'], ph['intake']['start'], ph['intake']['end']), ('pending', None, None))
        ph = by_phase(r.timeline(now=B + 1000))
        self.assertEqual((ph['intake']['state'], ph['intake']['end'], ph['intake']['duration']), ('pending', None, None))
        self.assertTrue(all(ph[k]['state'] == 'pending' and ph[k]['end'] is None for k in ('spec', 'approve', 'execute')))


class ApproveCap(unittest.TestCase):
    def build(self, started):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=B)
        r.set_fm('SPEC-001', 'status', 'approved')        # approved by hand, not committed
        code = r.code_at(B + 1800, 'SPEC-001')
        book = r.status_at(B + 2400, 'committed', 'SPEC-001', started=started)
        return r, code, book

    def test_approvals_in_the_bookkeeping_commit_end_at_started(self):
        r, _, book = self.build(started=B + 1200)
        ph = by_phase(r.timeline(now=B + 2500))
        self.assertEqual((ph['approve']['end'], ph['approve']['commit'], ph['approve']['estimate']), (B + 1200, book, False))
        self.assertEqual(ph['execute']['start'], B + 1200)
        self.assertEqual(ph['execute']['state'], 'current')
        self.assertEqual(ph['execute']['runs'], 1)

    def test_no_started_ends_at_the_first_spec_commit_as_an_estimate(self):
        r, code, _ = self.build(started=None)
        ph = by_phase(r.timeline())
        self.assertEqual((ph['approve']['end'], ph['approve']['commit'], ph['approve']['estimate']), (B + 1800, code, True))
        self.assertEqual(ph['execute']['start'], B + 1800)


class Runs(unittest.TestCase):
    def test_agent_phase_runs_and_wait_split(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft', rounds=2)], ONE, drafts_at=B - 600)
        r.status_at(B, 'approved', 'SPEC-001', msg='chore(items): fx approve')
        r.code_at(B + 1000, 'SPEC-001')
        r.status_at(B + 1200, 'committed', 'SPEC-001', started=B + 600)          # run 1: 600 s
        r.status_at(B + 3600, 'done', 'SPEC-001', started=B + 2700)              # run 2: 900 s
        tl = r.timeline(now=B + 4000)
        ph = by_phase(tl)
        ex = ph['execute']
        self.assertEqual((ex['state'], ex['start'], ex['end'], ex['duration']), ('done', B, B + 3600, 3600))
        self.assertEqual((ex['agent'], ex['wait'], ex['runs']), (1500, 2100, 2))
        self.assertEqual(ex['execute'], {'lanes': {'A': {'done': 1, 'total': 1}}, 'specs': {'done': 1, 'total': 1},
                                         'converge_rounds_min': 2})
        ap = ph['approve']                                                        # a human phase: all of it is you
        self.assertEqual((ap['actor'], ap['agent'], ap['wait'], ap['duration']), ('human', 0, 600, 600))
        self.assertEqual(ph['finalize']['state'], 'current')
        self.assertEqual((ph['finalize']['end'], ph['finalize']['estimate']), (B + 4000, True))
        self.assertEqual(tl['total']['duration'], 600 + 3600 + 400)
        self.assertEqual(tl['total']['agent'], 1500)

    def test_lead_phase_splits_like_an_agent_phase(self):
        r = TL(self, [], ONE, fm={'type': 'feature'}, drafts_at=B)
        for i, (ph, keys) in enumerate((('intake', dict(type='feature', ask='x', source='chat')),
                                        ('decide', dict(files='docs/plan.md')), ('review', dict(report='r.md')))):
            r.record(ph, **keys)
            r.commit_at(B + 100 * (i + 1), f'chore(items): fx {ph}')
        r.write_spec(S('SPEC-001', 'A', status='draft'))
        r.commit_at(B + 1300, 'chore(items): fx drafts', started=B + 1000)         # handoff-record --started
        row = r.row()
        self.assertEqual(row['phase'], 'approve')
        row['lead'] = dict(row['lead'], on=True)                                   # lead mode on (ADR-0006)
        ph = by_phase(r.timeline(row=row))
        self.assertEqual((ph['spec']['actor'], ph['spec']['state']), ('lead', 'done'))
        self.assertEqual((ph['spec']['duration'], ph['spec']['agent'], ph['spec']['wait'], ph['spec']['runs']), (1000, 300, 700, 1))
        self.assertEqual(ph['review']['actor'], 'agent')                           # not human: never replaced
        self.assertEqual((ph['approve']['actor'], ph['approve']['state']), ('lead', 'current'))
        self.assertEqual(ph['intake']['actor'], 'human')
        self.assertEqual((ph['intake']['agent'], ph['intake']['wait']), (0, ph['intake']['duration']))


class States(unittest.TestCase):
    def test_current_and_pending(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=B)
        ph = by_phase(r.timeline(now=B + 500))
        self.assertEqual((ph['approve']['state'], ph['approve']['start'], ph['approve']['end'], ph['approve']['estimate']),
                         ('current', B, B + 500, True))
        ph = by_phase(r.timeline(now=None))
        self.assertEqual((ph['approve']['end'], ph['approve']['duration']), (None, None))
        for k in ('execute', 'finalize'):
            self.assertEqual((ph[k]['state'], ph[k]['start'], ph[k]['end'], ph[k]['duration']), ('pending', None, None, None))

    def test_waived(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, fm={'type': 'chore', 'waivers': {'intake': 'ticket says it all'}})
        ph = by_phase(r.timeline(now=B + 60))
        self.assertEqual((ph['intake']['state'], ph['intake']['start'], ph['intake']['end'], ph['intake']['duration']),
                         ('waived', None, None, None))
        self.assertEqual((ph['spec']['state'], ph['spec']['start'], ph['spec']['end']), ('done', B, B))
        self.assertEqual(ph['approve']['state'], 'current')

    def test_dropped(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, fm={'type': 'chore', 'state': 'dropped', 'dropped_reason': 'dup'})
        r.record('intake', type='chore', ask='x', source='chat')
        r.commit_at(B + 60, 'chore(items): fx intake')
        tl = r.timeline(now=B + 120)
        self.assertEqual([(p['phase'], p['state']) for p in tl['phases']],
                         [('intake', 'done'), ('spec', 'done'), ('approve', 'dropped'), ('execute', 'dropped')])
        self.assertEqual(by_phase(tl)['approve']['end'], None)

    def test_end_before_start_is_clamped(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=B + 600)
        r.status_at(B + 100, 'approved', 'SPEC-001', msg='chore(items): fx approve')    # author time before the drafts
        ap = by_phase(r.timeline())['approve']
        self.assertEqual((ap['start'], ap['end'], ap['duration'], ap['estimate']), (B + 600, B + 600, 0, True))


class Errors(unittest.TestCase):
    def test_unknown_ref_is_an_error_not_an_exception(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE)
        tl = r.timeline(ref='refs/heads/no-such-branch')
        self.assertEqual(list(tl), ['error'])
        self.assertTrue(tl['error'])

    def cli(self, r, *args):
        out, cwd = io.StringIO(), os.getcwd()
        os.chdir(r.dir)
        try:
            with contextlib.redirect_stdout(out):
                code = st.main(list(args))
        finally:
            os.chdir(cwd)
        return code, json.loads(out.getvalue())

    def test_broken_history_through_the_cli_changes_nothing_else(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE)
        plain_code, plain = self.cli(r, r.item)
        real = st._tl_git
        st._tl_git = lambda *a: (_ for _ in ()).throw(st.Error('git log failed (exit 128)'))
        try:
            code, out = self.cli(r, r.item, '--timeline')
        finally:
            st._tl_git = real
        self.assertEqual(code, plain_code)
        self.assertEqual(out.pop('timeline'), {'error': 'git log failed (exit 128)'})
        self.assertEqual(out, plain)


class NoCostWithoutTheFlag(unittest.TestCase):
    def test_timeline_only_with_the_flag(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE)
        code, out = r.state()
        self.assertEqual(code, 0, out)
        self.assertNotIn('timeline', out)
        for arg in ('--all', '--inbox'):
            code, out = r.state(arg)
            self.assertEqual(code, 0, out)
            self.assertTrue(out['items'])
            self.assertTrue(all('timeline' not in i for i in out['items']), arg)
        res = subprocess.run(['python3', '-I', ITEM_STATE, r.item, '--timeline'], cwd=r.dir, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        tl = json.loads(res.stdout)['timeline']
        self.assertEqual([p['phase'] for p in tl['phases']], ['spec', 'approve', 'execute', 'finalize'])
        self.assertIn('total', tl)
        self.assertIsInstance(tl['now'], int)

    def test_rounds_in_specs(self):
        r = TL(self, [S('SPEC-001', 'A', status='approved', rounds=3)], ONE)
        self.assertEqual(r.state()[1]['specs']['SPEC-001']['rounds'], 3)


if __name__ == '__main__':
    unittest.main()
