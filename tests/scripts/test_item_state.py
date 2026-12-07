"""Scratch-repo tests for scripts/item_state.py (work-item flows, plan phase 2).

Unlike the prototype, these run the real state script from skills/execute/SKILL.md, so spec
statuses come from `Spec:` trailers. Fixtures reuse test_scripts.Repo.
Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import json
import os
import shutil
import subprocess
import unittest

from test_scripts import ROOT, Repo, S, sh

ITEM_STATE = os.path.join(ROOT, 'scripts', 'item_state.py')


def fm_block(d):
    lines = ['---']
    for k, v in d.items():
        if isinstance(v, dict):
            lines.append(f'{k}:')
            lines += [f'  {sk}: "{sv}"' for sk, sv in v.items()]
        else:
            lines.append(f'{k}: {v}')
    return '\n'.join(lines + ['---', ''])


class Item(Repo):
    def set_readme_fm(self, d):
        p = self.p(self.item, 'README.md')
        body = open(p).read()
        open(p, 'w').write(fm_block(d) + body)

    def record(self, phase, exit_='pass', attempt=1, **keys):
        os.makedirs(self.p(self.item, 'phases'), exist_ok=True)
        d = dict(phase=phase, exit=exit_, at='abc1234', checked_by='test', attempt=attempt, **keys)
        open(self.p(self.item, 'phases', f'{phase}.md'), 'w').write(fm_block(d))

    def no_specs(self):
        shutil.rmtree(self.p(self.item, 'specs'))

    def state(self, arg=None):
        r = subprocess.run(['python3', '-I', ITEM_STATE, arg or self.item], cwd=self.dir, capture_output=True, text=True)
        try:
            return r.returncode, json.loads(r.stdout)
        except ValueError:
            raise AssertionError(f'non-JSON output (exit {r.returncode}): {r.stdout}\n{r.stderr}')

    def clean(self):
        return sh(self.dir, 'git', 'status', '--porcelain') == ''


ONE = [('A', ['SPEC-001'], 'default', [])]
TWO = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'sonnet', ['A'])]
DIAG = dict(observed='7', expected='3', root_cause='utc', confidence='confirmed', test_plan='t')


class Legacy(unittest.TestCase):
    def test_v5_item_reconciles_from_trailers_and_writes_nothing(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'A', status='approved', deps=['SPEC-001'])],
                 [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        r.commit_spec('SPEC-002')            # trailer commit: the state script reads SPEC-002 as committed
        before = r.digest()
        code, out = r.state()
        self.assertEqual(code, 0, out)
        self.assertEqual((out['type'], out['phase'], out['state']), ('legacy', 'execute', 'active'))
        self.assertEqual(out['specs']['SPEC-002']['status'], 'committed')
        self.assertEqual(r.digest(), before)
        self.assertTrue(r.clean())

    def test_v5_item_done_waits_for_finalize_then_done(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        self.assertEqual(r.state()[1]['phase'], 'finalize')
        r.record('finalize', verdict='pass', report='reports/validation.md')
        self.assertEqual(r.state()[1]['state'], 'done')

    def test_spec_phase_from_init_waits_on_you(self):
        r = Item(self, [], [])               # an item folder with no specs yet: specs come from /speclane:init
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('spec', 'waiting-on-human'))
        self.assertIn('/speclane:init fx', out['why'])

    def test_draft_spec_waits_for_approval(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'))
        self.assertIn('SPEC-001', out['why'])


class Typed(unittest.TestCase):
    def test_chore_before_specs(self):
        r = Item(self, [], [])
        r.no_specs()
        r.set_readme_fm({'type': 'chore'})
        self.assertEqual(r.state()[1]['phase'], 'intake')          # nothing confirmed yet
        r.record('intake', type='chore', ask='bump eslint')
        code, out = r.state()
        self.assertEqual(code, 0, out)
        self.assertEqual((out['phase'], out['state'], out['run']), ('spec', 'active', 'until-waiting'))

    def test_bug_needs_two_specs(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        r.set_readme_fm({'type': 'bug'})
        r.record('intake', type='bug', ask='x')
        r.record('diagnose', **DIAG)
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('spec', 'active'))
        self.assertIn('need 2 spec', out['why'])

    def test_bug_to_done_with_config_waivers(self):
        cfg = {'flows': {'bug': {'waive': {'deploy': 'library', 'verify-deployed': 'library'}}}}
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B', status='done', deps=['SPEC-001'])], TWO, cfg=cfg)
        r.set_readme_fm({'type': 'bug'})
        r.record('intake', type='bug', ask='x')
        r.record('diagnose', **DIAG)
        self.assertEqual(r.state()[1]['phase'], 'finalize')
        r.record('finalize', verdict='pass', report='r.md')
        code, out = r.state()
        self.assertEqual(out['state'], 'done')
        self.assertEqual(set(out['waived']), {'deploy', 'verify-deployed'})

    def test_recorded_phase_retry_then_blocked(self):
        r = Item(self, [], [])
        r.no_specs()
        r.set_readme_fm({'type': 'bug'})
        r.record('intake', type='bug', ask='x')
        r.record('diagnose', exit_='fail', attempt=1, why='missing keys')
        self.assertEqual(r.state()[1]['state'], 'active')
        r.record('diagnose', exit_='fail', attempt=2, why='missing keys')
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('diagnose', 'blocked'))

    def test_blocked_spec_blocks_the_item(self):
        r = Item(self, [S('SPEC-001', 'A', status='blocked', reason='"converge failed 3 rounds"')], ONE)
        r.set_readme_fm({'type': 'chore'})
        r.record('intake', type='chore', ask='x')
        code, out = r.state()
        self.assertEqual(out['state'], 'blocked')
        self.assertIn('converge failed 3 rounds', out['why'])

    def test_untestable_and_open_question_wait_on_you(self):
        r = Item(self, [S('SPEC-001', 'A', status='committed', converge='"untestable (1/3)"')], ONE)
        r.commit_spec('SPEC-001')
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('execute', 'waiting-on-human'))
        self.assertIn('untestable', out['why'])
        open(r.p(r.item, 'questions.md'), 'w').write('- [ ] Q1: which time zone?\n')
        self.assertIn('Q1', r.state()[1]['why'])

    def test_item_waiver_and_dropped(self):
        r = Item(self, [], [])
        r.no_specs()
        r.set_readme_fm({'type': 'bug', 'waivers': {'diagnose': 'repro is in the issue'}})
        r.record('intake', type='bug', ask='x')
        self.assertEqual(r.state()[1]['phase'], 'spec')
        r2 = Item(self, [], [])
        r2.no_specs()
        r2.set_readme_fm({'type': 'chore', 'state': 'dropped', 'dropped_reason': 'dup of #7'})
        self.assertEqual(r2.state()[1]['state'], 'dropped')


class Errors(unittest.TestCase):
    def test_waiver_without_reason_or_for_a_missing_phase(self):
        r = Item(self, [], [], cfg={'flows': {'chore': {'waive': {'diagnose': 'n/a'}}}})
        code, out = r.state()
        self.assertEqual(code, 1)
        self.assertIn('not a phase of the chore flow', out['errors'][0])
        r2 = Item(self, [], [], cfg={'flows': {'bug': {'waive': {'deploy': ' '}}}})
        self.assertIn('needs a reason', r2.state()[1]['errors'][0])

    def test_unknown_setting_and_unknown_type(self):
        r = Item(self, [], [], cfg={'flows': {'chore': {'approve': {'actor': 'auto'}}}})
        self.assertIn('unknown setting', r.state()[1]['errors'][0])
        r2 = Item(self, [], [])
        r2.set_readme_fm({'type': 'epic'})
        code, out = r2.state()
        self.assertEqual(code, 1)
        self.assertIn("unknown type 'epic'", out['errors'][0])

    def test_preflight_error_is_reported_not_raised(self):
        r = Item(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001', 'SPEC-009'], 'default', [])])
        code, out = r.state()
        self.assertEqual((code, out['state']), (0, 'error'))
        self.assertTrue(out['errors'])

    def test_all_lists_every_item_and_survives_a_bad_one(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        os.makedirs(r.p(r.work_dir, 'items', 'zz-bad'))
        open(r.p(r.work_dir, 'items', 'zz-bad', 'README.md'), 'w').write(fm_block({'type': 'nope'}))
        code, out = r.state('--all')
        self.assertEqual(code, 0)
        by = {i['item']: i for i in out['items']}
        self.assertEqual(by['fx']['phase'], 'finalize')
        self.assertEqual(by['zz-bad']['state'], 'error')


if __name__ == '__main__':
    unittest.main()
