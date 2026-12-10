"""Scratch-repo tests for the Python scripts embedded in the speclane skills.

Ports the v5 bootstrap checks (SPEC-002 lane check, SPEC-005 state script, SPEC-006 §8 converge
script, SPEC-007 finalize gate, SPEC-011 results script / bookkeeping / single-spec mode) and the
post-merge follow-ups (untestable, README status sync), plus speclane's config handling.

Every script is extracted from the SKILL.md it ships in, so the tests run exactly what the skill runs.
Run: python3 -m unittest discover -s tests/scripts -v   (or tests/run.sh)
"""
import atexit
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))


def heredocs(skill, tag='PYEOF'):
    t = open(os.path.join(ROOT, 'skills', skill, 'SKILL.md')).read()
    return re.findall(r"<<'" + tag + r"'\n(.*?)\n" + tag, t, re.S)


EXEC = heredocs('execute')
STATE, RESULTS, SINGLE, CONVERGE = EXEC
(GATE,) = heredocs('finalize')
(LANECHECK,) = heredocs('init', 'EOF')
EXEC_MD = open(os.path.join(ROOT, 'skills', 'execute', 'SKILL.md')).read()
BOOKKEEPING = re.search(r'```bash\n(git add -- "\{workDir\}/items/\{item\}"\n.*?)\n```', EXEC_MD, re.S).group(1)


def sh(cwd, *a, check=True):
    a = list(a)
    if a[:1] == ['git']:  # no system config, no auto gc or maintenance in scratch repos
        a[1:1] = ['-c', 'gc.auto=0', '-c', 'maintenance.auto=false']
    r = subprocess.run(a, cwd=cwd, capture_output=True, text=True, env=dict(os.environ, GIT_CONFIG_NOSYSTEM='1'))
    if check and r.returncode:
        raise AssertionError(f'{a} failed: {r.stderr}')
    return r.stdout


SPEC = """---
id: {id}
title: {id} title
priority: P0
lane: {lane}
depends_on: [{deps}]
status: {status}
commits: [{commits}]
converge: {converge}
rounds: {rounds}
blocked_reason: {reason}
agents:
  review: {review}
---

## Context

ctx

## Files

| Action | Path | Purpose |
|--------|------|---------|
{files}

## Acceptance
- [ ] thing
{extra}"""


class Repo:
    """A scratch git repo with one work item. lanes: [(name, [ids], worker, [dep lanes])]."""

    def __init__(self, tc, specs, lanes, slug='fx', work_dir='.claude/work', cfg=None, issue=None):
        self.dir = tempfile.mkdtemp(prefix='speclane-test-')
        tc.addCleanup(shutil.rmtree, self.dir, True)
        self.slug, self.work_dir = slug, work_dir
        self.item = f'{work_dir}/items/{slug}'
        sh(self.dir, 'git', 'init', '-q')
        sh(self.dir, 'git', 'config', 'user.email', 't@t')
        sh(self.dir, 'git', 'config', 'user.name', 't')
        sh(self.dir, 'git', 'config', 'commit.gpgsign', 'false')
        sh(self.dir, 'git', 'config', 'rebase.updateRefs', 'false')  # a global `true` would move other branches in rebase tests
        os.makedirs(self.p(self.item, 'specs'))
        if cfg is not None:
            os.makedirs(self.p('.claude'), exist_ok=True)
            open(self.p('.claude', 'speclane.json'), 'w').write(cfg if isinstance(cfg, str) else json.dumps(cfg))
        rows = '\n'.join(f'| {n} | {", ".join(ids)} | {w} | {", ".join(d) or "—"} |' for n, ids, w, d in lanes)
        srows = '\n'.join(f'| [{s["id"]}](specs/{s["id"]}-x.md) | t | {s["lane"]} | — | {s.get("readme_status", s.get("status", "approved"))} |' for s in specs)
        open(self.p(self.item, 'README.md'), 'w').write(
            f'# FX\n\n> **Issue**: {issue or "none filed"}\n\n## Lanes\n\n| Lane | Specs (in order) | Worker | Depends on lanes |\n'
            f'|------|------------------|--------|------------------|\n{rows}\n\n## Specifications\n\n'
            f'| ID | Title | Lane | Depends on | Status |\n|----|-------|------|------------|--------|\n{srows}\n\n---\n\n## Reports\n')
        for s in specs:
            self.write_spec(s)
        sh(self.dir, 'git', 'add', '-A')
        sh(self.dir, 'git', 'commit', '-qm', 'init')

    def write_spec(self, s):
        files = s.get('files', [f'out/{s["id"]}.txt'])
        text = SPEC.format(id=s['id'], lane=s['lane'], deps=', '.join(s.get('deps', [])), status=s.get('status', 'approved'),
                           commits=', '.join(s.get('commits', [])), converge=s.get('converge', 'null'), rounds=s.get('rounds', 0),
                           reason=s.get('reason', 'null'), review=s.get('review', 'general-purpose'),
                           files='\n'.join(f'| CREATE | `{f}` | x |' for f in files), extra=s.get('extra', ''))
        if s.get('v4'):
            text = re.sub(r'^(status|lane):.*\n', '', text, flags=re.M)
        open(self.p(self.item, 'specs', f'{s["id"]}-x.md'), 'w').write(text)

    def p(self, *a):
        return os.path.join(self.dir, *a)

    def spec_text(self, sid):
        return open(self.p(self.item, 'specs', f'{sid}-x.md')).read()

    def fm(self, sid, k):
        m = re.search(r'^' + k + r':[ \t]*(.*)$', self.spec_text(sid), re.M)
        return m.group(1).strip() if m else None

    def set_fm(self, sid, k, v):
        p = self.p(self.item, 'specs', f'{sid}-x.md')
        text = open(p).read()
        open(p, 'w').write(re.sub(r'^' + k + r':.*$', f'{k}: {v}', text, count=1, flags=re.M))

    def commit_spec(self, sid, path=None, content=None, trailer=True, body=None):
        path = path or f'out/{sid}.txt'
        os.makedirs(os.path.dirname(self.p(path)) or self.dir, exist_ok=True)
        open(self.p(path), 'a').write(content or sid + '\n')
        sh(self.dir, 'git', 'add', '--', path)
        msg = body or f'feat: {sid}\n\nwork\n\n' + (f'Spec: {self.slug}/{sid}\n' if trailer else '')
        sh(self.dir, 'git', 'commit', '-qm', msg)
        return sh(self.dir, 'git', 'rev-parse', 'HEAD').strip()

    def commit_all(self, msg='chore: update'):
        sh(self.dir, 'git', 'add', '-A')
        sh(self.dir, 'git', 'commit', '-qm', msg)

    def run(self, script, *args):
        r = subprocess.run(['python3', '-I', '-', *args], input=script, cwd=self.dir, capture_output=True, text=True)
        try:
            out = json.loads(r.stdout)
        except ValueError:
            raise AssertionError(f'non-JSON output (exit {r.returncode}): {r.stdout}\n{r.stderr}')
        return r.returncode, out

    def head(self):
        return sh(self.dir, 'git', 'rev-parse', 'HEAD').strip()

    def digest(self):
        h = hashlib.md5()
        for root, _, fs in sorted(os.walk(self.p(self.item))):
            for f in sorted(fs):
                h.update(open(os.path.join(root, f), 'rb').read())
        return h.hexdigest()


class _Template(unittest.TestCase):
    """Stands in for the test case while a cached fixture is built: assertions work, cleanups run at exit.

    No test methods (and no runTest), so discovery finds nothing here; TestCase() still constructs.
    """

    def addCleanup(self, f, *a, **kw):
        atexit.register(f, *a, **kw)


_TEMPLATES = {}


def cached(tc, build, *key):
    """build(tc) -> Repo, run once per process for (build, key); each call gets its own copy of the repo.

    The copy is a `shutil.copytree` of the built scratch repo into a fresh tempdir, .git included, so it has
    the same commits, index and work tree. Use it only for fixtures whose build doesn't depend on the test.
    """
    k = (build.__module__, build.__qualname__, repr(key))
    if k not in _TEMPLATES:
        _TEMPLATES[k] = build(_Template())
    t = _TEMPLATES[k]
    r = copy.copy(t)
    r.dir = tempfile.mkdtemp(prefix='speclane-test-')
    tc.addCleanup(shutil.rmtree, r.dir, True)
    shutil.copytree(t.dir, r.dir, symlinks=True, dirs_exist_ok=True)
    return r


def S(id, lane, **kw):
    return dict(id=id, lane=lane, **kw)


# ======================================================================= SPEC-002: init lane check
class LaneCheck(unittest.TestCase):
    def check(self, specs, lanes):
        r = Repo(self, specs, lanes)
        return subprocess.run(['python3', '-I', '-', r.p(r.item)], input=LANECHECK, capture_output=True, text=True).stdout.strip()

    def test_acyclic_ok(self):
        out = self.check([S('SPEC-001', 'A'), S('SPEC-002', 'A', deps=['SPEC-001']), S('SPEC-003', 'B', deps=['SPEC-002'])],
                         [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', ['A'])])
        self.assertEqual(out, 'acyclic OK')

    def test_rule3_mid_lane(self):
        out = self.check([S('SPEC-001', 'A'), S('SPEC-002', 'A'), S('SPEC-003', 'B', deps=['SPEC-001'])],
                         [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', ['A'])])
        self.assertIn('rule 3: SPEC-003 depends on mid-lane SPEC-001', out)
        self.assertTrue(out.endswith('FAIL'))

    def test_cycle(self):
        out = self.check([S('SPEC-001', 'C', deps=['SPEC-002']), S('SPEC-002', 'D', deps=['SPEC-001'])],
                         [('C', ['SPEC-001'], 'default', ['D']), ('D', ['SPEC-002'], 'default', ['C'])])
        self.assertTrue(out.endswith('cycle FAIL'), out)


# ======================================================================= SPEC-005: state script (§1–§4)
TWO_LANES = [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', []), ('B', ['SPEC-004'], 'sonnet', [])]


class StateScript(unittest.TestCase):
    def test_preflight_v4_spec(self):
        r = Repo(self, [S('SPEC-001', 'A', v4=True)], [('A', ['SPEC-001'], 'default', [])])
        h = r.head()
        code, out = r.run(STATE, r.item, '/skill')
        self.assertEqual(code, 1)
        self.assertIn('SPEC-001: no status:/lane: in frontmatter. Start from skills/init/spec-template.md, or see speclane docs/upgrading-v4.md for specs in an older format', out['errors'])
        self.assertEqual(r.head(), h)

    def test_preflight_cycle_and_rule3(self):
        specs = [S('SPEC-001', 'A'), S('SPEC-002', 'A'), S('SPEC-003', 'C', deps=['SPEC-001', 'SPEC-004']), S('SPEC-004', 'D', deps=['SPEC-003'])]
        r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', ['A', 'D']), ('D', ['SPEC-004'], 'default', ['C'])])
        code, out = r.run(STATE, r.item, '/skill')
        self.assertEqual(code, 1)
        errs = '\n'.join(out['errors'])
        self.assertIn('rule 3: SPEC-003 (lane C) depends on SPEC-001, which is mid-lane in A', errs)
        self.assertIn('rule 4: lane cycle C -> D -> C', errs)

    def test_preflight_unknown_status(self):
        r = Repo(self, [S('SPEC-001', 'A', status='wip')], [('A', ['SPEC-001'], 'opus', [])])
        code, out = r.run(STATE, r.item, '/skill')
        # spec-level errors stop pre-flight before the lane rules run (as in v5)
        self.assertEqual((code, out['errors']), (1, ["SPEC-001: unknown status 'wip'"]))

    def test_preflight_bad_worker(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'opus', [])])
        code, out = r.run(STATE, r.item, '/skill')
        self.assertEqual((code, out['errors']), (1, ["lane A: worker must be default or sonnet, got 'opus'"]))

    def test_reconcile_approved_with_trailer_becomes_committed_never_done(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'A', deps=['SPEC-001'])], [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        sha = r.commit_spec('SPEC-001')
        code, out = r.run(STATE, r.item, '/skill', '--write')
        self.assertEqual(code, 0)
        self.assertEqual(out['changes'], ['SPEC-001: commits +1, approved -> committed'])
        self.assertEqual(r.fm('SPEC-001', 'status'), 'committed')
        self.assertEqual(r.fm('SPEC-001', 'commits'), f'[{sha}]')
        self.assertEqual(out['input']['lanes'][0]['specs'][0]['status'], 'committed')
        self.assertEqual(out['order'], ['A: SPEC-001 -> SPEC-002'])

    def test_write_keeps_the_leads_approved_by_line(self):
        # ADR-0006 SPEC-005: approve --lead writes approved_by after status:; --write must keep it.
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        p = r.p(r.item, 'specs', 'SPEC-001-x.md')
        text = open(p).read()
        open(p, 'w').write(text.replace('status: approved\n', 'status: approved\napproved_by: lead\n', 1))
        r.commit_all('lead approval')
        r.commit_spec('SPEC-001')
        code, out = r.run(STATE, r.item, '/skill', '--write')
        self.assertEqual(code, 0, out)
        self.assertEqual(r.fm('SPEC-001', 'status'), 'committed')
        self.assertEqual(r.fm('SPEC-001', 'approved_by'), 'lead')

    def test_write_twice_is_forward_only_and_blocked_stays_blocked(self):
        specs = [S('SPEC-001', 'A', status='blocked', reason='"x"'), S('SPEC-002', 'A'), S('SPEC-003', 'A'), S('SPEC-004', 'B')]
        r = Repo(self, specs, TWO_LANES)
        r.commit_spec('SPEC-001')
        r.commit_spec('SPEC-004')
        _, o1 = r.run(STATE, r.item, '/skill', '--write')
        self.assertEqual(r.fm('SPEC-001', 'status'), 'blocked')
        self.assertIn('SPEC-001: commits +1', o1['changes'])
        r.commit_all()
        before = r.digest()
        _, o2 = r.run(STATE, r.item, '/skill', '--write')
        self.assertEqual(o2['changes'], [])
        self.assertEqual(r.digest(), before)

    def test_guard_dirty_files_exit2_writes_nothing(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'A')], [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        r.commit_spec('SPEC-001')
        os.makedirs(r.p('out'), exist_ok=True)
        open(r.p('out/SPEC-002.txt'), 'w').write('half')
        before = r.digest()
        code, out = r.run(STATE, r.item, '/skill', '--write')
        self.assertEqual(code, 2)
        self.assertEqual(out['dirty'], [{'spec': 'SPEC-002', 'paths': ['out/SPEC-002.txt']}])
        self.assertNotIn('written', out)
        self.assertEqual(r.digest(), before)
        self.assertIn('git restore --source=HEAD --staged --worktree -- <paths>', EXEC_MD)
        self.assertIn('Never set work aside with the stash stack', EXEC_MD)

    def test_dry_run_changes_nothing(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        r.commit_spec('SPEC-001')
        h, d = r.head(), r.digest()
        code, out = r.run(STATE, r.item, '/skill')
        self.assertEqual(code, 0)
        self.assertEqual((r.head(), r.digest()), (h, d))
        self.assertEqual(out['changes'], ['SPEC-001: commits +1, approved -> committed'])

    def test_held_behind_blocked_then_unblock(self):
        specs = [S('SPEC-001', 'A', status='blocked', reason='"tests"'), S('SPEC-002', 'A', status='committed'),
                 S('SPEC-003', 'A', status='skipped'), S('SPEC-004', 'B', status='draft')]
        r = Repo(self, specs, TWO_LANES)
        r.commit_spec('SPEC-001')
        sha2 = r.commit_spec('SPEC-002')
        r.set_fm('SPEC-002', 'commits', f'[{sha2}]')
        r.commit_all()
        code, out = r.run(STATE, r.item, '/skill', '--write')
        self.assertEqual(code, 0)
        self.assertEqual(sorted(out['held']), ['SPEC-002', 'SPEC-003'])
        self.assertEqual(out['awaiting'], ['SPEC-004'])
        self.assertEqual(out['input']['lanes'], [])
        r.commit_all()
        # unblock: approved, rounds 0, reason cleared
        r.set_fm('SPEC-001', 'status', 'approved'); r.set_fm('SPEC-001', 'blocked_reason', 'null')
        r.commit_all()
        _, out = r.run(STATE, r.item, '/skill', '--write')
        self.assertIn('SPEC-001: has commits, approved -> committed', out['changes'])
        self.assertIn('SPEC-003: skipped -> approved (no longer held)', out['changes'])
        lane = out['input']['lanes'][0]
        self.assertEqual([(s['specId'], s['status']) for s in lane['specs']],
                         [('SPEC-001', 'committed'), ('SPEC-002', 'committed'), ('SPEC-003', 'approved')])

    def test_decoy_spec_line_outside_trailer_is_ignored(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        r.commit_spec('SPEC-001', body='docs: mention\n\nSpec: fx/SPEC-001 is mentioned here\n\nmore text after it\n')
        r.commit_spec('SPEC-001', body='feat: other item\n\nx\n\nSpec: fx-other/SPEC-001\n')
        _, out = r.run(STATE, r.item, '/skill')
        self.assertEqual(out['changes'], [])

    def test_settings_embedded_from_config(self):
        cfg = {'workDir': 'docs/work', 'commands': {'test': 'pnpm test {files}', 'codegen': {'run': 'gen', 'when': 'schema'}},
               'derivedFiles': ['src/gen/**'], 'contextFiles': ['AGENTS.md'], 'mcpTools': ['mcp__x__y'], 'highRisk': ['src/core/'],
               'graderModel': 'claude-opus-5-5'}
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])], work_dir='docs/work', cfg=cfg)
        code, out = r.run(STATE, r.item, '/plug/skills/execute')
        self.assertEqual(code, 0)
        st = out['input']['settings']
        self.assertEqual(st, {'workDir': 'docs/work', 'contractFile': '/plug/skills/execute/SKILL.md', 'commands': cfg['commands'],
                              'derivedFiles': ['src/gen/**'], 'contextFiles': ['AGENTS.md'], 'mcpTools': ['mcp__x__y'], 'graderModel': 'claude-opus-5-5'})
        self.assertEqual(out['input']['lanes'][0]['specs'][0]['specPath'], 'docs/work/items/fx/specs/SPEC-001-x.md')

    def test_input_specs_carry_title(self):  # the workflow names each lane's progress group from these
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        _, out = r.run(STATE, r.item, '/s')
        self.assertEqual(out['input']['lanes'][0]['specs'][0]['title'], 'SPEC-001 title')
        code, single = r.run(SINGLE, r.item, 'SPEC-001', '/s')
        self.assertEqual(code, 0, single)
        self.assertEqual(single['lanes'][0]['specs'][0]['title'], 'SPEC-001 title')
        r.set_fm('SPEC-001', 'title', '"Rename \\"lane\\" helper"')  # escaped quotes are unescaped
        _, out = r.run(STATE, r.item, '/s')
        self.assertEqual(out['input']['lanes'][0]['specs'][0]['title'], 'Rename "lane" helper')
        _, single = r.run(SINGLE, r.item, 'SPEC-001', '/s')
        self.assertEqual(single['lanes'][0]['specs'][0]['title'], 'Rename "lane" helper')

    def test_settings_defaults_without_config(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        _, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(out['input']['settings'], {'workDir': '.claude/work', 'contractFile': '/s/SKILL.md', 'commands': {},
                                                    'derivedFiles': [], 'contextFiles': [], 'mcpTools': [], 'graderModel': None})

    def test_invalid_config_is_a_preflight_error(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])], cfg='{ nope')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 1)
        self.assertTrue(out['errors'][0].startswith('.claude/speclane.json is not valid JSON'))

    def test_missing_item_folder(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        code, out = r.run(STATE, '.claude/work/items/nope', '/s')
        self.assertEqual(code, 1)
        self.assertIn('no specs/ folder', out['errors'][0])

    def test_hold_is_transitive(self):
        # SPEC-001 blocked; SPEC-002 (lane A, after it) skipped; SPEC-003 (lane B) depends on SPEC-002 and was
        # skipped with its lane; SPEC-004 (lane C) depends on SPEC-003 and is still approved.
        specs = [S('SPEC-001', 'A', status='blocked', reason='"x"'), S('SPEC-002', 'A', status='skipped'),
                 S('SPEC-003', 'B', deps=['SPEC-002'], status='skipped'), S('SPEC-004', 'C', deps=['SPEC-003']), S('SPEC-005', 'D')]
        lanes = [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', ['A']),
                 ('C', ['SPEC-004'], 'default', ['B']), ('D', ['SPEC-005'], 'default', [])]
        r = Repo(self, specs, lanes)
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(code, 0)
        self.assertEqual(out['changes'], [], 'a spec held through a skipped dependency must not flip to approved')
        self.assertEqual(sorted(out['held']), ['SPEC-002', 'SPEC-003', 'SPEC-004'])
        self.assertEqual([l['lane'] for l in out['input']['lanes']], ['D'])
        self.assertEqual(r.fm('SPEC-003', 'status'), 'skipped')

    def test_done_lane_dropped_from_dependsOn_and_wouldSkip(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass'), S('SPEC-002', 'B', deps=['SPEC-001']),
                 S('SPEC-003', 'C', status='blocked'), S('SPEC-004', 'D', deps=['SPEC-003'])]
        lanes = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', ['A']),
                 ('C', ['SPEC-003'], 'default', []), ('D', ['SPEC-004'], 'default', ['C'])]
        r = Repo(self, specs, lanes)
        _, out = r.run(STATE, r.item, '/s')
        ins = {l['lane']: l for l in out['input']['lanes']}
        self.assertEqual(ins['B']['dependsOn'], [])
        self.assertEqual(out['held'], ['SPEC-004'])
        self.assertNotIn('D', ins)


# ======================================================================= parallel-lanes SPEC-001: config keys
def _check_examples():
    import importlib.util
    spec = importlib.util.spec_from_file_location('check_examples', os.path.join(ROOT, 'tests', 'check_examples.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ConfigKeys(unittest.TestCase):
    def test_schema_rejects_bad_maxParallelLanes(self):
        ce = _check_examples()
        for bad in (0, 1.5, True, -1, '2'):
            self.assertTrue(ce.check({'maxParallelLanes': bad}, ce.SCHEMA, '$', []), bad)
            self.assertTrue(ce.check({'maxParallelGraders': bad}, ce.SCHEMA, '$', []), bad)
        self.assertEqual(ce.check({'maxParallelGraders': 1}, ce.SCHEMA, '$', []), [])
        self.assertTrue(ce.check({'worktreeDir': ''}, ce.SCHEMA, '$', []))
        self.assertEqual(ce.check({'maxParallelLanes': 2, 'worktreeDir': 'wt', 'commands': {'setup': 'pnpm install'}}, ce.SCHEMA, '$', []), [])
        self.assertEqual(ce.check({'maxParallelLanes': 1, 'commands': {'setup': {'run': 'uv sync', 'when': 'always'}}}, ce.SCHEMA, '$', []), [])

    def test_no_new_keys_without_config(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        _, out = r.run(STATE, r.item, '/s')
        self.assertEqual(list(out['input']['settings']),
                         ['workDir', 'contractFile', 'commands', 'derivedFiles', 'contextFiles', 'mcpTools', 'graderModel'])
        code, single = r.run(SINGLE, r.item, 'SPEC-001', '/s')
        self.assertEqual(code, 0)
        self.assertNotIn('maxParallelLanes', single['settings'])
        self.assertNotIn('worktreeDir', single['settings'])
        self.assertNotIn('maxParallelGraders', single['settings'])

    def test_new_keys_passed_through_when_set(self):
        cfg = {'maxParallelLanes': 2, 'maxParallelGraders': 6, 'worktreeDir': 'wt', 'commands': {'setup': 'pnpm install'}}
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])], cfg=cfg)
        _, out = r.run(STATE, r.item, '/s')
        _, single = r.run(SINGLE, r.item, 'SPEC-001', '/s')
        for st in (out['input']['settings'], single['settings']):
            self.assertEqual((st['maxParallelLanes'], st['maxParallelGraders'], st['worktreeDir']), (2, 6, 'wt'))
            self.assertEqual(st['commands'], {'setup': 'pnpm install'})

    def test_config_docs(self):
        doc = open(os.path.join(ROOT, 'docs', 'config.md')).read()
        secs = {k: re.search(r'^### `' + re.escape(k) + r'`.*?(?=^### |\Z)', doc, re.M | re.S) for k in ('maxParallelLanes', 'worktreeDir', 'commands.setup')}
        for k, m in secs.items():
            self.assertTrue(m, k)
            self.assertIn('runbook.md#parallel-runs', m.group(0), k)
        wt = secs['worktreeDir'].group(0)
        self.assertIn('--exclude-dir=.speclane', wt)
        self.assertIn('.gitignore', wt)


# ======================================================================= parallel-lanes SPEC-003: lane branches in reconcile
AB = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', [])]


def on_lane_branch(r, lane, sid, path=None):
    """Commit sid's trailer commit on speclane/<slug>/<lane> only; the main tree stays on its branch."""
    base = sh(r.dir, 'git', 'symbolic-ref', '--short', 'HEAD').strip()
    sh(r.dir, 'git', 'checkout', '-q', '-b', f'speclane/{r.slug}/{lane}')
    sha = r.commit_spec(sid, path=path)
    sh(r.dir, 'git', 'checkout', '-q', base)
    return sha


class LaneBranches(unittest.TestCase):
    def test_no_lane_branches_adds_no_keys(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], AB)
        r.commit_spec('SPEC-001')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0)
        self.assertNotIn('unmerged', out)
        self.assertNotIn('unreachable', out)

    def test_commit_only_on_lane_branch_is_unmerged_and_committed(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], AB, cfg={'maxParallelLanes': 2})
        sha = on_lane_branch(r, 'B', 'SPEC-002')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        self.assertEqual(out['unmerged'], {'B': ['SPEC-002']})
        self.assertEqual(out['specs']['SPEC-002']['status'], 'committed')
        self.assertEqual(out['specs']['SPEC-002']['commits'], [sha])

    def test_unmerged_lane_with_serial_config_is_a_preflight_error(self):
        for cfg in (None, {'maxParallelLanes': 1}):
            r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], AB, cfg=cfg)
            on_lane_branch(r, 'B', 'SPEC-002')
            before = r.digest()
            code, out = r.run(STATE, r.item, '/s', '--write')
            self.assertEqual(code, 1)
            self.assertIn('lane prune fx --force', '\n'.join(out['errors']))
            self.assertIn('parallel', '\n'.join(out['errors']))
            self.assertEqual(r.digest(), before)

    def test_merge_in_progress_is_a_preflight_error(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        open(r.p('.git', 'MERGE_HEAD'), 'w').write(r.head() + '\n')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 1)
        self.assertTrue(any('merge is in progress' in e for e in out['errors']), out['errors'])

    def test_every_operation_in_progress_is_named(self):
        # One `git rev-parse` returns all five paths; each must map back to its own operation.
        for name, is_dir, what in (('CHERRY_PICK_HEAD', False, 'cherry-pick'), ('REVERT_HEAD', False, 'revert'),
                                   ('rebase-merge', True, 'rebase'), ('rebase-apply', True, 'rebase')):
            r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
            p = r.p('.git', name)
            os.makedirs(p) if is_dir else open(p, 'w').write(r.head() + '\n')
            code, out = r.run(STATE, r.item, '/s')
            self.assertEqual(code, 1, name)
            self.assertEqual([e for e in out['errors'] if 'in progress' in e],
                             [f'a {what} is in progress in the main tree: finish or abort it (git {what} --continue / --abort), then re-run'], name)

    def test_no_operation_in_progress_is_no_error(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        code, out = r.run(STATE, r.item, '/s')
        self.assertFalse([e for e in out.get('errors', []) if 'in progress' in e], out)

    def test_unreachable_sha_is_cleared_and_spec_goes_back_to_approved(self):
        r = Repo(self, [S('SPEC-001', 'A', status='committed'), S('SPEC-002', 'B')], AB, cfg={'maxParallelLanes': 2})
        sha = on_lane_branch(r, 'A', 'SPEC-001')
        r.set_fm('SPEC-001', 'commits', f'[{sha}]'); r.commit_all()
        sh(r.dir, 'git', 'branch', '-D', 'speclane/fx/A')       # e.g. lane prune --force
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        self.assertEqual(out['unreachable'], {'SPEC-001': [sha]})
        self.assertEqual(r.fm('SPEC-001', 'commits'), f'[{sha}]', 'nothing written without --write')
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual((r.fm('SPEC-001', 'commits'), r.fm('SPEC-001', 'status')), ('[]', 'approved'))
        self.assertIn('SPEC-001: 1 recorded commit(s) on no branch, cleared, committed -> approved', out['changes'])
        self.assertEqual(out['input']['lanes'][0]['specs'][0]['status'], 'approved')

    def test_approved_by_survives_write(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        p = r.p(r.item, 'specs', 'SPEC-001-x.md')
        text = open(p).read().replace('status: approved\n', 'status: approved\napproved_by: lead\n', 1)
        open(p, 'w').write(text)
        r.commit_all()
        r.commit_spec('SPEC-001')
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(code, 0)
        self.assertEqual(r.fm('SPEC-001', 'status'), 'committed')
        self.assertEqual(r.fm('SPEC-001', 'approved_by'), 'lead')

    def test_guard_checks_lane_worktrees(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], AB, cfg={'maxParallelLanes': 2})
        wt = r.p('.speclane', 'worktrees', 'fx', 'B')
        sh(r.dir, 'git', 'worktree', 'add', '-q', '-b', 'speclane/fx/B', wt)
        open(r.p('.git', 'info', 'exclude'), 'a').write('/.speclane/worktrees/\n')
        os.makedirs(os.path.join(wt, 'out'))
        open(os.path.join(wt, 'out', 'SPEC-002.txt'), 'w').write('half')
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(code, 2)
        self.assertEqual(len(out['dirty']), 1)
        d = out['dirty'][0]
        self.assertEqual((d['spec'], d['paths']), ('SPEC-002', ['out/SPEC-002.txt']))
        self.assertEqual(os.path.realpath(d['worktree']), os.path.realpath(wt))

    def test_single_spec_refuses_unmerged_lane(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], AB, cfg={'maxParallelLanes': 2})
        on_lane_branch(r, 'B', 'SPEC-002')
        code, out = r.run(SINGLE, r.item, 'SPEC-002', '/s')
        self.assertEqual(code, 1)
        self.assertIn('unmerged', out['refused'])
        self.assertIn('/speclane:execute fx', out['refused'])
        code, out = r.run(SINGLE, r.item, 'SPEC-001', '/s')
        self.assertEqual(code, 0, out)


# ======================================================================= parallel-lanes SPEC-004: wave planning
class Waves(unittest.TestCase):
    def plan(self, specs, lanes, cfg={'maxParallelLanes': 2}):
        r = Repo(self, specs, lanes, cfg=cfg)
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        return out

    def test_three_independent_lanes(self):
        out = self.plan([S('SPEC-001', 'A'), S('SPEC-002', 'B'), S('SPEC-003', 'C')],
                        [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', [])])
        self.assertEqual(out['waves'], [['A', 'B'], ['C']])
        out = self.plan([S('SPEC-001', 'A'), S('SPEC-002', 'B'), S('SPEC-003', 'C')],
                        [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', [])],
                        cfg={'maxParallelLanes': 3})
        self.assertEqual(out['waves'], [['A', 'B', 'C']])

    def test_shared_file_splits_waves_after_normpath(self):
        lanes = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', [])]
        out = self.plan([S('SPEC-001', 'A', files=['src/x.py', 'a.txt']), S('SPEC-002', 'B', files=['src/x.py'])], lanes)
        self.assertEqual(out['waves'], [['A'], ['B']])
        out = self.plan([S('SPEC-001', 'A', files=['./src/x.py']), S('SPEC-002', 'B', files=['src/x.py'])], lanes)
        self.assertEqual(out['waves'], [['A'], ['B']])

    def test_dependent_lane_comes_in_a_later_wave(self):
        out = self.plan([S('SPEC-001', 'A'), S('SPEC-002', 'B'), S('SPEC-003', 'C', deps=['SPEC-001'])],
                        [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', ['A'])],
                        cfg={'maxParallelLanes': 3})
        self.assertEqual(out['waves'], [['A', 'B'], ['C']])

    def test_done_dependency_and_would_skip(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass'), S('SPEC-002', 'B', deps=['SPEC-001']),
                 S('SPEC-003', 'C', status='blocked'), S('SPEC-004', 'D', deps=['SPEC-003']), S('SPEC-005', 'E')]
        lanes = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', ['A']), ('C', ['SPEC-003'], 'default', []),
                 ('D', ['SPEC-004'], 'default', ['C']), ('E', ['SPEC-005'], 'default', [])]
        out = self.plan(specs, lanes)
        self.assertEqual(out['waves'], [['B', 'E']])

    def test_unmerged_lane_that_passed_converge_is_not_planned(self):
        specs = [S('SPEC-001', 'A', status='committed', converge='pass'), S('SPEC-002', 'B', deps=['SPEC-001'])]
        r = Repo(self, specs, [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', ['A'])], cfg={'maxParallelLanes': 2})
        on_lane_branch(r, 'A', 'SPEC-001')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        self.assertEqual(out['unmerged'], {'A': ['SPEC-001']})
        self.assertEqual(out['waves'], [['B']])

    def test_serial_config_has_no_waves_and_same_order(self):
        specs = [S('SPEC-001', 'A'), S('SPEC-002', 'B'), S('SPEC-003', 'C', deps=['SPEC-001'])]
        lanes = [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', ['A'])]
        outs = [self.plan(specs, lanes, cfg=c) for c in (None, {'maxParallelLanes': 1}, {'maxParallelLanes': 2})]
        self.assertNotIn('waves', outs[0])
        self.assertNotIn('waves', outs[1])
        self.assertEqual(outs[0]['order'], ['A: SPEC-001', 'B: SPEC-002', 'C: SPEC-003'])
        self.assertEqual(outs[0]['order'], outs[1]['order'])
        self.assertEqual(outs[0]['order'], outs[2]['order'])

    def test_skill_text(self):
        sec4 = re.search(r'^### §4 Build input and run\n(.*?)(?=^## )', EXEC_MD, re.M | re.S).group(1)
        self.assertIn('`waves`', sec4)
        self.assertIn('--dry-run', sec4)
        init = open(os.path.join(ROOT, 'skills', 'init', 'SKILL.md')).read()
        self.assertRegex(init, r'Rule 6[^\n]*\n?[^\n]*share a `## Files` path never run in the same wave')


# ======================================================================= SPEC-011: results script (§6), bookkeeping, single-spec
class ResultsScript(unittest.TestCase):
    def setUp(self):
        specs = [S('SPEC-001', 'A', readme_status='approved'), S('SPEC-002', 'A', files=['src/two.txt']), S('SPEC-003', 'A'),
                 S('SPEC-004', 'B', status='draft'), S('SPEC-005', 'B')]
        self.r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', []), ('B', ['SPEC-004', 'SPEC-005'], 'default', ['A'])])

    def ret(self, obj):
        p = os.path.join(tempfile.mkdtemp(), 'ret.json')
        self.addCleanup(shutil.rmtree, os.path.dirname(p), True)
        json.dump(obj, open(p, 'w'))
        return p

    def test_completed_failed_deviations_skipped_lane(self):
        r = self.r
        sha = r.commit_spec('SPEC-001')
        os.makedirs(r.p('src'), exist_ok=True)
        open(r.p('src/two.txt'), 'w').write('partial')
        ret = {'lanes': [{'lane': 'A', 'completed': ['SPEC-001'], 'commits': {'SPEC-001': [sha]}, 'failedAt': 'SPEC-002',
                          'failure': 'tests failed:\n2 errors', 'deviations': [{'specId': 'SPEC-001', 'what': 'w', 'why': 'y', 'paths': ['p']}]}],
               'skipped': [{'lane': 'B', 'reason': 'dependency lane A did not finish'}]}
        code, out = r.run(RESULTS, r.item, self.ret(ret))
        self.assertEqual(code, 0)
        self.assertEqual(r.fm('SPEC-001', 'status'), 'committed')
        self.assertEqual(r.fm('SPEC-002', 'status'), 'blocked')
        self.assertEqual(r.fm('SPEC-002', 'blocked_reason'), '"tests failed: 2 errors"')
        self.assertEqual(r.fm('SPEC-003', 'status'), 'skipped')
        self.assertEqual(r.fm('SPEC-004', 'status'), 'draft')
        self.assertEqual(r.fm('SPEC-005', 'status'), 'skipped')
        self.assertEqual(out['failed'], [{'spec': 'SPEC-002', 'reason': 'tests failed: 2 errors', 'dirty': ['src/two.txt']}])
        dev = open(r.p(r.item, 'reports', 'deviations.md')).read()
        self.assertRegex(dev, r'## \d{4}-\d\d-\d\d · lane A\n\n\| Spec \| What \| Why \| Paths \|')
        self.assertIn('| SPEC-001 | w | y | p |', dev)
        self.assertEqual(out['deviations'], 1)
        readme = open(r.p(r.item, 'README.md')).read()
        self.assertRegex(readme, r'\[SPEC-002\][^\n]*\| blocked \|\n')
        self.assertRegex(readme, r'\[SPEC-004\][^\n]*\| draft \|\n')
        self.assertEqual(sorted(out['readme']), ['SPEC-001: approved -> committed', 'SPEC-002: approved -> blocked',
                                                 'SPEC-003: approved -> skipped', 'SPEC-005: approved -> skipped'])

    def test_dead_worker_is_interrupted_and_writes_nothing(self):
        r = self.r
        before = r.digest()
        ret = {'lanes': [{'lane': 'A', 'completed': [], 'commits': {}, 'failedAt': 'SPEC-001',
                          'failure': 'worker returned no result (agent died); re-run /speclane:execute to reconcile and resume', 'deviations': []}], 'skipped': []}
        _, out = r.run(RESULTS, r.item, self.ret(ret))
        self.assertEqual(out['interrupted'], ['A'])
        self.assertEqual(out['written'], [])
        self.assertEqual(r.digest(), before)

    def test_bookkeeping_commit_only_item_and_no_trailer(self):
        r = self.r
        os.makedirs(r.p('src'), exist_ok=True)
        open(r.p('src/dirty.txt'), 'w').write('x')
        sh(r.dir, 'git', 'add', 'src/dirty.txt')
        r.set_fm('SPEC-001', 'status', 'committed')
        cmd = BOOKKEEPING.replace('{workDir}', r.work_dir).replace('{item}', r.slug)
        sh(r.dir, 'zsh', '-c', cmd) if shutil.which('zsh') else sh(r.dir, 'bash', '-c', cmd)
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%s'), 'chore(specs): fx status\n')
        self.assertEqual(sh(r.dir, 'git', 'log', '-1', '--format=%(trailers:key=Spec,valueonly)').strip(), '')
        self.assertEqual(sh(r.dir, 'git', 'show', '--name-only', '--format=', 'HEAD').split(), [f'{r.item}/specs/SPEC-001-x.md'])
        self.assertIn('A  src/dirty.txt', sh(r.dir, 'git', 'status', '--porcelain'))
        h = r.head()
        sh(r.dir, 'bash', '-c', cmd)
        self.assertEqual(r.head(), h)


class SingleSpec(unittest.TestCase):
    def setUp(self):
        specs = [S('SPEC-001', 'A', status='committed'), S('SPEC-002', 'A', status='committed'), S('SPEC-003', 'A', deps=['SPEC-002']),
                 S('SPEC-004', 'B', deps=['SPEC-003'], status='draft'), S('SPEC-005', 'C')]
        self.r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', []), ('B', ['SPEC-004'], 'sonnet', ['A']),
                                    ('C', ['SPEC-005'], 'sonnet', [])], cfg={'commands': {'test': 't'}})

    def test_refuses_until_deps_and_mates_done(self):
        code, out = self.r.run(SINGLE, self.r.item, 'SPEC-003', '/s')
        self.assertEqual(code, 1)
        self.assertTrue(out['refused'].startswith('SPEC-003 needs these done first: SPEC-002 (committed)'), out)
        self.assertIn('SPEC-001 (committed)', out['refused'])
        self.assertEqual(out['refused'].count('SPEC-002'), 1, 'a dependency that is also an earlier lane-mate is listed once')

    def test_refuses_draft(self):
        r = self.r
        for s in ('SPEC-001', 'SPEC-002', 'SPEC-003'):
            r.set_fm(s, 'status', 'done')
        code, out = r.run(SINGLE, r.item, 'SPEC-004', '/s')
        self.assertEqual((code, out['refused']), (1, 'SPEC-004 is draft; only approved or committed specs run'))

    def test_builds_one_spec_sonnet_lane_with_settings(self):
        code, out = self.r.run(SINGLE, self.r.item, 'SPEC-005', '/plug/skills/execute')
        self.assertEqual(code, 0)
        self.assertEqual(out['settings']['contractFile'], '/plug/skills/execute/SKILL.md')
        self.assertEqual(out['settings']['commands'], {'test': 't'})
        lane = out['lanes'][0]
        self.assertEqual((lane['lane'], lane['worker'], lane['dependsOn'], [s['specId'] for s in lane['specs']]), ('C', 'sonnet', [], ['SPEC-005']))

    def test_unknown_spec(self):
        code, out = self.r.run(SINGLE, self.r.item, 'SPEC-099', '/s')
        self.assertEqual((code, out['refused']), (1, 'SPEC-099 not found'))


# ======================================================================= SPEC-006 §8: converge results script
class ConvergeScript(unittest.TestCase):
    def setUp(self):
        specs = [S('SPEC-001', 'A', status='committed'), S('SPEC-002', 'A', status='committed'), S('SPEC-003', 'A'),
                 S('SPEC-004', 'B', status='committed', reason='"old"', extra='\n### Converge Checklist\n- [ ] old line\n'),
                 S('SPEC-005', 'C', status='committed')]
        self.r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', []), ('B', ['SPEC-004'], 'default', []),
                                    ('C', ['SPEC-005'], 'default', [])])

    def ret(self):
        c = lambda st, t='crit': {'text': t, 'status': st, 'ref': 'f:1', 'introducedBy': None}
        return {'lanes': [
            {'lane': 'A', 'converge': {'SPEC-001': {'result': 'fail (1/1)', 'rounds': 3, 'criteria': [c('fail', 'never')], 'outOfScope': ['x.ts']},
                                       'SPEC-002': {'result': 'pass', 'rounds': 0, 'criteria': [c('pass')], 'outOfScope': []}},
             'blocked': [{'specId': 'SPEC-001', 'reason': 'converge failed 3 rounds: never'}], 'notRun': ['SPEC-003']},
            {'lane': 'B', 'converge': {'SPEC-004': {'result': 'pass', 'rounds': 1, 'criteria': [c('pass', 'ok')], 'outOfScope': []}}, 'blocked': [], 'notRun': []},
            {'lane': 'C', 'converge': {'SPEC-005': {'result': 'untestable (1/2)', 'rounds': 0, 'criteria': [c('pass'), c('untestable', 'needs device')], 'outOfScope': []}},
             'blocked': [], 'notRun': []}], 'skipped': []}

    def run_it(self):
        p = os.path.join(tempfile.mkdtemp(), 'ret.json')
        self.addCleanup(shutil.rmtree, os.path.dirname(p), True)
        json.dump(self.ret(), open(p, 'w'))
        return self.r.run(CONVERGE, self.r.item, p)

    def test_results(self):
        r = self.r
        code, out = self.run_it()
        self.assertEqual(code, 0)
        self.assertEqual((r.fm('SPEC-001', 'status'), r.fm('SPEC-001', 'rounds'), r.fm('SPEC-001', 'blocked_reason')),
                         ('blocked', '3', '"converge failed 3 rounds: never"'))
        t1 = r.spec_text('SPEC-001')
        self.assertIn('### Converge Checklist\n<!-- converge ', t1)
        self.assertIn('- [ ] FAIL: never (f:1)', t1)
        self.assertIn('- [ ] OUT OF SCOPE: x.ts', t1)
        self.assertEqual(r.fm('SPEC-002', 'status'), 'committed')  # pass behind a blocked lane-mate
        self.assertEqual(out['heldPass'], ['SPEC-002'])
        self.assertEqual(r.fm('SPEC-003', 'status'), 'skipped')
        self.assertEqual((r.fm('SPEC-004', 'status'), r.fm('SPEC-004', 'blocked_reason'), r.fm('SPEC-004', 'converge')), ('done', 'null', 'pass'))
        t4 = r.spec_text('SPEC-004')
        self.assertNotIn('old line', t4)
        self.assertEqual(t4.count('### Converge Checklist'), 1)
        self.assertEqual((r.fm('SPEC-005', 'status'), r.fm('SPEC-005', 'converge')), ('committed', 'untestable (1/2)'))
        self.assertEqual(out['untestable'], [{'spec': 'SPEC-005', 'result': 'untestable (1/2)', 'criteria': ['needs device']}])
        self.assertIn('- [ ] UNTESTABLE: needs device (f:1)', r.spec_text('SPEC-005'))
        self.assertIn('SPEC-004: committed -> done', out['readme'])

    def test_idempotent(self):
        self.run_it()
        d = self.r.digest()
        self.run_it()
        self.assertEqual(self.r.digest(), d)

    def test_serial_output_has_no_wave_keys(self):
        self.assertFalse({'unmerged', 'stopped'} & set(self.run_it()[1]))
        self.assertFalse(os.path.exists(self.r.p(self.r.item, 'questions.md')))


# ======================================================================= parallel-lanes SPEC-007: §8 merge gating, stop questions
class ConvergeWave(unittest.TestCase):
    def setUp(self):
        specs = [S('SPEC-001', 'A', status='committed'), S('SPEC-002', 'A', status='committed', deps=['SPEC-001']),
                 S('SPEC-003', 'B', status='committed'), S('SPEC-004', 'C', status='committed', converge='pass')]
        self.r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', []),
                                    ('C', ['SPEC-004'], 'default', [])])
        for sid in ('SPEC-001', 'SPEC-002', 'SPEC-003', 'SPEC-004'):
            self.r.commit_spec(sid)
        self.today = __import__('datetime').date.today().isoformat()

    def run_it(self, *opts, lanes=('A', 'B')):
        c = {'text': 'crit', 'status': 'pass', 'ref': 'f:1', 'introducedBy': None}
        lane_specs = {'A': ['SPEC-001', 'SPEC-002'], 'B': ['SPEC-003']}
        ret = {'lanes': [{'lane': l, 'finished': True, 'blocked': [], 'notRun': [],
                          'converge': {sid: {'result': 'pass', 'rounds': 0, 'criteria': [c], 'outOfScope': []} for sid in lane_specs[l]}}
                         for l in lanes], 'skipped': []}
        d = tempfile.mkdtemp(); self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, 'ret.json')
        with open(p, 'w') as f:
            json.dump(ret, f)
        return self.r.run(CONVERGE, self.r.item, p, *opts)

    def questions(self):
        p = self.r.p(self.r.item, 'questions.md')
        return open(p).read() if os.path.exists(p) else ''

    def test_merged_done_stopped_committed_with_reason(self):
        r = self.r
        code, out = self.run_it('--merged', 'A', '--stopped', 'B:conflict')
        self.assertEqual(code, 0, out)
        self.assertEqual([r.fm(s, 'status') for s in ('SPEC-001', 'SPEC-002')], ['done', 'done'])
        self.assertEqual((r.fm('SPEC-003', 'status'), r.fm('SPEC-003', 'blocked_reason'), r.fm('SPEC-003', 'converge')),
                         ('committed', '"conflict"', 'pass'))
        self.assertIn('SPEC-003', out['unmerged'])
        self.assertEqual(out['done'], ['SPEC-001', 'SPEC-002'])
        self.assertEqual(out['stopped'], [{'lane': 'B', 'result': 'conflict', 'question': 'Q1'}])

    def test_unlisted_lane_pass_stays_committed(self):
        code, out = self.run_it('--merged', '')
        self.assertEqual(code, 0, out)
        self.assertEqual(out['done'], [])
        self.assertEqual(sorted(out['unmerged']), ['SPEC-001', 'SPEC-002', 'SPEC-003', 'SPEC-004'])
        self.assertEqual(self.r.fm('SPEC-001', 'status'), 'committed')
        self.assertEqual(self.questions(), '')

    def test_pending_lane_merged_before_first_wave_becomes_done(self):
        code, out = self.run_it('--merged', 'C', lanes=())   # empty return: only the pending lane C was merged
        self.assertEqual(code, 0, out)
        self.assertEqual(out['done'], ['SPEC-004'])
        self.assertEqual(self.r.fm('SPEC-004', 'status'), 'done')

    def test_question_line_numbered_once_and_not_duplicated(self):
        q = self.r.p(self.r.item, 'questions.md')
        open(q, 'w').write('# Questions\n\n- [x] Q3: old → yes\n  - [ ] Q5: indented open (finalize, 2026-01-01)')  # no final newline
        self.run_it('--merged', 'A', '--stopped', 'B:conflict')
        lines = self.questions().splitlines()
        new = [l for l in lines if 'Lane B stopped' in l]
        self.assertEqual(len(new), 1)
        self.assertRegex(new[0], r'^- \[ \] Q\d+: Lane B stopped: conflict\.')
        self.assertTrue(new[0].startswith('- [ ] Q6: '))
        self.assertTrue(new[0].endswith(f'(execute, {self.today})'))
        self.assertIn('then run /speclane:next fx.', new[0])
        self.assertIn('  - [ ] Q5: indented open (finalize, 2026-01-01)', lines)
        before = self.questions()
        code, out = self.run_it('--merged', 'A', '--stopped', 'B:conflict')
        self.assertEqual(self.questions(), before)
        self.assertEqual(out['stopped'][0]['question'], None)

    def test_ticked_entry_lets_a_recurring_stop_ask_again(self):
        self.run_it('--merged', 'A', '--stopped', 'B:conflict')
        ticked = self.questions().replace('- [ ] Q1', '- [x] Q1')
        with open(self.r.p(self.r.item, 'questions.md'), 'w') as f:
            f.write(ticked)
        self.run_it('--merged', 'A', '--stopped', 'B:conflict')
        self.assertEqual(len(re.findall(r'(?m)^- \[ \] Q2: Lane B stopped: conflict\.', self.questions())), 1)

    def test_line_terminators_become_spaces(self):
        for res in ('conflict x', 'conflict\nx', 'conflict\r\nx y\x1cz\x85w'):
            with self.subTest(res=res):
                open(self.r.p(self.r.item, 'questions.md'), 'w').write('')
                code, out = self.run_it('--merged', 'A', '--stopped', 'B:' + res)
                self.assertEqual(code, 0, out)
                t = self.questions()
                self.assertEqual(len(t.splitlines()), 1, repr(t))
                self.assertRegex(t, r'^- \[ \] Q1: Lane B stopped: conflict')
                self.assertRegex(self.r.spec_text('SPEC-003'), r'(?m)^blocked_reason: "conflict[^"\n]*"\nagents:$')

    def test_bad_option_writes_nothing(self):
        d = self.r.digest()
        code, out = self.run_it('--stopped', 'Bconflict')
        self.assertEqual(code, 1)
        self.assertIn('error', out)
        self.assertEqual(self.r.digest(), d)

    def test_item_state_waits_on_the_question(self):
        self.run_it('--merged', 'A', '--stopped', 'B:conflict')
        qid = re.search(r'Q\d+', self.questions()).group(0)
        r = subprocess.run(['python3', '-I', os.path.join(ROOT, 'scripts', 'item_state.py'), self.r.item],
                           cwd=self.r.dir, capture_output=True, text=True)
        out = json.loads(r.stdout)
        self.assertEqual(out['state'], 'waiting-on-human', out)
        self.assertIn(qid, out['why'])


# ======================================================================= review findings (2026-11-17)
TEMPLATE_FM = open(os.path.join(ROOT, 'skills', 'init', 'spec-template.md')).read().split('---\n')[1]


def templated(r, sid, lane, deps='', status='approved', review='general-purpose'):
    """Rewrite a spec's frontmatter the way a planner filling spec-template.md verbatim would: values swapped, comments kept."""
    fmv = (TEMPLATE_FM.replace('SPEC-{NNN}', sid).replace('{Component Name}', sid).replace('lane: {A}', f'lane: {lane}')
           .replace('depends_on: []', f'depends_on: [{deps}]').replace('status: draft  ', f'status: {status}  ')
           .replace('review: general-purpose', f'review: {review}'))
    p = r.p(r.item, 'specs', f'{sid}-x.md')
    body = open(p).read().split('---\n', 2)[2]
    open(p, 'w').write('---\n' + fmv + '---\n' + body)


class ReviewFindings(unittest.TestCase):
    def test_template_comments_do_not_break_state_script(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'A', deps=['SPEC-001'])], [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        templated(r, 'SPEC-001', 'A'); templated(r, 'SPEC-002', 'A', deps='SPEC-001'); r.commit_all()
        self.assertIn('#', r.spec_text('SPEC-001').split('---')[1])
        r.commit_spec('SPEC-001')
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual((code, out['errors']), (0, []))
        self.assertEqual(out['order'], ['A: SPEC-001 -> SPEC-002'])
        self.assertIn('SPEC-001: commits +1, approved -> committed', out['changes'])
        self.assertTrue(r.fm('SPEC-001', 'status').startswith('committed'))

    def test_template_comment_does_not_become_reviewers(self):
        r = Repo(self, [S('SPEC-001', 'A', status='done', converge='pass')], [('A', ['SPEC-001'], 'default', [])])
        templated(r, 'SPEC-001', 'A', status='done', review='ux-reviewer'); r.set_fm('SPEC-001', 'converge', 'pass'); r.commit_all()
        r.commit_spec('SPEC-001')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 0, out)
        self.assertEqual([g['type'] for g in out['groups']], ['ux-reviewer'])

    def test_quoted_value_keeps_hash(self):
        r = Repo(self, [S('SPEC-001', 'A', status='blocked', reason='"tests failed #3"'), S('SPEC-002', 'A', status='skipped')],
                 [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        r.commit_spec('SPEC-001'); r.commit_spec('SPEC-002')
        r.set_fm('SPEC-002', 'status', 'done'); r.set_fm('SPEC-002', 'converge', 'pass'); r.commit_all()
        code, out = r.run(GATE, r.item)
        self.assertEqual({n['spec']: n['reason'] for n in out['notDone']}, {'SPEC-001': 'tests failed #3'})

    def test_draft_holds_dependents_and_later_lane_mates(self):
        # lane A ends in a draft that lane B depends on; lane C has a draft in the middle
        specs = [S('SPEC-001', 'A'), S('SPEC-002', 'A', status='draft'), S('SPEC-003', 'B', deps=['SPEC-002']),
                 S('SPEC-004', 'C'), S('SPEC-005', 'C', status='draft'), S('SPEC-006', 'C')]
        r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', ['A']),
                               ('C', ['SPEC-004', 'SPEC-005', 'SPEC-006'], 'default', [])])
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        self.assertEqual(sorted(out['held']), ['SPEC-003', 'SPEC-006'])
        self.assertEqual(out['order'], ['A: SPEC-001', 'C: SPEC-004'])
        self.assertEqual(out['awaiting'], ['SPEC-002', 'SPEC-005'])

    def test_missing_id_is_a_preflight_error(self):
        r = Repo(self, [S('SPEC-001', 'A')], [('A', ['SPEC-001'], 'default', [])])
        p = r.p(r.item, 'specs', 'SPEC-001-x.md')
        text = open(p).read()
        open(p, 'w').write(re.sub(r'^id: .*\n', '', text, flags=re.M)); r.commit_all()
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 1)
        self.assertIn('SPEC-001-x.md: no id: in frontmatter', out['errors'])


# ======================================================================= adr-0006 SPEC-012: deferred specs in the state script
def defer(r, sid, reason='"outbox not built"', subject=None):
    """What `item_records.py defer` does: status deferred, deferred_reason after it, one commit with the defer subject."""
    p = r.p(r.item, 'specs', f'{sid}-x.md')
    text = re.sub(r'^status:.*$', 'status: deferred' + (f'\ndeferred_reason: {reason}' if reason is not None else ''),
                  open(p).read(), count=1, flags=re.M)
    open(p, 'w').write(text)
    sh(r.dir, 'git', 'add', '--', p)
    sh(r.dir, 'git', 'commit', '-qm', subject or f'chore(items): {r.slug} defer {sid}')


class DeferredState(unittest.TestCase):
    LANES = [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', []), ('B', ['SPEC-004'], 'default', ['A']),
             ('C', ['SPEC-005'], 'default', [])]

    def item(self):
        specs = [S('SPEC-001', 'A'), S('SPEC-002', 'A'), S('SPEC-003', 'A'), S('SPEC-004', 'B', deps=['SPEC-003']), S('SPEC-005', 'C')]
        return Repo(self, specs, self.LANES)

    def test_deferred_holds_and_is_not_in_input(self):
        r = self.item()
        defer(r, 'SPEC-002')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        sent = [x['specId'] for l in out['input']['lanes'] for x in l['specs']]
        self.assertEqual(sent, ['SPEC-001', 'SPEC-005'])
        self.assertEqual(sorted(out['held']), ['SPEC-003', 'SPEC-004'])
        self.assertEqual(out['heldBy'], {'SPEC-002': ['SPEC-003', 'SPEC-004']})
        self.assertEqual(out['specs']['SPEC-002']['status'], 'deferred')
        self.assertEqual(out['specs']['SPEC-002']['deferred_reason'], 'outbox not built')
        self.assertIsNone(out['specs']['SPEC-001']['deferred_reason'])
        self.assertNotIn('SPEC-002', out['awaiting'])

    def test_no_heldBy_without_blocked_or_deferred(self):
        r = Repo(self, [S('SPEC-001', 'A', status='draft'), S('SPEC-002', 'A')], [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        _, out = r.run(STATE, r.item, '/s')
        self.assertEqual(out['held'], ['SPEC-002'])
        self.assertNotIn('heldBy', out)

    def test_blocked_spec_in_heldBy(self):
        r = Repo(self, [S('SPEC-001', 'A', status='blocked', reason='"x"'), S('SPEC-002', 'A')], [('A', ['SPEC-001', 'SPEC-002'], 'default', [])])
        _, out = r.run(STATE, r.item, '/s')
        self.assertEqual(out['heldBy'], {'SPEC-001': ['SPEC-002']})

    def test_preflight_rejects_hand_written_deferred(self):
        cases = {
            'no reason': dict(reason=None),
            'empty reason': dict(reason='""'),
            'other commit': dict(subject='chore: park SPEC-002'),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                r = self.item()
                defer(r, 'SPEC-002', **kw)
                h = r.head()
                code, out = r.run(STATE, r.item, '/s', '--write')
                self.assertEqual(code, 1, name)
                self.assertTrue(any(e.startswith('SPEC-002: deferred') for e in out['errors']), out['errors'])
                self.assertEqual(r.head(), h)
        with self.subTest('uncommitted'):
            r = self.item()
            defer(r, 'SPEC-002')
            open(r.p(r.item, 'specs', 'SPEC-002-x.md'), 'a').write('\nedit\n')
            code, out = r.run(STATE, r.item, '/s')
            self.assertEqual(code, 1)
            self.assertTrue(any('uncommitted' in e for e in out['errors']), out['errors'])
        with self.subTest('later commit changes the status line'):
            r = self.item()
            defer(r, 'SPEC-002')
            r.set_fm('SPEC-002', 'status', 'approved'); r.commit_all()
            r.set_fm('SPEC-002', 'status', 'deferred'); r.commit_all('chore: back')
            code, out = r.run(STATE, r.item, '/s')
            self.assertEqual(code, 1)
        with self.subTest('a later body edit keeps the defer commit as the last status change'):
            r = self.item()
            defer(r, 'SPEC-002')
            open(r.p(r.item, 'specs', 'SPEC-002-x.md'), 'a').write('\nnote\n'); r.commit_all('docs: note')
            code, out = r.run(STATE, r.item, '/s')
            self.assertEqual(code, 0, out['errors'])

    def test_trailer_commit_on_deferred_is_not_recorded(self):
        r = self.item()
        defer(r, 'SPEC-002')
        r.commit_spec('SPEC-002')
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(code, 0, out['errors'])
        self.assertIn('SPEC-002: has trailer commits but is deferred; left as deferred (undefer it, approve it, then execute)', out['changes'])
        self.assertEqual((r.fm('SPEC-002', 'status'), r.fm('SPEC-002', 'commits')), ('deferred', '[]'))
        self.assertNotIn('SPEC-002', out.get('written', []))
        self.assertEqual(out['specs']['SPEC-002']['commits'], [])

    def test_lane_after_a_lane_ending_in_deferred_runs(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass'), S('SPEC-002', 'A'), S('SPEC-003', 'B')]
        r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002'], 'default', []), ('B', ['SPEC-003'], 'default', ['A'])])
        r.commit_spec('SPEC-001')
        defer(r, 'SPEC-002')
        code, out = r.run(STATE, r.item, '/s')
        self.assertEqual(code, 0, out['errors'])
        self.assertEqual(out['wouldSkip'], [])
        self.assertEqual([(l['lane'], l['dependsOn']) for l in out['input']['lanes']], [('B', [])])
        self.assertEqual(out['order'], ['B: SPEC-003'])
        self.assertEqual(out['held'], [])

    def test_dirty_files_of_a_deferred_spec_do_not_trip_the_guard(self):
        r = self.item()
        defer(r, 'SPEC-002')
        os.makedirs(r.p('out'), exist_ok=True)
        open(r.p('out', 'SPEC-002.txt'), 'w').write('half')
        code, out = r.run(STATE, r.item, '/s', '--write')
        self.assertEqual(code, 0, out)
        self.assertEqual(out['dirty'], [])

    def test_skill_text(self):
        self.assertIn('held behind a blocked, draft or deferred spec', EXEC_MD.split('### §4')[1].split('####')[0])
        self.assertIn('Held behind a blocked, draft or deferred spec', EXEC_MD.split('## §7')[1])
        self.assertIn('| `deferred` |', EXEC_MD)


# ======================================================================= SPEC-007: finalize gate
CFG = {'reviewers': {'default': 'code-quality', 'aliases': {'ux-specialist': 'ux-reviewer'}},
       'highRisk': ['src/core/', 'lib/features/*/domain/**', 'CLAUDE.md']}


class FinalizeGate(unittest.TestCase):
    def test_not_done_stops_with_reasons(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass'), S('SPEC-002', 'A', status='committed', converge='"untestable (1/2)"'),
                 S('SPEC-003', 'A', status='blocked', reason='"why"'), S('SPEC-004', 'B', status='skipped'), S('SPEC-005', 'B', status='draft'),
                 S('SPEC-006', 'B')]
        r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', []), ('B', ['SPEC-004', 'SPEC-005', 'SPEC-006'], 'default', [])])
        r.commit_spec('SPEC-001'); r.commit_spec('SPEC-002')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 1)
        why = {n['spec']: n['reason'] for n in out['notDone']}
        self.assertEqual(why['SPEC-002'], 'committed, but converge is untestable (1/2) (needs pass or manual)')
        self.assertEqual(why['SPEC-003'], 'why')
        self.assertTrue(why['SPEC-004'].startswith('not run: a dependency or earlier lane-mate is blocked or still draft'))
        self.assertEqual(why['SPEC-005'], 'awaiting approval')
        self.assertEqual(why['SPEC-006'], 'no `Spec: fx/SPEC-006` trailer commit')
        self.assertNotIn('SPEC-001', why)

    def test_all_done_groups_files_highrisk_aliases(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass', review='ux-specialist'),
                 S('SPEC-002', 'A', status='done', converge='manual', review='[ux-reviewer, security]'),
                 S('SPEC-003', 'A', status='done', converge='pass', review='')]
        r = Repo(self, specs, [('A', ['SPEC-001', 'SPEC-002', 'SPEC-003'], 'default', [])], cfg=CFG)
        r.commit_spec('SPEC-001', path='src/core/a.ts')
        r.commit_spec('SPEC-001', path='docs/gone.md')
        sh(r.dir, 'git', 'rm', '-q', 'docs/gone.md'); sh(r.dir, 'git', 'commit', '-qm', 'rm')
        r.commit_spec('SPEC-002', path='lib/features/pay/domain/x/y.dart')
        r.commit_spec('SPEC-002', path='lib/features/pay/ui/z.dart')
        r.commit_spec('SPEC-003', path='CLAUDE.md')
        r.commit_spec('SPEC-003', path='src/corex.ts')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 0, out)
        g = {x['type']: x for x in out['groups']}
        self.assertEqual(sorted(g), ['code-quality', 'security', 'ux-reviewer'])
        self.assertEqual(g['ux-reviewer']['specIds'], ['SPEC-001', 'SPEC-002'])
        self.assertEqual(g['ux-reviewer']['files'], ['lib/features/pay/domain/x/y.dart', 'lib/features/pay/ui/z.dart', 'src/core/a.ts'])
        self.assertIn('=== SPEC-001 ===', g['ux-reviewer']['acceptance'])
        self.assertEqual(g['code-quality']['specIds'], ['SPEC-003'])
        self.assertEqual(out['highRisk'], ['CLAUDE.md', 'lib/features/pay/domain/x/y.dart', 'src/core/a.ts'])

    def test_done_and_deferred_passes_and_lists_deferred(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass', review='code-quality'), S('SPEC-002', 'B', review='security'),
                 S('SPEC-003', 'C', review='code-quality')]
        r = Repo(self, specs, [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', []), ('C', ['SPEC-003'], 'default', [])])
        r.commit_spec('SPEC-001', path='src/a.ts')
        open(r.p('src', 'b.ts'), 'w').write('half-built, uncommitted\n')
        defer(r, 'SPEC-002', reason='"outbox not built"')
        defer(r, 'SPEC-003', reason='"later"')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 0, out)
        self.assertEqual(out['deferred'], [{'spec': 'SPEC-002', 'reason': 'outbox not built'}, {'spec': 'SPEC-003', 'reason': 'later'}])
        self.assertEqual([(g['type'], g['specIds']) for g in out['groups']], [('code-quality', ['SPEC-001'])])
        self.assertEqual([s['spec'] for s in out['specs']], ['SPEC-001'])
        self.assertEqual(out['files'], ['src/a.ts'])

    def test_deferred_with_commits_fails_with_the_remedy(self):
        specs = [S('SPEC-001', 'A', status='done', converge='pass'), S('SPEC-002', 'B')]
        r = Repo(self, specs, [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', [])])
        r.commit_spec('SPEC-001')
        defer(r, 'SPEC-002')
        r.commit_spec('SPEC-002')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 1)
        self.assertEqual({n['spec']: n['reason'] for n in out['notDone']},
                         {'SPEC-002': 'SPEC-002 was deferred but has commits: undefer it, approve it, then execute'})

    def test_no_done_spec_fails(self):
        r = Repo(self, [S('SPEC-001', 'A'), S('SPEC-002', 'B')], [('A', ['SPEC-001'], 'default', []), ('B', ['SPEC-002'], 'default', [])])
        defer(r, 'SPEC-001'); defer(r, 'SPEC-002')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 1)
        self.assertTrue(any(e.startswith('no spec is done') for e in out['errors']), out)
        self.assertEqual(out['notDone'], [])

    def test_report_template_has_deferred_section(self):
        md = open(os.path.join(ROOT, 'skills', 'finalize', 'SKILL.md')).read()
        sec = md.split('## Deferred specs', 1)[1].split('\n## ', 1)[0]
        self.assertIn('Omit this section when `deferred` is empty', sec)
        self.assertIn('| Spec | Title | Reason |', sec)

    def test_defaults_without_config(self):
        r = Repo(self, [S('SPEC-001', 'A', status='done', converge='pass', review='')], [('A', ['SPEC-001'], 'default', [])])
        r.commit_spec('SPEC-001', path='src/core/a.ts')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 0)
        self.assertEqual([x['type'] for x in out['groups']], ['general-purpose'])
        self.assertEqual(out['highRisk'], [])

    def test_invalid_config(self):
        r = Repo(self, [S('SPEC-001', 'A', status='done', converge='pass')], [('A', ['SPEC-001'], 'default', [])], cfg='[')
        r.commit_spec('SPEC-001')
        code, out = r.run(GATE, r.item)
        self.assertEqual(code, 1)
        self.assertTrue(out['errors'][0].startswith('.claude/speclane.json is not valid JSON'))


if __name__ == '__main__':
    unittest.main()
