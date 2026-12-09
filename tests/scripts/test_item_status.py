"""Scratch-repo tests for scripts/item_status.py, the status view (plan phase 5, design §6.2).

Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

from test_scripts import ROOT, S, defer, sh
from test_item_state import DIAG, ONE, TWO, Item, lead_item

STATUS = os.path.join(ROOT, 'scripts', 'item_status.py')
ITEM_STATE = os.path.join(ROOT, 'scripts', 'item_state.py')
EVIL = '<script>alert(1)</script> & "q" | x'


def run(cwd, *args, env=None):
    r = subprocess.run(['python3', '-I', STATUS, *args], cwd=cwd, capture_output=True, text=True, env=env)
    return r.returncode, r.stdout, r.stderr


class Base(unittest.TestCase):
    def setUp(self):
        self.out = tempfile.mkdtemp(prefix='speclane-status-out-')
        self.addCleanup(shutil.rmtree, self.out, True)
        self.html = os.path.join(self.out, 'status.html')

    def status(self, r, *args):
        code, out, err = run(r.dir, '--json', '--html', self.html, *args)
        self.assertEqual(code, 0, out + err)
        return json.loads(out)

    def by(self, m):
        return {i['item']: i for i in m['items']}


class Rows(Base):
    def test_rows_match_the_inbox_across_branches_and_worktrees(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        wt = tempfile.mkdtemp(prefix='speclane-wt-')
        os.rmdir(wt)
        self.addCleanup(shutil.rmtree, wt, True)
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'feat', wt)
        p = os.path.join(wt, r.item, 'specs', 'SPEC-001-x.md')
        text = open(p).read().replace('status: draft', 'status: approved')
        open(p, 'w').write(text)                                                # uncommitted, other worktree
        sh(r.dir, 'git', 'switch', '-q', '-c', 'other')
        os.makedirs(r.p(r.work_dir, 'items', 'zz'))
        open(r.p(r.work_dir, 'items', 'zz', 'README.md'), 'w').write('---\ntype: chore\n---\n# Tidy up\n')
        r.commit_all('zz')
        sh(r.dir, 'git', 'switch', '-q', base)
        m = self.status(r)
        inbox = json.loads(subprocess.run(['python3', '-I', ITEM_STATE, '--inbox'], cwd=r.dir, capture_output=True, text=True).stdout)
        key = lambda i: (i['item'], i['branch'], i['phase'], i['state'])
        self.assertEqual([key(i) for i in m['items']], [key(i) for i in inbox['items']])
        rows = self.by(m)
        self.assertEqual((rows['fx']['branch'], rows['fx']['phase']), ('feat', 'execute'))
        self.assertIn(rows['fx']['worktree'], (wt, os.path.realpath(wt)))           # a real worktree is named
        self.assertEqual((rows['zz']['title'], rows['zz']['state'], rows['zz']['worktree']), ('Tidy up', 'waiting-on-human', None))
        self.assertEqual(m['items'][0]['state'], 'waiting-on-human')                    # waiting on you first
        code, text, _ = run(r.dir, '--html', self.html)
        lines = [l for l in text.splitlines() if l.startswith('| zz') or l.startswith('| fx')]
        self.assertTrue(lines[0].startswith('| zz') and '(other branch)' in lines[0] and '▶ you' in lines[0], text)

    def test_cells_follow_the_flow_waivers_and_state(self):
        cfg = {'flows': {'bug': {'waive': {'deploy': 'library'}}}}
        r = Item(self, [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'B', status='draft', deps=['SPEC-001'])], TWO, cfg=cfg)
        r.set_readme_fm({'type': 'bug', 'waivers': {'verify-deployed': 'no deploy'}})
        r.record('intake', type='bug', ask='x', source='y')
        r.record('diagnose', **DIAG)
        r.commit_all('bug item')
        it = self.by(self.status(r))['fx']
        c = it['cells']
        self.assertEqual([c[p] for p in ('intake', 'diagnose', 'spec', 'approve', 'execute', 'finalize', 'deploy', 'verify-deployed')],
                         ['pass', 'pass', 'pass', 'current', 'pending', 'pending', 'waived', 'waived'])
        self.assertEqual([c[p] for p in ('investigate', 'decide', 'review', 'report')], [None] * 4)
        self.assertEqual(it['waived'], {'deploy': 'library', 'verify-deployed': 'no deploy'})
        page = open(self.html).read()
        self.assertIn('title="no deploy"><s>waived</s>', page)
        code, text, _ = run(r.dir, '--html', self.html)
        self.assertIn('- fx deploy: library', text)

    def test_provisional_type_gets_one_dim_label(self):
        # ADR-0007 Q2: flows.json marks refactor and spike provisional; the HTML view says so once.
        r = Item(self, [], [])
        r.no_specs()
        r.set_readme_fm({'type': 'refactor'})
        r.commit_all('refactor item')
        self.status(r)
        page = open(self.html).read()
        self.assertEqual(page.count('<small class="prov">provisional</small>'), 1)
        r.set_readme_fm({'type': 'chore'})
        r.commit_all('chore item')
        self.status(r)
        self.assertNotIn('provisional', open(self.html).read())

    def test_done_dropped_and_error_rows(self):
        r = Item(self, [S('SPEC-001', 'A', status='done')], ONE)
        os.makedirs(r.p(r.item, 'reports'))
        open(r.p(r.item, 'reports', 'validation-d.md'), 'w').write('x\n')
        for slug, readme in (('dd', '---\nstate: dropped\ndropped_reason: not needed\n---\n# D\n'),
                             ('uu', '---\ntype: nonsense\n---\n# U\n')):
            os.makedirs(r.p(r.work_dir, 'items', slug))
            open(r.p(r.work_dir, 'items', slug, 'README.md'), 'w').write(readme)
        r.commit_all('rows')
        sh(r.dir, 'git', 'switch', '-q', '-c', 'broken')
        os.makedirs(r.p('.claude'), exist_ok=True)
        open(r.p('.claude', 'speclane.json'), 'w').write('{nope')
        r.commit_all('broken')
        sh(r.dir, 'git', 'switch', '-q', '-')
        rows = self.by(self.status(r))
        self.assertEqual(set(rows['fx']['cells'][p] for p in ('spec', 'approve', 'execute', 'finalize')), {'pass'})
        self.assertEqual((rows['dd']['state'], rows['dd']['why'], rows['dd']['cells']['spec']), ('dropped', 'not needed', 'dropped'))
        self.assertEqual(rows['uu']['state'], 'error')
        self.assertIn('unknown type', rows['uu']['why'])
        self.assertEqual(set(rows['uu']['cells'].values()), {None})
        self.assertEqual(rows['(broken)']['state'], 'error')
        self.assertIn('not valid JSON', rows['(broken)']['why'])

    def test_legacy_only_repo_shows_four_phase_columns(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE)
        code, text, _ = run(r.dir, '--html', self.html)
        header = next(l for l in text.splitlines() if l.startswith('| Item'))
        self.assertEqual(header, '| Item | Branch | spec | approve | execute | final | State | What to do |')


class LeadRows(Base):
    def test_an_item_carrying_lead_renders(self):
        # ADR-0006 SPEC-003: reconcile adds `lead` (and `actor` on lead-owned phases); the view takes them in its stride.
        r = lead_item(self)
        it = self.by(self.status(r))['fx']
        self.assertEqual((it['phase'], it['state'], it['why']), ('spec', 'active', 'lead: run lead-check, then init --lead'))
        self.assertEqual(it['cells']['spec'], 'current')
        code, text, _ = run(r.dir, '--html', self.html, 'fx')
        self.assertEqual(code, 0, text)
        self.assertIn('lead: run lead-check, then init --lead', open(self.html).read())


class ItemMode(Base):
    def test_lanes_and_specs_of_one_item(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B', status='blocked', deps=['SPEC-001'],
                                                               reason='flaky fixture')], TWO)
        code, text, _ = run(r.dir, '--html', self.html, r.item)              # a path works like a slug
        self.assertEqual(code, 0, text)
        self.assertIn('## Status: fx (FX)', text)
        self.assertIn('| A | default | — | SPEC-001 | SPEC-001 title | done |', text)
        self.assertIn('| B | sonnet | A | SPEC-002 | SPEC-002 title | blocked | flaky fixture |', text)
        page = open(self.html).read()
        self.assertIn('<td class="spec done">done</td>', page)
        self.assertIn('<td class="spec blocked">blocked</td>', page)

    def test_deferred_spec_has_its_class_and_reason(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'B')], TWO)
        defer(r, 'SPEC-002', reason='"outbox not built"')
        code, text, _ = run(r.dir, '--html', self.html, 'fx')
        self.assertEqual(code, 0, text)
        self.assertIn('| B | sonnet | A | SPEC-002 | SPEC-002 title | deferred | deferred: outbox not built |', text)
        page = open(self.html).read()
        self.assertIn('<td class="spec deferred">deferred</td><td>deferred: outbox not built</td>', page)
        self.assertIn('.spec.deferred{', page)

    def test_unknown_item_is_an_error(self):
        r = Item(self, [], [])
        code, out, _ = run(r.dir, '--html', self.html, 'nope')
        self.assertEqual(code, 1)
        self.assertIn("no item 'nope'", json.loads(out)['errors'][0])


class Safety(Base):
    def test_everything_from_the_repo_is_escaped(self):
        r = Item(self, [S('SPEC-001', 'A', status='draft')], ONE, slug='<script>alert(1)<')
        readme = r.p(r.item, 'README.md')
        body = open(readme).read().split('\n', 1)[1]
        open(readme, 'w').write('---\ntype: feature\nwaivers:\n  decide: \'' + EVIL + '\'\n---\n# ' + EVIL + '\n' + body)
        r.commit_all('evil')
        sh(r.dir, 'git', 'branch', '-m', 'b<i>&"x|y')
        m = self.status(r)
        it = m['items'][0]
        self.assertEqual(it['waived']['decide'], EVIL)                           # the fixture round-trips
        self.assertEqual(it['title'], EVIL)
        page = open(self.html).read()
        for bad in ('<script', '<i>', '<link', 'src=', 'http', '"q"'):
            self.assertNotIn(bad, page)
        self.assertIn('&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot; | x', page)
        self.assertIn('b&lt;i&gt;&amp;&quot;x|y', page)
        code, text, _ = run(r.dir, '--html', self.html)
        lines = text.splitlines()
        cols = lambda l: len(re.split(r'(?<!\\)\|', l))
        row = next(l for l in lines if l.startswith('| <script'))
        self.assertEqual(cols(row), cols(next(l for l in lines if l.startswith('| Item'))))   # no extra columns

    def snapshot(self, r):
        h = hashlib.sha256()
        for base, dirs, files in sorted(os.walk(r.dir)):
            dirs[:] = sorted(d for d in dirs if d != '.git')
            for f in sorted(files):
                p = os.path.join(base, f)
                h.update(p.encode() + open(p, 'rb').read())
        g = lambda *a: sh(r.dir, 'git', *a)
        return h.hexdigest(), g('rev-parse', 'HEAD'), g('for-each-ref', 'refs/heads'), g('worktree', 'list', '--porcelain'), g('status', '--porcelain')

    def test_working_tree_unchanged_and_html_only_where_asked(self):
        r = Item(self, [S('SPEC-001', 'A', status='approved')], ONE)
        sh(r.dir, 'git', 'branch', 'other')
        open(r.p('loose.txt'), 'w').write('untracked\n')
        before = self.snapshot(r)
        run(r.dir, '--html', self.html)
        run(r.dir, '--html', self.html, 'fx')
        self.assertEqual(self.snapshot(r), before)
        self.assertEqual(os.listdir(self.out), ['status.html'])

    def test_default_path_is_in_tmpdir_and_replaces_a_symlink(self):
        r = Item(self, [], [])
        target = os.path.join(self.out, 'victim.txt')
        open(target, 'w').write('keep\n')
        os.symlink(target, os.path.join(self.out, 'speclane-status.html'))
        code, out, _ = run(r.dir, env=dict(os.environ, TMPDIR=self.out))
        self.assertEqual(code, 0, out)
        self.assertIn(f'HTML: {os.path.join(self.out, "speclane-status.html")}', out)
        self.assertEqual(open(target).read(), 'keep\n')                           # not written through
        self.assertFalse(os.path.islink(os.path.join(self.out, 'speclane-status.html')))


if __name__ == '__main__':
    unittest.main()
