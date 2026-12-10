"""Scratch-repo tests for scripts/item_status.py, the status view (plan phase 5, design §6.2).

Run: python3 -m unittest discover -s tests/scripts   (or tests/run.sh)
"""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # run by path, not only via discover
from test_scripts import ROOT, S, defer, sh
from test_item_state import DIAG, ONE, TWO, Item, lead_item
from test_item_timeline import TL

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


# ======================================================================= item-pipeline-view SPEC-003: timeline
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import item_status  # noqa: E402

T0 = 1_800_000_000


def tl_phase(phase, state, duration=None, actor='agent', estimate=False, wait=None, start=T0):
    has = state in ('done', 'current')
    return dict(phase=phase, actor=actor, state=state, start=start if has else None,
                end=start + duration if has and duration is not None else None, duration=duration if has else None,
                agent=None, wait=wait, commit=None, runs=0, estimate=estimate)


def in_process(r, *args):
    """item_status.main() in this process (so item_state can be patched); -> (exit code, stdout)."""
    out, cwd = io.StringIO(), os.getcwd()
    os.chdir(r.dir)
    try:
        with contextlib.redirect_stdout(out):
            code = item_status.main(list(args))
    finally:
        os.chdir(cwd)
    return code, out.getvalue()


def timeline_block(text):
    lines = text.splitlines()
    i = lines.index('### Timeline')
    j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith('HTML: ')), len(lines))
    return lines[i:j], lines[:i] + lines[j:]


class Timeline(Base):
    def test_markdown_block_in_flow_order(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=T0)      # spec done, approve current
        code, text, _ = run(r.dir, '--html', self.html, 'fx')
        self.assertEqual(code, 0, text)
        block, _ = timeline_block(text)
        rows = [l for l in block if l.startswith('- ')]
        self.assertEqual([re.match(r'^- \S \S+', l).group(0) for l in rows], ['- ✓ spec', '- ▶ approve', '- · execute', '- · finalize'])
        self.assertEqual(rows[2:], ['- · execute', '- · finalize'])                  # pending: no times
        self.assertRegex(rows[0], r'^- ✓ spec · \d\d-\d\d \d\d:\d\d → \d\d:\d\d · 0m · you: 0m$')
        self.assertRegex(rows[1], r' → .* · ≈\S+ · you: ≈\S+')                  # current: ends now, an estimate
        self.assertTrue(any(l.startswith('Total: ') for l in block), block)
        self.assertIn('≈', item_status.LEGEND)
        self.assertLess(text.index('| A | default'), text.index('### Timeline'))      # after the lanes table
        self.assertIn('<h2>Timeline</h2><div class="strip">', open(self.html).read())

    def test_agent_phase_without_runs_says_you_unknown(self):
        lines = item_status.timeline_lines(dict(now=None, phases=[tl_phase('execute', 'done', 600)]))
        self.assertEqual(lines[-1], f'- ✓ execute · {item_status.clock(T0)} → {item_status.clock(T0 + 600, T0)} · 10m · you: ≈')

    def test_times_come_from_the_winning_branch(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=T0)
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'feat')
        r.status_at(T0 + 7 * 3600 + 17 * 60, 'approved', 'SPEC-001', msg='chore(items): fx approve')
        sh(r.dir, 'git', 'switch', '-q', base)                       # HEAD's copy still waits for approval
        m = self.status(r, 'fx')
        it = m['items'][0]
        self.assertEqual(it['branch'], 'feat')
        ap = {p['phase']: p for p in it['timeline']['phases']}['approve']
        self.assertEqual((ap['state'], ap['end']), ('done', T0 + 7 * 3600 + 17 * 60))
        code, text, _ = run(r.dir, '--html', self.html, 'fx')
        row = next(l for l in timeline_block(text)[0] if l.startswith('- ✓ approve'))
        self.assertIn(f'→ {item_status.clock(T0 + 7 * 3600 + 17 * 60, T0)} · 7h17m', row)

    def test_timeline_error_changes_nothing_else(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=T0)
        code, good = in_process(r, '--html', self.html, 'fx')
        self.assertEqual(code, 0)
        real = item_status.st.timeline
        item_status.st.timeline = lambda *a: {'error': EVIL}
        try:
            code, bad = in_process(r, '--html', self.html, 'fx')
            page = open(self.html).read()
            hcode, header = in_process(r, 'fx', '--pipeline-header')
        finally:
            item_status.st.timeline = real
        self.assertEqual(code, 0)
        bblock, brest = timeline_block(bad)
        self.assertEqual(bblock, ['### Timeline', '', 'timeline unavailable: ' + item_status.md(EVIL), ''])
        self.assertEqual(brest, timeline_block(good)[1])
        self.assertIn('class="tl tl-unavailable" style="width:100%">timeline unavailable: '
                      '&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot; | x</div>', page)
        self.assertNotIn('<script', page)
        self.assertEqual((hcode, header), (0, '\n'))                # an empty line

    def test_strip_cells_classes_and_widths(self):
        cases = {
            'zero': [tl_phase('spec', 'done', 0), tl_phase('approve', 'done', 0), tl_phase('execute', 'current', 0)],
            'null': [tl_phase('spec', 'done', None, estimate=True), tl_phase('approve', 'waived'), tl_phase('execute', 'pending'),
                     tl_phase('finalize', 'dropped')],
            'estimates': [tl_phase('plan', 'done', 3600, estimate=True), tl_phase('spec', 'done', 60, estimate=True),
                          tl_phase('approve', 'current', 7200, estimate=True), tl_phase('execute', 'pending')],
        }
        for name, phases in cases.items():
            page = item_status.strip_html(dict(now=None, phases=phases))
            cells = re.findall(r'<div class="tl ([^"]+)" style="width:(\d+)%"', page)
            self.assertEqual(len(cells), len(phases), name)
            self.assertTrue(all(c in item_status.TIMELINE_CLASS.values() for c, _ in cells), name)
            widths = [int(w) for _, w in cells]
            self.assertLessEqual(sum(widths), 100, name)
            for p, w in zip(phases, widths):
                self.assertGreaterEqual(w, item_status.STRIP_MIN, name)
                if not p['duration']:
                    self.assertEqual(w, item_status.STRIP_MIN, name)
        widths = item_status.strip_widths(cases['estimates'])
        self.assertGreater(widths[2], widths[0])
        self.assertGreater(widths[0], widths[1])
        self.assertIn('≈1h00m', item_status.strip_html(dict(now=None, phases=cases['estimates'])))
        evil = [dict(tl_phase('spec', 'done', 60), phase=EVIL, state=EVIL)]
        page = item_status.strip_html(dict(now=None, phases=evil))
        self.assertNotIn('<script', page)
        self.assertIn(f'class="tl {item_status.TIMELINE_CLASS["pending"]}"', page)   # unknown state: a fixed class

    def test_durations(self):
        self.assertEqual([item_status.dur(s) for s in (0, 59, 25 * 60, 3600 + 15 * 60, 86400 * 2 + 3 * 3600)],
                         ['0m', '0m', '25m', '1h15m', '2d3h'])


class PipelineHeader(Base):
    def test_three_phases(self):
        tl = dict(now=None, phases=[tl_phase('spec', 'done', 25 * 60), tl_phase('approve', 'done', 14 * 60, actor='human'),
                                    tl_phase('execute', 'current', 60)])
        self.assertEqual(item_status.header_line(tl), '✓ spec 25m · ✓ approve 14m (you) · ▶ execute')

    def test_nine_phases_drop_durations_before_cutting(self):
        flow = ['intake', 'decide', 'review', 'spec', 'approve', 'execute', 'finalize', 'deploy', 'verify-deployed']
        phases = [tl_phase(p, 'done', 2 * 86400 + 3 * 3600, actor='human') for p in flow[:5]]
        phases += [tl_phase('execute', 'current', 60)] + [tl_phase(p, 'pending') for p in flow[6:]]
        line = item_status.header_line(dict(now=None, phases=phases))
        full = '✓ intake · ✓ decide · ✓ review · ✓ spec · ✓ approve · ▶ execute · · final · · deploy · · verify'
        self.assertEqual(line, full[:79] + '…')                  # durations dropped first, then cut
        self.assertEqual(len(line), 80)
        self.assertNotRegex(line, r'\d')
        six = [tl_phase(p, 'done', 2 * 86400 + 3 * 3600, actor='human') for p in flow[:5]] + [tl_phase('execute', 'current', 60)]
        self.assertEqual(item_status.header_line(dict(now=None, phases=six)),
                         '✓ intake · ✓ decide · ✓ review · ✓ spec · ✓ approve · ▶ execute')   # fits once durations go

    def test_cli_prints_one_line_only(self):
        r = TL(self, [S('SPEC-001', 'A', status='draft')], ONE, drafts_at=T0)
        before = os.listdir(self.out)
        code, out, err = run(r.dir, 'fx', '--pipeline-header', '--html', self.html)
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(out.count('\n'), 1)
        self.assertTrue(out.startswith('✓ spec 0m (you) · ▶ approve · · execute · · final'), out)
        self.assertLessEqual(len(out.rstrip('\n')), 80)
        self.assertEqual(os.listdir(self.out), before)                     # no HTML in header mode
        code, out, err = run(r.dir, '--pipeline-header')                   # needs an item
        self.assertEqual(code, 1)
        code, out, _ = run(r.dir, '--html', self.html)                      # the no-item form is unchanged
        self.assertEqual(code, 0)
        self.assertNotIn('Timeline', out)



# ======================================================================= item-pipeline-view SPEC-004: live lane progress
THREE = [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', [])]


class LiveProgress(Base):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.mkdtemp(prefix='speclane-tmpdir-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.env = dict(os.environ, TMPDIR=self.tmp)

    def item(self, cfg=None):
        return Item(self, [S('SPEC-001', 'A'), S('SPEC-002', 'A', deps=['SPEC-001']), S('SPEC-003', 'A', deps=['SPEC-002'])], THREE,
                    cfg=cfg)

    def marker(self, text):
        os.makedirs(os.path.join(self.tmp, 'speclane-run'), exist_ok=True)
        open(os.path.join(self.tmp, 'speclane-run', 'fx.json'), 'w').write(text)

    def view(self, r):
        code, out, err = run(r.dir, '--html', self.html, 'fx', env=self.env)
        self.assertEqual(code, 0, out + err)
        rows = {l.split(' | ')[3]: l for l in out.splitlines() if l.startswith('| A | ')}
        return out, {sid: l.rstrip(' |').rsplit(' | ', 1)[1] if not l.endswith('|  |') else '' for sid, l in rows.items()}

    def state(self, r):
        g = lambda *a: sh(r.dir, 'git', *a)
        return g('status', '--porcelain'), g('for-each-ref'), g('rev-parse', 'HEAD')

    def test_committed_in_progress_left_and_run_line(self):
        r = self.item()
        r.commit_spec('SPEC-001')
        t = int(sh(r.dir, 'git', 'log', '-1', '--format=%at').strip())
        self.marker(json.dumps({'started': int(time.time()) - 1860, 'lanes': ['A']}))
        before = self.state(r)
        out, prog = self.view(r)
        self.assertRegex(prog['SPEC-001'], r'^committed \d\d:\d\d \(\d+m ago\)$')
        self.assertIn(time.strftime('%H:%M', time.localtime(t)), prog['SPEC-001'])
        self.assertEqual((prog['SPEC-002'], prog['SPEC-003']), ('in progress', 'left'))
        self.assertIn('\nexecute running 31m · lane A 1/3 · next SPEC-002\n', out)
        self.assertLess(out.index('execute running'), out.index('| Lane |'))
        self.assertIn('| Note | Progress |', out)
        page = open(self.html).read()
        self.assertIn('<p class="run">execute running 31m · lane A 1/3 · next SPEC-002</p>', page)
        self.assertIn('<td>in progress</td>', page)
        self.assertEqual(self.state(r), before)

    def test_wave_mode_trailer_on_the_lane_branch(self):
        r = self.item(cfg={'maxParallelLanes': 2})
        base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
        sh(r.dir, 'git', 'switch', '-q', '-c', 'speclane/fx/A')
        r.commit_spec('SPEC-001')
        sh(r.dir, 'git', 'switch', '-q', base)
        self.marker(json.dumps({'started': int(time.time()) - 60, 'lanes': ['A']}))
        before = self.state(r)
        out, prog = self.view(r)
        self.assertTrue(prog['SPEC-001'].startswith('committed '), prog)
        self.assertEqual(prog['SPEC-002'], 'in progress')
        self.assertIn('lane A 1/3 · next SPEC-002', out)
        self.assertEqual(self.state(r), before)

    def test_no_marker(self):
        r = self.item()
        r.commit_spec('SPEC-001')
        before = self.state(r)
        out, prog = self.view(r)
        self.assertNotIn('execute running', out)
        self.assertNotIn('in progress', out)
        self.assertEqual((prog['SPEC-002'], prog['SPEC-003']), ('left', 'left'))
        self.assertEqual(self.state(r), before)

    def test_stale_marker(self):
        r = self.item()
        self.marker(json.dumps({'started': int(time.time()) - 7 * 3600 - 60, 'lanes': ['A']}))
        before = self.state(r)
        out, _ = self.view(r)
        self.assertIn('\na run may still be active (marker 7h old)\n', out)
        self.assertNotIn('execute running', out)
        self.assertEqual(self.state(r), before)

    def test_invalid_marker_is_ignored(self):
        r = self.item()
        for text in ('{nope', '[]', '{"started": "x", "lanes": ["A"]}'):
            self.marker(text)
            before = self.state(r)
            out, prog = self.view(r)
            self.assertNotIn('execute running', out)
            self.assertNotIn('may still be active', out)
            self.assertNotIn('in progress', out)
            self.assertEqual(self.state(r), before)

    def test_done_and_blocked_specs_show_no_progress(self):
        r = Item(self, [S('SPEC-001', 'A', status='done'), S('SPEC-002', 'A', status='blocked', deps=['SPEC-001'], reason='x'),
                        S('SPEC-003', 'A', deps=['SPEC-002'])], THREE)
        self.marker(json.dumps({'started': int(time.time()) - 60, 'lanes': ['A']}))
        out, prog = self.view(r)
        self.assertEqual((prog['SPEC-001'], prog['SPEC-002']), ('', ''))
        self.assertEqual(prog['SPEC-003'], 'in progress')


if __name__ == '__main__':
    unittest.main()
