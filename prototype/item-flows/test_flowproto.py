"""Scenario tests for the work-item flow prototype. Each runs in a scratch git repo.

Run: python3 -m unittest prototype/item-flows/test_flowproto.py -v
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flowproto as fp  # noqa: E402

ITEMS = 'work/items'


def sh(root, *a):
    return subprocess.run(list(a), cwd=root, capture_output=True, text=True, check=True).stdout


class Repo:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix='flowproto-')
        sh(self.root, 'git', 'init', '-q', '-b', 'main')
        sh(self.root, 'git', 'config', 'user.email', 't@example.com')
        sh(self.root, 'git', 'config', 'user.name', 't')
        fp.write_text(os.path.join(self.root, 'x'), 'x\n')
        sh(self.root, 'git', 'add', 'x')
        sh(self.root, 'git', 'commit', '-q', '-m', 'init')

    def item(self, slug):
        return f'{ITEMS}/{slug}'

    def write_specs(self, slug, specs):
        """specs: {id: (status, lane[, converge])}; commits them like the spec drafter's script would."""
        d = os.path.join(self.root, self.item(slug), 'specs')
        os.makedirs(d, exist_ok=True)
        rels = []
        for sid, v in specs.items():
            fm = {'id': sid, 'status': v[0], 'lane': v[1]}
            if len(v) > 2:
                fm['converge'] = v[2]
            fp.write_text(os.path.join(d, f'{sid}.md'), fp.dump_fm(fm, f'# {sid}\n'))
            rels.append(f'{self.item(slug)}/specs/{sid}.md')
        sh(self.root, 'git', 'add', '--', *rels)
        sh(self.root, 'git', 'commit', '-q', '-m', f'specs {slug}', '--', *rels)

    def set_status(self, slug, status, ids=None, converge=None):
        it = fp.load(fp.FsReader(self.root), self.item(slug))
        self.write_specs(slug, {k: (status if (ids is None or k in ids) else s['status'], s['lane'], *( [converge] if converge else []))
                                for k, s in it['specs'].items()})

    def state(self, slug):
        return fp.reconcile(fp.load(fp.FsReader(self.root), self.item(slug)))

    def clean(self):
        return sh(self.root, 'git', 'status', '--porcelain') == ''

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


DIAG = {'observed': '7 results', 'expected': '3 results', 'root_cause': 'UTC vs local', 'confidence': 'confirmed', 'test_plan': 'date.test.ts'}


class T(unittest.TestCase):
    def setUp(self):
        self.r = Repo()

    def tearDown(self):
        self.r.close()

    def agents(self, slug, nspecs=1):
        r = self.r
        return {
            'diagnose': lambda it: DIAG,
            'spec': lambda it: r.write_specs(slug, {f'SPEC-00{i + 1}': ('draft', 'AB'[i]) for i in range(nspecs)}),
            'implement': lambda it: r.set_status(slug, 'committed'),
            'converge': lambda it: r.set_status(slug, 'done'),
            'finalize': lambda it: {'verdict': 'pass'},
            'verify-deployed': lambda it: {'checks': 'GET /search 200', 'result': 'pass'},
        }

    # --- chore: run until waiting; approve needs no record
    def test_chore_takes_new_plus_two_calls(self):
        r, slug = self.r, 'bump-eslint'
        fp.new(r.root, r.item(slug), 'chore', 'bump eslint')
        steps, st = fp.next_(r.root, r.item(slug), self.agents(slug))
        self.assertEqual([s[0] for s in steps], ['spec'])
        self.assertEqual((st['phase'], st['state']), ('approve', 'waiting-on-human'))
        r.set_status(slug, 'approved')                     # you approve: no record, the spec status is the record
        steps, st = fp.next_(r.root, r.item(slug), self.agents(slug))
        self.assertEqual([s[0] for s in steps], ['implement', 'converge'])
        self.assertEqual(st['state'], 'done')
        self.assertTrue(r.clean())

    # --- bug: one phase per call, test-first two specs, monotonic after the fix
    def test_bug_flow_and_monotonic_after_fix(self):
        r, slug = self.r, '42-date-filter'
        fp.new(r.root, r.item(slug), 'bug', 'date filter ignored', waivers={'deploy': 'library', 'verify-deployed': 'library'})
        a = self.agents(slug, nspecs=2)
        calls = 0
        while True:
            steps, st = fp.next_(r.root, r.item(slug), a)
            calls += 1
            if st['state'] == 'waiting-on-human' and st['phase'] == 'approve':
                r.set_status(slug, 'approved')  # the spec call's own result says "approve": no extra call
            if st['state'] in ('done', 'blocked') or calls > 10:
                break
        self.assertEqual(st['state'], 'done')
        self.assertEqual(calls, 5)  # diagnose, spec, implement, converge, finalize
        it = fp.load(fp.FsReader(r.root), r.item(slug))
        self.assertEqual(len(it['specs']), 2)
        self.assertEqual(it['records']['diagnose']['exit'], 'pass')  # never re-checked, so the fix can't undo it

    def test_bug_spec_shape_requires_two_specs(self):
        r, slug = self.r, 'b'
        fp.new(r.root, r.item(slug), 'bug', 'x')
        fp.next_(r.root, r.item(slug), self.agents(slug))           # diagnose
        fp.next_(r.root, r.item(slug), self.agents(slug, nspecs=1))  # drafter wrote only one spec
        self.assertEqual(r.state(slug)['phase'], 'spec')             # not test-first: spec phase not passed

    # --- new draft spec moves derived phases back (accepted on purpose)
    def test_new_draft_spec_reopens_approve(self):
        r, slug = self.r, 'c'
        fp.new(r.root, r.item(slug), 'chore', 'x')
        r.write_specs(slug, {'SPEC-001': ('done', 'A')})
        self.assertEqual(r.state(slug)['state'], 'done')
        r.write_specs(slug, {'SPEC-002': ('draft', 'A')})
        self.assertEqual((r.state(slug)['phase'], r.state(slug)['state']), ('spec', 'active'))  # chore shape = 1 spec

    # --- human record phase: next evaluates the check first, then records and moves on
    def test_human_phase_recorded_when_done(self):
        r, slug = self.r, 'd'
        fp.new(r.root, r.item(slug), 'bug', 'x', waivers={'verify-deployed': 'n/a'})
        r.write_specs(slug, {'SPEC-001': ('done', 'A'), 'SPEC-002': ('done', 'B')})
        a = self.agents(slug)
        fp.next_(r.root, r.item(slug), a)                            # diagnose
        steps, st = fp.next_(r.root, r.item(slug), a)                # finalize
        self.assertEqual((st['phase'], st['state']), ('deploy', 'waiting-on-human'))
        steps, st = fp.next_(r.root, r.item(slug), a)                # nothing deployed yet: still waiting
        self.assertEqual(steps, [])
        deployed = {'deploy': lambda it: {'sha': 'abc', 'env': 'prod', 'how': 'wrangler deploy'}}
        steps, st = fp.next_(r.root, r.item(slug), a, human=deployed)
        self.assertEqual(steps, [('deploy', 'pass (human)')])
        self.assertEqual(st['state'], 'done')

    # --- legacy: works from spec statuses, writes nothing
    def test_legacy_item_reads_without_writing(self):
        r, slug = self.r, 'old-v5'
        r.write_specs(slug, {'SPEC-001': ('done', 'A'), 'SPEC-002': ('committed', 'A')})
        st = r.state(slug)
        self.assertEqual((st['phase'], st['state']), ('converge', 'active'))
        self.assertTrue(r.clean())
        self.assertFalse(os.path.exists(os.path.join(r.root, r.item(slug), 'phases')))

    # --- agent phase fails twice -> blocked; redo unblocks; redo drops later records too
    def test_retry_block_and_redo(self):
        r, slug = self.r, 'e'
        fp.new(r.root, r.item(slug), 'bug', 'x')
        bad = {**self.agents(slug), 'diagnose': lambda it: {'observed': 'only this'}}
        _, st = fp.next_(r.root, r.item(slug), bad)
        self.assertEqual((st['phase'], st['state']), ('diagnose', 'active'))
        _, st = fp.next_(r.root, r.item(slug), bad)
        self.assertEqual(st['state'], 'blocked')
        removed = fp.redo(r.root, r.item(slug), 'diagnose')
        self.assertEqual(removed, ['diagnose'])
        _, st = fp.next_(r.root, r.item(slug), self.agents(slug))
        self.assertEqual(st['phase'], 'spec')
        # redo from intake removes intake AND diagnose, so nothing stale survives
        self.assertEqual(sorted(fp.redo(r.root, r.item(slug), 'intake')), ['diagnose', 'intake'])
        self.assertEqual((r.state(slug)['phase'], r.state(slug)['state']), ('intake', 'waiting-on-human'))

    def test_blocked_spec_blocks_item_and_unblock_resumes(self):
        r, slug = self.r, 'f'
        fp.new(r.root, r.item(slug), 'chore', 'x')
        r.write_specs(slug, {'SPEC-001': ('blocked', 'A')})
        self.assertEqual(r.state(slug)['state'], 'blocked')
        r.set_status(slug, 'approved')  # the runbook's unblock: status approved, rounds 0
        self.assertEqual(r.state(slug)['phase'], 'implement')

    def test_open_question_and_untestable_wait_on_you(self):
        r, slug = self.r, 'g'
        fp.new(r.root, r.item(slug), 'chore', 'x')
        r.write_specs(slug, {'SPEC-001': ('committed', 'A', 'untestable (1/3)')})
        st = r.state(slug)
        self.assertEqual((st['phase'], st['state']), ('converge', 'waiting-on-human'))
        q = os.path.join(r.root, r.item(slug), 'questions.md')
        fp.write_text(q, '- [ ] Q1: which time zone?\n')
        self.assertIn('Q1', r.state(slug)['why'])
        fp.write_text(q, '- [x] Q1: which time zone? -> UTC\n')
        self.assertNotIn('Q1', r.state(slug)['why'])

    def test_dropped(self):
        r, slug = self.r, 'h'
        fp.new(r.root, r.item(slug), 'chore', 'x')
        p = os.path.join(r.root, r.item(slug), 'README.md')
        fp.write_text(p, fp.dump_fm({'type': 'chore', 'state': 'dropped', 'dropped_reason': 'dup of #7'}))
        self.assertEqual(r.state(slug)['state'], 'dropped')

    # --- inbox across branches; next refuses an item whose furthest copy is elsewhere
    def test_inbox_reads_other_branches_and_next_refuses_elsewhere(self):
        r, slug = self.r, 'i'
        fp.new(r.root, r.item(slug), 'chore', 'x')
        sh(r.root, 'git', 'switch', '-q', '-c', 'feature/i')
        r.write_specs(slug, {'SPEC-001': ('approved', 'A')})
        sh(r.root, 'git', 'switch', '-q', 'main')
        fp.new(r.root, r.item('j'), 'chore', 'y')
        rows = {slug_: (b, st['phase']) for slug_, b, st in fp.inbox(r.root, ITEMS)}
        self.assertEqual(rows[slug], ('feature/i', 'implement'))   # the further copy wins
        self.assertEqual(rows['j'], ('main', 'spec'))
        steps, st = fp.next_(r.root, r.item(slug), self.agents(slug))
        self.assertEqual((steps, st['state']), ([], 'elsewhere'))
        self.assertIn('feature/i', st['why'])

    def test_waiver_skips_phase(self):
        r, slug = self.r, 'k'
        fp.new(r.root, r.item(slug), 'bug', 'x', waivers={'diagnose': 'repro is in the issue'})
        self.assertEqual(r.state(slug)['phase'], 'spec')


if __name__ == '__main__':
    unittest.main()
