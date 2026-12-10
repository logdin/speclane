"""Scratch-repo tests for scripts/item_state.py (work-item flows, plan phase 2).

Unlike the prototype, these run the real state script from skills/execute/SKILL.md, so spec
statuses come from `Spec:` trailers. Fixtures reuse test_scripts.Repo.
Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run by path, not only via discover
from test_scripts import ROOT, Repo, S, cached, defer, sh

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
        r.record('intake', type='chore', ask='bump eslint', source='chat')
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


class BoardAnswers(unittest.TestCase):
    # ADR-0006 SPEC-010: board-imported answers are reported so `--until finalize` stops on them.
    def test_board_answers(self):
        r = Item(self, [S('SPEC-001', 'A')], ONE)
        self.assertEqual(r.state()[1]['board_answers'], [])
        q = r.p(r.item, 'questions.md')
        open(q, 'w').write('- [x] Q1: Which zone? → utc\n'
                           '- [x] Q3: Which region? (spec, 2026-12-07) → us-west\n'
                           '  answered_by: oidc:x:sub · answered_at: 2026-12-07T21:04Z · source: board · https://b/t\n'
                           '- [X] Q4: Retry? → yes\n'
                           '  answered_by: me · source: board\n')
        self.assertEqual(r.state()[1]['board_answers'], ['Q3', 'Q4'])
        open(q, 'w').write('- [x] Q3: Which region? → us-west\n  answered_by: me · source: cli\n')
        self.assertEqual(r.state()[1]['board_answers'], [])
        open(q, 'w').write('- [ ] Q5: Which region?\n  answered_by: x · source: board\n'
                           '- [x] Q6: Plain → a\nsource: board\n')
        out = r.state()[1]
        self.assertEqual(out['board_answers'], [])
        self.assertIn('Q5', out['why'])


class BoardConfigAndOpenQuestions(unittest.TestCase):
    """ADR-0005 bridge SPEC-001: `board` passes through load_config; reconcile exposes open_questions."""

    def test_board_absent_is_none(self):
        r = Item(self, [S('SPEC-001', 'A')], ONE)
        self.assertIsNone(load_module().load_config(r.dir)['board'])

    def test_board_typo_never_breaks_the_inbox(self):
        r = Item(self, [S('SPEC-001', 'A')], ONE, cfg={'board': {'url': 'nonsense'}})
        m = load_module()
        self.assertEqual(m.load_config(r.dir)['board'], {'url': 'nonsense'})
        code, out = r.state('--inbox')
        self.assertEqual(code, 0, out)
        r2 = Item(self, [S('SPEC-001', 'A')], ONE, cfg={'board': 'x'})
        with self.assertRaises(m.Error) as e:
            m.load_config(r2.dir)
        self.assertTrue(str(e.exception).startswith('board:'), str(e.exception))
        code, out = r2.state()
        self.assertEqual(code, 1)

    def test_open_questions_with_text_phase_and_date(self):
        r = Item(self, [S('SPEC-001', 'A')], ONE)
        self.assertEqual(r.state()[1]['open_questions'], [])
        open(r.p(r.item, 'questions.md'), 'w').write(
            '- [ ] Q2: Which region? (spec, 2026-12-07)\n- [x] Q1: done → yes\n  - [ ] Q5: plain\n')
        out = r.state()[1]
        self.assertEqual(out['open_questions'], [
            {'id': 'Q2', 'text': 'Which region?', 'phase': 'spec', 'date': '2026-12-07'},
            {'id': 'Q5', 'text': 'plain', 'phase': None, 'date': None}])
        self.assertIn('answer Q2, Q5 in questions.md', out['why'])   # finish() still joins the ids

    def test_dropped_item_still_has_the_key(self):
        r = Item(self, [], [])
        r.no_specs()
        r.set_readme_fm({'type': 'chore', 'state': 'dropped', 'dropped_reason': 'dup'})
        open(r.p(r.item, 'questions.md'), 'w').write('- [ ] Q1: why?\n')
        self.assertEqual(r.state()[1]['open_questions'], [{'id': 'Q1', 'text': 'why?', 'phase': None, 'date': None}])

    def test_schema_board(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('check_examples', os.path.join(ROOT, 'tests', 'check_examples.py'))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.check({'board': {'url': 'https://b.example', 'redactAnswers': True}}, m.SCHEMA, '$', []), [])
        self.assertTrue(m.check({'board': {'redactAnswers': True}}, m.SCHEMA, '$', []))
        self.assertTrue(m.check({'board': {'url': 'https://b', 'token': 'x'}}, m.SCHEMA, '$', []))
        self.assertTrue(m.check({'board': 'x'}, m.SCHEMA, '$', []))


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



class ReviewFixes(unittest.TestCase):
    """Cases from the PR #4 review: blocked/skipped specs, legacy finalize, flows, waivers, shapes, robustness."""

    def test_blocked_or_skipped_spec_is_past_approve(self):
        r = Item(self, [S('SPEC-001', 'A', status='blocked', reason='"3 rounds"'), S('SPEC-002', 'B', status='skipped', deps=['SPEC-001'])], TWO)
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('execute', 'blocked'))

    def test_legacy_finalize_passes_on_todays_validation_report(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        os.makedirs(r.p(r.item, 'reports'))
        open(r.p(r.item, 'reports', 'validation-2026-12-01.md'), 'w').write('# Validation\n')
        self.assertEqual(r.state()[1]['state'], 'done')

    def test_feature_refactor_spike_flow_starts(self):
        for typ, after_intake, state in (('feature', 'decide', 'waiting-on-human'), ('refactor', 'decide', 'waiting-on-human'),
                                         ('spike', 'investigate', 'active')):
            r = Item(self, [], [])
            r.no_specs()
            r.set_readme_fm({'type': typ})
            r.record('intake', type=typ, ask='x', source='chat')
            out = r.state()[1]
            self.assertEqual((out['phase'], out['state']), (after_intake, state), typ)

    def test_records_hold_while_derived_phases_reopen(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B', status='draft', deps=['SPEC-001'])], TWO)
        r.set_readme_fm({'type': 'bug'})
        r.record('intake', type='bug', ask='x', source='chat')
        r.record('diagnose', **DIAG)
        r.record('finalize', verdict='pass', report='r.md')    # finalize passed earlier; a new draft spec reopens approve
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'))

    def test_bug_shape_needs_two_lanes_in_order(self):
        same_lane = [('A', ['SPEC-001', 'SPEC-002'], 'default', [])]
        r = Item(self, [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'])], same_lane)
        r.set_readme_fm({'type': 'bug'})
        r.record('intake', type='bug', ask='x', source='chat')
        r.record('diagnose', **DIAG)
        out = r.state()[1]
        self.assertEqual(out['phase'], 'spec')
        self.assertIn('test-first', out['why'])
        r2 = Item(self, [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'B', status='draft', deps=['SPEC-001'])], TWO)
        r2.set_readme_fm({'type': 'bug'})
        r2.record('intake', type='bug', ask='x', source='chat')
        r2.record('diagnose', **DIAG)
        self.assertEqual(r2.state()[1]['phase'], 'approve')

    def test_config_and_item_waivers_add_up_and_run_override(self):
        cfg = {'flows': {'bug': {'waive': {'deploy': 'library'}, 'run': 'until-waiting'}}}
        r = Item(self, [], [], cfg=cfg)
        r.no_specs()
        r.set_readme_fm({'type': 'bug', 'waivers': {'verify-deployed': 'library'}})
        out = r.state()[1]
        self.assertEqual(set(out['waived']), {'deploy', 'verify-deployed'})
        self.assertEqual(out['run'], 'until-waiting')

    def test_dirty_tree_passes_through(self):
        r = Item(self, [S('SPEC-001', 'A', status='approved')], ONE)
        os.makedirs(r.p('out'), exist_ok=True)
        open(r.p('out', 'SPEC-001.txt'), 'w').write('half-written\n')
        code, out = r.state()
        self.assertEqual(code, 0)
        self.assertEqual(out['phase'], 'execute')
        self.assertEqual(out['dirty'][0]['spec'], 'SPEC-001')

    def test_human_phase_never_blocks_on_attempts(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B', status='done', deps=['SPEC-001'])], TWO,
                 cfg={'flows': {'bug': {'waive': {'verify-deployed': 'n/a'}}}})
        r.set_readme_fm({'type': 'bug'})
        r.record('intake', type='bug', ask='x', source='chat')
        r.record('diagnose', **DIAG)
        r.record('finalize', verdict='pass', report='r.md')
        r.record('deploy', exit_='fail', attempt=3, why='no access')
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('deploy', 'waiting-on-human'))

    def test_parser_block_scalars_maps_quotes_bom(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('item_state', ITEM_STATE)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        self.assertEqual(m.parse_fm('---\nexit: pass\nroot_cause: |\n  attempt: 2\n  exit: fail\nwhy: ok\n---\n'),
                         {'exit': 'pass', 'root_cause': None, 'why': 'ok'})
        self.assertEqual(m.parse_fm('---\ntype: bug\nwaivers: {}\n---\n'), {'type': 'bug', 'waivers': {}})
        self.assertEqual(m.parse_fm('---\nwaivers:\n  "verify-deployed": "library"\n---\n'), {'waivers': {'verify-deployed': 'library'}})
        self.assertEqual(m.parse_fm('\ufeff---\ntype: chore\n---\n'), {'type': 'chore'})

    def test_malformed_config_is_an_error_not_a_crash(self):
        for cfg, msg in (({'flows': {'bug': None}}, 'must be an object'), ([], 'must be a JSON object'),
                         ({'flows': []}, 'must map type'), ({'flows': {'bug': {'waive': {'deploy': 5}}}}, 'needs a reason'),
                         ({'workDir': 5}, 'workDir')):
            r = Item(self, [], [], cfg=cfg)
            code, out = r.state()
            self.assertEqual(code, 1, cfg)
            self.assertIn(msg, out['errors'][0], cfg)


class LeadConfig(unittest.TestCase):
    """ADR-0006 SPEC-001: flows.<type>.lead, allowed only for types with `leadable` in flows.json."""

    def test_lead_loads_for_leadable_types(self):
        for cfg in ({'flows': {'feature': {'lead': True}}}, {'flows': {'refactor': {'lead': False}}}):
            r = Item(self, [], [], cfg=cfg)
            code, out = r.state()
            self.assertEqual(code, 0, (cfg, out))

    def test_lead_refused_without_leadable_or_not_boolean(self):
        r = Item(self, [], [], cfg={'flows': {'bug': {'lead': True}}})
        code, out = r.state()
        self.assertEqual(code, 1)
        self.assertEqual(out['errors'], ['flows.bug.lead: bug has no leadable phases (flows.json)'])
        r2 = Item(self, [], [], cfg={'flows': {'feature': {'lead': 'yes'}}})
        code, out = r2.state()
        self.assertEqual(code, 1)
        self.assertIn('must be true or false', out['errors'][0])

    def test_unknown_setting_names_lead(self):
        r = Item(self, [], [], cfg={'flows': {'feature': {'foo': 1}}})
        code, out = r.state()
        self.assertEqual(code, 1)
        self.assertIn('waive, run and lead', out['errors'][0])
        r2 = Item(self, [], [], cfg={'flows': {'feature': 5}})
        self.assertIn('waive, run and/or lead', r2.state()[1]['errors'][0])

    def test_schema_accepts_lead_only_where_leadable(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location('check_examples', os.path.join(ROOT, 'tests', 'check_examples.py'))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        for typ in ('feature', 'refactor'):
            self.assertEqual(m.check({'flows': {typ: {'lead': True}}}, m.SCHEMA, '$', []), [], typ)
        self.assertTrue(m.check({'flows': {'feature': {'lead': 'yes'}}}, m.SCHEMA, '$', []))
        self.assertTrue(m.check({'flows': {'bug': {'lead': True}}}, m.SCHEMA, '$', []))


def load_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location('item_state', ITEM_STATE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Entries(unittest.TestCase):
    """ADR-0006 SPEC-002: resolve_entries and is_ask_tier."""

    def setUp(self):
        import tempfile
        self.m = load_module()
        self.root = tempfile.mkdtemp(prefix='speclane-entries-')
        self.addCleanup(shutil.rmtree, self.root, True)
        self.item = os.path.join(self.root, 'items', 'fx')
        os.makedirs(os.path.join(self.item, 'docs', 'adr'))
        os.makedirs(os.path.join(self.root, 'docs', 'adr'))
        open(os.path.join(self.item, 'docs', 'a.md'), 'w').write('a\n')

    def touch(self, *a, text='x\n'):
        p = os.path.join(*a)
        open(p, 'w').write(text)
        return p

    def test_adr_prefers_the_item_then_the_repo(self):
        root_adr = self.touch(self.root, 'docs', 'adr', '0007-y.md')
        res, bad = self.m.resolve_entries(self.root, self.item, 'ADR-0007')
        self.assertEqual((res, bad), ([dict(entry='ADR-0007', path=root_adr)], []))
        item_adr = self.touch(self.item, 'docs', 'adr', '0007-x.md')
        res, bad = self.m.resolve_entries(self.root, self.item, 'ADR-0007')
        self.assertEqual([e['path'] for e in res], [item_adr])

    def test_paths_normalise_and_collapse(self):
        res, bad = self.m.resolve_entries(self.root, self.item, './docs/a.md, docs/a.md, docs//a.md')
        self.assertEqual(bad, [])
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]['path'], os.path.join(self.item, 'docs', 'a.md'))

    def test_unresolved_never_raises(self):
        self.touch(self.root, 'x.md')
        res, bad = self.m.resolve_entries(self.root, self.item, 'docs/missing.md, ADR-9999, ../../x.md, /etc/hosts, docs')
        self.assertEqual((res, bad), ([], ['docs/missing.md', 'ADR-9999', '../../x.md', '/etc/hosts', 'docs']))
        self.assertEqual(self.m.resolve_entries(self.root, self.item, None), ([], []))
        self.assertEqual(self.m.resolve_entries(self.root, '/nonexistent', 'ADR-0001, a.md')[0], [])

    def test_ask_tier_reads_the_header_only(self):
        ask = self.touch(self.root, 'ask.md', text='# ADR\n\n- **Status:** Proposed\n- **Tier:** ask\n\n## Context\n')
        below = self.touch(self.root, 'below.md', text='# ADR\n\n- **Status:** Proposed\n\n## Context\n\n- **Tier:** ask\n')
        self.assertTrue(self.m.is_ask_tier(ask))
        self.assertFalse(self.m.is_ask_tier(below))
        self.assertFalse(self.m.is_ask_tier(os.path.join(self.root, 'missing.md')))
        self.assertEqual(self.m.adr_status(ask), 'Proposed')


LEAD_CFG = {'flows': {'feature': {'lead': True}, 'refactor': {'lead': True}}}


def plan_text(rows, extra=''):
    lines = ['# Plan', '', '## Specification Breakdown', '', '| ID | Title | Priority | Depends On |', '|----|-------|----------|------------|']
    lines += [f'| {i} | {title} | P0 | — |' for i, title in rows]
    return '\n'.join(lines) + '\n\n### Scope and acceptance criteria\n\n' + extra + '\n## Risks\n'


def lead_item(tc, typ='feature', specs=(), lanes=(), cfg=LEAD_CFG, rows=(('SPEC-001', 'SPEC-001 title'),), plan_extra='',
              files='docs/plan.md', accepted='docs/plan.md', review=True, decide=True, readme=None, commit=True):
    """A feature/refactor item with lead mode on: plan accepted by hand in a committed decide record.

    Built once per process for each set of arguments; every call gets its own copy (test_scripts.cached)."""
    args = (typ, specs, lanes, cfg, rows, plan_extra, files, accepted, review, decide, readme, commit)
    return cached(tc, lambda t: _lead_item(t, *args), 'lead_item', *args)


def _lead_item(tc, typ, specs, lanes, cfg, rows, plan_extra, files, accepted, review, decide, readme, commit):
    r = Item(tc, list(specs), list(lanes), cfg=cfg)
    if not specs:
        r.no_specs()
    r.set_readme_fm(readme or {'type': typ})
    os.makedirs(r.p(r.item, 'docs'), exist_ok=True)
    open(r.p(r.item, 'docs', 'plan.md'), 'w').write(plan_text(rows, plan_extra))
    r.record('intake', type=typ, ask='x', source='chat')
    if decide:
        keys = dict(files=f'"{files}"')
        if accepted is not None:
            keys.update(accepted_by='human', accepted_files=f'"{accepted}"')
        r.record('decide', **keys)
    if review and 'review' in FLOWS_OF.get(typ, ()):
        r.record('review', report='reports/review.md')
    if commit:
        r.commit_all('lead item')
    return r


FLOWS_OF = {'feature': ('intake', 'decide', 'review'), 'refactor': ('intake', 'decide')}


class Lead(unittest.TestCase):
    """ADR-0006 SPEC-003: lead_status, the lead actor and the hints."""

    def test_lead_on_feature_and_refactor_at_spec(self):
        flows = json.load(open(os.path.join(ROOT, 'flows.json')))
        for typ in ('feature', 'refactor'):
            r = lead_item(self, typ)
            code, out = r.state()
            self.assertEqual(code, 0, out)
            self.assertEqual((out['phase'], out['state'], out.get('actor')), ('spec', 'active', 'lead'), (typ, out))
            self.assertTrue(out['lead']['on'], out['lead'])
            self.assertEqual(out['lead']['leadable'], flows['types'][typ]['leadable'])
            self.assertEqual(out['lead']['accepted'], ['docs/plan.md'])
            self.assertEqual(out['why'], 'lead: run lead-check, then init --lead')

    def test_rule_registry_and_an_extra_rule_runs(self):
        m = load_module()
        self.assertEqual(list(m.LEAD_RULES), ['decide-accepted-by-human', 'full-acceptance', 'single-accepted-plan',
                                              'review-not-waived', 'readme-pinned'])
        r = lead_item(self)
        root = sh(r.dir, 'git', 'rev-parse', '--show-toplevel').strip()
        item = os.path.join(root, r.item)
        cfg = dict(workDir='.claude/work', flows=LEAD_CFG['flows'])
        recs = m.load_item(root, item)['records']
        cwd = os.getcwd()
        os.chdir(root)
        self.addCleanup(os.chdir, cwd)
        self.assertTrue(m.lead_status(root, item, cfg, 'feature', recs)['on'])
        m.LEAD_RULES['extra'] = lambda ctx: 'the extra rule says no'
        self.assertEqual(m.lead_status(root, item, cfg, 'feature', recs)['why'], 'the extra rule says no')

    def test_readme_changed_since_the_decide_commit(self):
        for fm in ({'type': 'feature', 'waivers': {'deploy': 'library'}}, {'type': 'refactor'}):
            r = lead_item(self)
            p = r.p(r.item, 'README.md')
            body = open(p).read().split('---\n', 2)[2]
            open(p, 'w').write(fm_block(fm) + body)
            out = r.state()[1]
            self.assertFalse(out['lead']['on'], fm)
            self.assertIn('README type or waivers changed', out['lead']['why'])

    def test_feature_at_review_keeps_the_agent(self):
        r = lead_item(self, review=False)
        out = r.state()[1]
        self.assertTrue(out['lead']['on'])
        self.assertEqual((out['phase'], out['state']), ('review', 'active'))
        self.assertNotIn('actor', out)

    def test_off_cases_name_the_missing_piece(self):
        W = {'review': 'none'}
        cases = [
            (dict(cfg=None), 'not opted in'),
            (dict(cfg={'flows': {'feature': {'lead': False}}}), 'not opted in'),
            (dict(cfg={'flows': {'feature': {'lead': True, 'waive': W}}}), 'review is waived'),
            (dict(readme={'type': 'feature', 'waivers': W}), 'review is waived'),
            (dict(decide=False), 'no decide record'),
            (dict(accepted=None), 'no accepted_by: human'),
            (dict(files='docs/plan.md, docs/other.md'), 'docs/other.md'),
            (dict(accepted='docs/plan.md, docs/missing.md'), 'unresolved'),
            (dict(rows=()), 'no single accepted plan'),
        ]
        for kw, why in cases:
            r = lead_item(self, **kw)
            if 'files' in kw:
                open(r.p(r.item, 'docs', 'other.md'), 'w').write('x\n')
                r.commit_all('other doc')
            if kw.get('rows') == ():
                open(r.p(r.item, 'docs', 'plan.md'), 'w').write('# no breakdown\n')
                r.commit_all('no breakdown')
            code, out = r.state()
            self.assertEqual(code, 0, (kw, out))
            self.assertFalse(out['lead']['on'], kw)
            self.assertIn(why, out['lead']['why'], kw)
        r = lead_item(self)
        r.record('decide', exit_='fail', why='no')
        r.commit_all('fail')
        self.assertIn('exit: fail', r.state()[1]['lead']['why'])

    def test_other_types_are_never_led(self):
        for typ in ('bug', 'chore', 'spike'):
            r = Item(self, [], [], cfg=LEAD_CFG)
            r.no_specs()
            r.set_readme_fm({'type': typ})
            out = r.state()[1]
            self.assertFalse(out['lead']['on'], typ)
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE, cfg=LEAD_CFG)
        out = r.state()[1]
        self.assertEqual((out['type'], out['lead']['on']), ('legacy', False))

    def test_configured_but_off_hints(self):
        r = lead_item(self, decide=False)
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('decide', 'waiting-on-human'))
        self.assertIn('accepted_by=human', out['why'])
        r = lead_item(self, accepted=None)
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('spec', 'waiting-on-human'))
        self.assertIn('lead mode off (the decide record has no accepted_by: human)', out['why'])
        self.assertIn('/speclane:init fx', out['why'])
        r = lead_item(self, decide=False, cfg=None)            # not configured: today's hint, unchanged
        self.assertEqual(r.state()[1]['why'], 'accept the ADRs and close the questions that block delivery')


LEAD_TWO = [('A', ['SPEC-001', 'SPEC-002'], 'default', [])]
LEAD_ROWS = (('SPEC-001', 'SPEC-001 title'), ('SPEC-002', 'SPEC-002 title'))


def write_handoff(r, clean=(), blockers=(), warnings=(), notes=(), round_=1, unparsed=False, checked=None, commit=True):
    """reports/handoff-check.md in handoff-record's format (SPEC-006), hashing every draft unless `checked` is given."""
    if checked is None:
        checked = [s for s in ('SPEC-001', 'SPEC-002', 'SPEC-003') if os.path.exists(r.p(r.item, 'specs', f'{s}-x.md'))]
    hashes = ', '.join(f'{s}={sh(r.dir, "git", "hash-object", "--no-filters", r.p(r.item, "specs", f"{s}-x.md")).strip()}' for s in checked)
    lines = [f'# Hand-off check: {r.slug}', '', '**Date**: 2026-12-09 · **Agent**: speclane:handoff-check (test)', '**Summary**: s', '']
    if unparsed:
        lines += ['## Unparsed output', '', 'garbage', '']
    for name, ids in (('Blockers', blockers), ('Warnings', warnings), ('Notes', notes)):
        if ids:
            lines += [f'## {name}', '| Spec | Check | Detail | Ref |', '|------|-------|--------|-----|']
            lines += [f'| {i} | size | d | r |' for i in ids] + ['']
    lines += [f'**Clean**: {", ".join(clean)}', f'**Round**: {round_}', f'**Checked**: {hashes}', '']
    os.makedirs(r.p(r.item, 'reports'), exist_ok=True)
    open(r.p(r.item, 'reports', 'handoff-check.md'), 'w').write('\n'.join(lines))
    if commit:
        r.commit_all('handoff')


def approvable_item(tc, typ='feature', specs=None, **kw):
    specs = specs or [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'])]
    return lead_item(tc, typ, specs, LEAD_TWO, rows=kw.pop('rows', LEAD_ROWS), **kw)


class LeadApprove(unittest.TestCase):
    """ADR-0006 SPEC-004: lead_approvable, the approve row, hand approvals and revoked acceptance."""

    def setUp(self):
        adr_text = '# ADR\n\n- **Status:** Proposed\n- **Tier:** ask\n\n## Context\n'
        self.adr = lambda r: (os.makedirs(r.p('docs', 'adr'), exist_ok=True),
                              open(r.p('docs', 'adr', '0009-ask.md'), 'w').write(adr_text))

    def ready(self, **kw):
        r = approvable_item(self, **kw)
        self.adr(r)
        r.commit_all('adr')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        return r

    def assert_held(self, r, sid, why):
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'), out)
        self.assertNotIn('actor', out)
        self.assertIn('approve by hand', out['why'])
        self.assertIn(sid, out['why'])
        self.assertIn(why, out['why'])

    def test_feature_lead_approves_refactor_waits(self):
        r = self.ready()
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state'], out.get('actor')), ('approve', 'active', 'lead'), out)
        r2 = self.ready(typ='refactor')
        out = r2.state()[1]
        self.assertTrue(out['lead']['on'])
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'))
        self.assertNotIn('actor', out)

    def test_each_reason_holds_approve(self):
        r = self.ready(rows=(('SPEC-001', 'SPEC-001 title'),))
        self.assert_held(r, 'SPEC-002', 'not a row of the accepted plan')
        r = self.ready(rows=(('SPEC-001', 'SPEC-001 title'), ('SPEC-002', 'Something else')))
        self.assert_held(r, 'SPEC-002', 'title differs')
        r = approvable_item(self)
        self.assert_held(r, 'SPEC-001', 'no hand-off report')
        r = self.ready()
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'), unparsed=True)
        self.assert_held(r, 'SPEC-001', 'unparsed')
        r = self.ready()
        write_handoff(r, clean=('SPEC-001',), blockers=('SPEC-002',))
        self.assert_held(r, 'SPEC-002', 'hand-off blocker')
        r = self.ready()
        open(r.p(r.item, 'specs', 'SPEC-002-x.md'), 'a').write('edited after the check\n')
        self.assert_held(r, 'SPEC-002', 'changed since its hand-off check')
        r = approvable_item(self, specs=[S('SPEC-001', 'A', status='draft'),
                                         S('SPEC-002', 'A', status='draft', deps=['SPEC-001'], extra='Under ADR-0009.\n')])
        self.adr(r)
        r.commit_all('adr')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        self.assert_held(r, 'SPEC-002', 'cites ask-tier ADR-0009')
        self.assertEqual(r.state()[1]['lead']['ask_tier'], ['ADR-0009'])

    def test_title_match_ignores_case_and_spacing(self):
        r = self.ready(rows=(('SPEC-001', 'spec-001   TITLE'), ('SPEC-002', 'SPEC-002 title')))
        self.assertEqual(r.state()[1]['state'], 'active')

    def test_warnings_and_notes_only_are_approvable(self):
        r = self.ready()
        write_handoff(r, warnings=('SPEC-001',), notes=('SPEC-002',))
        out = r.state()[1]
        self.assertEqual((out['state'], out.get('actor')), ('active', 'lead'), out)

    def test_ask_tier_history_and_plan_row(self):
        r = approvable_item(self, specs=[S('SPEC-001', 'A', status='draft'),
                                         S('SPEC-002', 'A', status='draft', deps=['SPEC-001'], extra='Under ADR-0009.\n')])
        self.adr(r)
        r.commit_all('adr')
        p = r.p(r.item, 'specs', 'SPEC-002-x.md')
        text = open(p).read()
        open(p, 'w').write(text.replace('Under ADR-0009.', 'No ADR here.'))
        r.commit_all('edit the citation out')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        self.assert_held(r, 'SPEC-002', 'ask-tier ADR-0009')
        r = self.ready(plan_extra='- **SPEC-001 SPEC-001 title** — scope\n  - follows ADR-0009\n- **SPEC-002 x** — y\n')
        self.assert_held(r, 'SPEC-001', 'ask-tier ADR-0009')
        self.assertNotIn('SPEC-002', r.state()[1]['why'])

    def test_deleted_then_re_added_spec_is_untraced(self):
        r = approvable_item(self)
        p = r.p(r.item, 'specs', 'SPEC-002-x.md')
        text = open(p).read()
        os.remove(p)
        r.commit_all('delete SPEC-002')
        open(p, 'w').write(text)
        r.commit_all('re-add SPEC-002')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        self.assert_held(r, 'SPEC-002', 'untraced')

    def test_hand_approval_edited_afterwards_is_an_error_with_lead_on(self):
        specs = [S('SPEC-001', 'A', status='approved'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'])]
        r = approvable_item(self, specs=specs)
        write_handoff(r, clean=('SPEC-002',), checked=['SPEC-002'])
        self.assertEqual(r.state()[1]['state'], 'active')
        r.set_fm('SPEC-001', 'rounds', '0 # unblocked')             # frontmatter only: fine
        self.assertEqual(r.state()[1]['state'], 'active')
        p = r.p(r.item, 'specs', 'SPEC-001-x.md')
        open(p, 'a').write('a new criterion\n')
        out = r.state()[1]
        self.assertEqual(out['state'], 'error')
        self.assertIn('SPEC-001 changed after you approved it', out['why'])
        r2 = approvable_item(self, specs=specs, cfg=None)            # lead off: no check
        open(r2.p(r2.item, 'specs', 'SPEC-001-x.md'), 'a').write('a new criterion\n')
        self.assertNotEqual(r2.state()[1]['state'], 'error')

    def test_round_limit_waits_on_you(self):
        r = self.ready()
        write_handoff(r, clean=('SPEC-001',), blockers=('SPEC-002',), round_=3)
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'))
        self.assertIn('hand-off blockers after 3 rounds: SPEC-002', out['why'])
        write_handoff(r, clean=('SPEC-001',), blockers=('SPEC-002',), round_=2)
        self.assertNotIn('hand-off blockers after', r.state()[1]['why'])
        r = lead_item(self)                                          # the spec row, too
        write_handoff(r, blockers=('SPEC-001',), round_=3, checked=[])
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('spec', 'waiting-on-human'))
        self.assertIn('hand-off blockers after 3 rounds', out['why'])

    def test_revoked_acceptance_holds_lead_approvals(self):
        def by_lead(r, sid):
            p = r.p(r.item, 'specs', f'{sid}-x.md')
            text = open(p).read()
            open(p, 'w').write(text.replace('status: approved\n', 'status: approved\napproved_by: lead\n', 1))
        specs = [S('SPEC-001', 'A', status='approved'), S('SPEC-002', 'A', status='approved', deps=['SPEC-001'])]
        r = approvable_item(self, specs=specs, cfg=None)
        by_lead(r, 'SPEC-002')
        r.commit_all('lead approval')
        out = r.state()[1]
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'))
        self.assertIn('SPEC-002 approved by the lead without a current acceptance', out['why'])
        r.commit_spec('SPEC-002')                                    # committed: past approve, not reopened
        r.commit_spec('SPEC-001')
        self.assertEqual(r.state()[1]['phase'], 'execute')


class HandApprovalRun(unittest.TestCase):
    """adr-0006-followups SPEC-001: the baseline is the first hand-approved version of the current approval run."""

    WHY = 'SPEC-001 changed after you approved it'

    def item(self, approved_by=None, cfg=LEAD_CFG):
        specs = [S('SPEC-001', 'A', status='approved'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'])]
        r = approvable_item(self, specs=specs, cfg=cfg)
        if approved_by:
            self.approved_by(r, approved_by)
            r.commit_all(f'approved_by {approved_by}')
        write_handoff(r, clean=('SPEC-002',), checked=['SPEC-002'])
        return r

    def path(self, r):
        return r.p(r.item, 'specs', 'SPEC-001-x.md')

    def approved_by(self, r, who):
        text = open(self.path(r)).read()
        text = re.sub(r'^approved_by:.*\n', '', text, flags=re.M)
        if who:
            text = text.replace('status: approved\n', f'status: approved\napproved_by: {who}\n', 1)
        open(self.path(r), 'w').write(text)

    def edit(self, r, line='a new criterion'):
        open(self.path(r), 'a').write(line + '\n')

    def status(self, r, st, msg=None):
        r.set_fm('SPEC-001', 'status', st)
        if msg:
            r.commit_all(msg)

    def assert_error(self, r):
        out = r.state()[1]
        self.assertEqual(out['state'], 'error', out)
        self.assertIn(self.WHY, out['why'])
        self.assertTrue(out['why'].endswith('revert the edit, or set it to draft and approve it again'), out['why'])

    def assert_ok(self, r):
        out = r.state()[1]
        self.assertNotEqual(out['state'], 'error', out)

    def test_uncommitted_and_committed_edits(self):
        for who in (None, 'human'):
            r = self.item(approved_by=who)
            self.assert_ok(r)
            self.edit(r)
            self.assert_error(r)
            r.commit_all('edit kept approved')
            self.assert_error(r)

    def test_execute_statuses_continue_the_run(self):
        for st in ('skipped', 'committed'):
            r = self.item()
            self.status(r, st)
            self.edit(r)
            r.commit_all(f'{st} plus edit')
            self.status(r, 'approved', 'approved again')
            self.assert_error(r)

    def test_lead_approval_then_line_removed(self):
        r = self.item(approved_by='lead')
        self.approved_by(r, None)
        r.commit_all('line removed')
        self.assert_ok(r)
        self.edit(r)
        r.commit_all('edit')
        self.assert_error(r)

    def test_no_error_cases(self):
        r = self.item()
        r.set_fm('SPEC-001', 'rounds', '0 # unblocked')
        r.commit_all('frontmatter only')
        self.assert_ok(r)
        r = self.item()                                              # the unreachable-sha move
        self.status(r, 'committed')
        self.edit(r, '\n### Converge Checklist\n<!-- written by execute -->\n- [x] thing')
        r.commit_all('committed with checklist')
        self.status(r, 'approved', 'back to approved')
        self.assert_ok(r)
        for st in ('draft', 'blocked'):                              # a deliberate re-approval
            r = self.item()
            self.status(r, st)
            self.edit(r)
            r.commit_all(f'{st} plus edit')
            self.status(r, 'approved', 're-approved')
            self.assert_ok(r)
        r = self.item()                                              # committed draft, approval uncommitted
        self.status(r, 'draft', 'back to draft')
        self.edit(r)
        r.commit_all('draft edit')
        self.status(r, 'approved')
        self.assert_ok(r)
        r = self.item(cfg=None)                                      # lead off
        self.edit(r)
        r.commit_all('edit')
        self.assert_ok(r)

    def test_merged_side_branch_edit(self):
        r = self.item()
        main = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'checkout', '-qb', 'side')
        self.edit(r)
        r.commit_all('side edit')
        sh(r.dir, 'git', 'checkout', '-q', main)
        sh(r.dir, 'git', 'merge', '-q', '--no-ff', '-m', 'merge side', 'side')
        self.assert_error(r)


class AskTierOpen(unittest.TestCase):
    """adr-0006-followups SPEC-003: lead.ask_tier_open leaves out accepted ask-tier ADRs unchanged since the decide commit."""

    ADR = '# ADR-0009: x\n\n- **Status:** Accepted\n- **Tier:** ask\n\n## Context\n'

    def write_adr(self, r, *where):
        where = where or ('docs', 'adr')
        os.makedirs(r.p(*where), exist_ok=True)
        open(r.p(*where, '0009-x.md'), 'w').write(self.ADR)
        return r.p(*where, '0009-x.md')

    def item(self, commit=True, cfg=LEAD_CFG, specs=None, accepted='docs/plan.md, ADR-0009', in_item=False):
        kw = dict(files=accepted, accepted=accepted, commit=False, cfg=cfg)
        r = approvable_item(self, specs=specs, **kw) if specs else lead_item(self, **kw)
        self.adr_path = self.write_adr(r, *((r.item, 'docs', 'adr') if in_item else ()))
        if commit:
            r.commit_all('lead item with an accepted ask-tier ADR')
        return r

    def lead(self, r):
        return r.state()[1]['lead']

    def test_accepted_unchanged_is_settled(self):
        lead = self.lead(self.item())
        self.assertTrue(lead['on'], lead)
        self.assertEqual(lead['ask_tier'], ['ADR-0009'])
        self.assertEqual(lead['ask_tier_open'], [])
        lead = self.lead(self.item(cfg=None))
        self.assertFalse(lead['on'])
        self.assertEqual(lead['ask_tier_open'], [])
        lead = self.lead(self.item(commit=False))                     # decide record not committed
        self.assertEqual(lead['ask_tier_open'], ['ADR-0009'])

    def test_changed_since_the_decide_commit(self):
        r = self.item()
        open(self.adr_path, 'a').write('more\n')
        self.assertEqual(self.lead(r)['ask_tier_open'], ['ADR-0009'])   # uncommitted
        r.commit_all('edit the ADR')
        self.assertEqual(self.lead(r)['ask_tier_open'], ['ADR-0009'])   # committed

    def test_cited_but_not_accepted(self):
        specs = [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'], extra='Under ADR-0009.\n')]
        r = self.item(specs=specs, accepted='docs/plan.md')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        lead = self.lead(r)
        self.assertTrue(lead['on'], lead)
        self.assertEqual(lead['ask_tier'], ['ADR-0009'])
        self.assertEqual(lead['ask_tier_open'], ['ADR-0009'])

    def test_accepted_by_path_cited_by_id(self):
        specs = [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A', status='draft', deps=['SPEC-001'], extra='Under ADR-0009.\n')]
        r = self.item(specs=specs, accepted='docs/plan.md, docs/adr/0009-x.md', in_item=True)
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        out = r.state()[1]
        self.assertTrue(out['lead']['on'], out['lead'])
        self.assertIn('ADR-0009', out['lead']['ask_tier'])
        self.assertEqual(out['lead']['ask_tier_open'], [])
        self.assertEqual((out['phase'], out['state']), ('approve', 'waiting-on-human'), out)   # still yours to approve
        self.assertIn('cites ask-tier ADR-0009', out['why'])


class StatusViewKeys(unittest.TestCase):
    """Plan phase 5: the status view needs titles and lanes, which reconcile now passes through."""

    def test_title_lanes_and_spec_details(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B', status='blocked', deps=['SPEC-001'], reason='flaky')], TWO)
        out = r.state()[1]
        self.assertEqual(out['title'], 'FX')
        self.assertEqual(out['lanes']['B'], dict(specs=['SPEC-002'], worker='sonnet', deps=['A']))
        self.assertEqual({k: out['specs']['SPEC-002'][k] for k in ('title', 'deps', 'blocked_reason')},
                         dict(title='SPEC-002 title', deps=['SPEC-001'], blocked_reason='flaky'))

    def test_title_set_before_early_returns(self):
        r = Item(self, [], [])
        r.no_specs()
        open(r.p(r.item, 'README.md'), 'w').write('---\n# a frontmatter comment\nstate: dropped\n---\n# Gone\n')
        self.assertEqual(r.state()[1]['title'], 'Gone')


class Deferred(unittest.TestCase):
    """adr-0006 SPEC-013: deferred specs in the checks, the walk and the inbox."""

    def test_checks(self):
        from importlib import util
        spec = util.spec_from_file_location('item_state_mod', ITEM_STATE)
        m = util.module_from_spec(spec); spec.loader.exec_module(m)
        st = lambda *xs: {f'SPEC-{i:03d}': dict(status=x) for i, x in enumerate(xs, 1)}
        self.assertTrue(m.CHECKS['all-approved']('legacy', st('approved', 'deferred'), {}))
        self.assertFalse(m.CHECKS['all-approved']('legacy', st('draft', 'deferred'), {}))
        self.assertTrue(m.CHECKS['all-done']('legacy', st('done', 'deferred'), {}))
        self.assertFalse(m.CHECKS['all-done']('legacy', st('deferred', 'deferred'), {}))
        self.assertFalse(m.CHECKS['all-done']('legacy', st('done', 'approved'), {}))
        self.assertFalse(m.CHECKS['all-done']('legacy', {}, {}))
        self.assertTrue(m.CHECKS['all-done']('legacy', st('done'), {}))

    def test_flows_json_unchanged(self):
        code = subprocess.run(['git', 'diff', '--quiet', 'main', '--', 'flows.json'], cwd=ROOT).returncode
        if code == 128:
            self.skipTest('no main branch here')
        self.assertEqual(code, 0)

    def test_every_spec_deferred_waits_on_you(self):
        r = Item(self, [S('SPEC-001', 'A'), S('SPEC-002', 'A')], [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        defer(r, 'SPEC-001'); defer(r, 'SPEC-002')
        code, out = r.state()
        self.assertEqual(code, 0, out)
        self.assertEqual((out['phase'], out['state']), ('execute', 'waiting-on-human'))
        self.assertIn('every spec is deferred: undefer one or drop the item', out['why'])

    def test_held_only_behind_deferred_waits_on_you(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B'), S('SPEC-003', 'C', deps=['SPEC-002'])],
                 [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', ['B'])])
        defer(r, 'SPEC-002', reason='"outbox not built"')
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('execute', 'waiting-on-human'), out)
        self.assertEqual(out['why'], 'SPEC-003 waits on deferred SPEC-002 (outbox not built): defer SPEC-003 too, or undefer SPEC-002')
        self.assertEqual(out['specs']['SPEC-002']['deferred_reason'], 'outbox not built')

    def test_another_runnable_spec_keeps_execute_active(self):
        r = Item(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B'), S('SPEC-003', 'C', deps=['SPEC-002'])],
                 [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', ['B'])])
        defer(r, 'SPEC-002')
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('execute', 'active'), out)

    def test_only_deferred_left_goes_to_finalize_and_inbox(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B')], TWO)
        defer(r, 'SPEC-002')
        code, out = r.state()
        self.assertEqual((out['phase'], out['state']), ('finalize', 'active'), out)
        code, inbox = r.state('--inbox')
        row = next(i for i in inbox['items'] if i['item'] == 'fx')
        self.assertEqual((row['phase'], row['state']), ('finalize', 'active'))


class SingleItem(unittest.TestCase):
    """`item_state.py <item>` reconciles the item once: the current checkout's copy in the branch scan is
    the row already computed, and each read-only git query runs once per evaluation."""

    def setUp(self):
        r = self.r = approvable_item(self)                         # lead on, at approve: every lead check runs
        os.makedirs(r.p('docs', 'adr'), exist_ok=True)
        open(r.p('docs', 'adr', '0009-ask.md'), 'w').write('# ADR\n\n- **Status:** Proposed\n- **Tier:** ask\n\n## Context\n')
        r.commit_all('adr')
        write_handoff(r, clean=('SPEC-001', 'SPEC-002'))
        self.wt = tempfile.mkdtemp(prefix='speclane-wt-')
        os.rmdir(self.wt)
        self.addCleanup(shutil.rmtree, self.wt, True)
        self.bin = tempfile.mkdtemp(prefix='speclane-bin-')
        self.addCleanup(shutil.rmtree, self.bin, True)
        self.log = os.path.join(self.bin, 'calls')
        git = shutil.which('git')
        open(os.path.join(self.bin, 'git'), 'w').write(f'#!/bin/sh\necho "$*" >> "{self.log}"\nexec "{git}" "$@"\n')
        os.chmod(os.path.join(self.bin, 'git'), 0o755)

    def further_elsewhere(self):
        """Branch feat in a worktree, both specs approved there (uncommitted); branch side without a worktree."""
        sh(self.r.dir, 'git', 'branch', 'side')
        sh(self.r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', self.wt)
        for sid in ('SPEC-001', 'SPEC-002'):
            p = os.path.join(self.wt, self.r.item, 'specs', f'{sid}-x.md')
            text = open(p).read()
            open(p, 'w').write(text.replace('status: draft', 'status: approved'))

    def calls(self, arg, cwd=None):
        """(output, git command lines) of one run."""
        open(self.log, 'w').close()
        env = dict(os.environ, PATH=self.bin + os.pathsep + os.environ['PATH'])
        res = subprocess.run(['python3', '-I', ITEM_STATE, arg], cwd=cwd or self.r.dir, capture_output=True, text=True, env=env)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return json.loads(res.stdout), open(self.log).read().splitlines()

    def test_output_is_the_all_row_plus_elsewhere(self):
        self.further_elsewhere()
        out, _ = self.calls(self.r.item)
        row = next(i for i in self.r.state('--all')[1]['items'] if i['item'] == 'fx')
        self.assertEqual({k: v for k, v in out.items() if k != 'elsewhere'}, row)
        self.assertEqual((out['phase'], out['state'], out['actor']), ('approve', 'active', 'lead'))
        self.assertEqual(out['elsewhere'], dict(branch='feat', worktree=out['elsewhere']['worktree'], phase='execute', state='active'))
        self.assertIn(out['elsewhere']['worktree'], (self.wt, os.path.realpath(self.wt)))
        here, _ = self.calls(self.r.item, cwd=self.wt)                 # the furthest copy itself: nothing elsewhere
        self.assertIsNone(here['elsewhere'])
        sh(self.r.dir, 'git', 'switch', '-q', '--detach')             # a detached HEAD is in no branch list
        out, _ = self.calls(self.r.item)
        self.assertEqual({k: v for k, v in out.items() if k != 'elsewhere'}, row)
        self.assertEqual(out['elsewhere']['branch'], 'feat')

    def test_nothing_further_elsewhere(self):
        out, _ = self.calls(self.r.item)
        self.assertIsNone(out['elsewhere'])
        self.assertEqual(out['state'], 'active')

    def test_each_read_only_query_runs_once(self):
        _, item = self.calls(self.r.item)
        _, inbox = self.calls('--inbox')
        self.assertLessEqual(len(item), len(inbox))                    # the item is not reconciled a second time
        for q in ('log -1 --format=%H -- .claude/work/items/fx/phases/decide.md',
                  'log --branches --remotes -p --format= -- .claude/work/items/fx/specs/SPEC-001-*',
                  'log --branches --remotes -p --format= -- .claude/work/items/fx/specs/SPEC-002-*'):
            self.assertEqual(item.count(q), 1, q)


class FlowsFile(unittest.TestCase):
    """ADR-0007: flows.json is the phase library and the flows; the loader refuses a bad file."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        spec = importlib.util.spec_from_file_location('item_state', ITEM_STATE)
        cls.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.m)
        with open(os.path.join(ROOT, 'flows.json')) as f:
            cls.good = json.load(f)

    def load(self, edit):
        import copy
        import tempfile
        data = copy.deepcopy(self.good)
        edit(data)
        d = tempfile.mkdtemp(prefix='speclane-flows-')
        self.addCleanup(shutil.rmtree, d, True)
        path = os.path.join(d, 'flows.json')
        with open(path, 'w') as f:
            json.dump(data, f)
        return self.m.load_flows(path)

    def refused(self, edit, msg):
        with self.assertRaises(self.m.Error) as cm:
            self.load(edit)
        self.assertIn(msg, str(cm.exception))

    def test_shipped_file_loads_with_todays_values(self):
        m = self.m
        self.assertEqual(m.ORDER, ['intake', 'diagnose', 'investigate', 'decide', 'review', 'spec', 'approve', 'execute',
                                   'finalize', 'deploy', 'verify-deployed', 'report'])
        self.assertEqual(m.FLOWS['chore'], ['intake', 'spec', 'approve', 'execute'])
        self.assertEqual(list(m.FLOWS), ['feature', 'bug', 'refactor', 'chore', 'spike', 'legacy'])
        self.assertEqual((m.INTERNAL, m.MAX_ATTEMPTS), ('legacy', 2))
        self.assertEqual({p: m.PHASES[p]['check'] for p in m.ORDER if m.PHASES[p]['kind'] == 'derived'},
                         {'spec': 'spec-shape', 'approve': 'all-approved', 'execute': 'all-done'})
        self.assertEqual(m.PHASES['diagnose']['keys'], ['observed', 'expected', 'root_cause', 'confidence', 'test_plan'])
        self.assertEqual(m.PHASES['spec']['keys'], [])
        # Data only: ADR-0006 reads it. Decision 2's table: refactor approval stays yours.
        self.assertEqual({t: v['leadable'] for t, v in m.TYPES.items() if 'leadable' in v},
                         {'feature': ['review', 'spec', 'approve'], 'refactor': ['spec']})

    def test_type_phases_exist_and_follow_the_library_order(self):
        self.refused(lambda d: d['types']['chore'].update(phases=['intake', 'execute', 'spec']), 'must follow the library order')
        self.refused(lambda d: d['types']['chore'].update(phases=['intake', 'spec', 'spec']), 'without repeats')
        self.refused(lambda d: d['types']['chore'].update(phases=['intake', 'triage']), 'triage is not a library phase')

    def test_kind_actor_check_and_keys(self):
        self.refused(lambda d: d['phases'][0].update(kind='gate'), 'kind must be record or derived')
        self.refused(lambda d: d['phases'][0].update(actor='lead'), 'actor must be human or agent')
        self.refused(lambda d: d['phases'][5].pop('check'), 'a derived phase has a registered check')
        self.refused(lambda d: d['phases'][0].pop('keys'), 'a record phase has keys')
        self.refused(lambda d: d['phases'][5].update(keys=['x']), 'a derived phase has a registered check')
        self.refused(lambda d: d['phases'][0].update(label='x'), 'unknown field(s) label')
        self.refused(lambda d: d['phases'][0].update(check='all-done'), 'a record phase has keys (a non-empty list of names) and no check')

    def test_unknown_check_or_rule_name(self):
        self.refused(lambda d: d['phases'][7].update(check='all-done-or-deferred'), 'a derived phase has a registered check')
        self.refused(lambda d: d['types']['bug']['specShape'].update(rule='test-last'), "unknown rule 'test-last'")
        self.refused(lambda d: d['types']['legacy'].update(rules=['skip-finalize']), 'unknown rule')

    def test_exactly_one_internal_type(self):
        self.refused(lambda d: d['types']['legacy'].pop('internal'), 'exactly one type must be internal')
        self.refused(lambda d: d['types']['spike'].update(internal=True), 'found 2')

    def test_leadable_names_phases_of_the_flow(self):
        self.refused(lambda d: d['types']['refactor'].update(leadable=['review']), 'types.refactor.leadable')
        self.refused(lambda d: d['types']['feature'].update(leadable='spec'), 'types.feature.leadable')
        self.assertEqual(self.load(lambda d: d['types']['bug'].update(leadable=['spec']))['types']['bug']['leadable'], ['spec'])

    def test_other_type_fields(self):
        self.refused(lambda d: d['types']['chore'].update(run='forever'), 'run: must be one-phase or until-waiting')
        self.refused(lambda d: d['types']['chore'].update(actors={'deploy': 'human'}), 'actors.deploy')
        self.refused(lambda d: d['types']['bug']['specShape'].update(count=3), 'test-first-lanes needs count 2')
        self.refused(lambda d: d['types']['spike'].update(specShape={'count': 1}), 'a type whose flow has a spec-shape phase')
        self.refused(lambda d: d['phases'][7].update(check=['all-done']), 'a derived phase has a registered check')
        self.refused(lambda d: d['types']['bug']['specShape'].update(rule=['x']), 'unknown rule')
        self.refused(lambda d: d['types']['chore'].update(lead=True), 'unknown field(s) lead')
        self.refused(lambda d: d.update(maxAttempts=0), 'maxAttempts')


if __name__ == '__main__':
    unittest.main()
