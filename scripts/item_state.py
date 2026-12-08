#!/usr/bin/env python3
"""speclane item state: which phase a work item is in, and who it is waiting on.

Read-only: it writes nothing and runs no exit checks. The only commands it runs are git and
execute's state script without --write (extracted at runtime from skills/execute/SKILL.md, so
the spec rules live in one place).

Design: docs/work-item-flows/design.md §3-§4 and ADR-0001..0003.
- A flow is an ordered subset of LIBRARY, chosen by the item's `type` (README frontmatter).
  An item with no type uses the internal `legacy` profile (every v5 item, and items made by
  /speclane:init until /speclane:new exists).
- Phases of kind `record` pass when phases/<phase>.md says `exit: pass`. Records are written
  once by /speclane:next and never re-checked here.
- Phases of kind `derived` (spec, approve, execute) pass when the spec files say so, using
  the statuses execute's state script reconciles from `Spec:` trailers.

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/item_state.py <item-dir>    one item; path relative to the repo root, or absolute
  python3 -I scripts/item_state.py --all         every item under {workDir}/items/
Prints JSON. Exit 0 when the state was worked out (whatever it is), 1 on a usage or config error.
"""
import json
import os
import re
import subprocess
import sys

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXECUTE_SKILL = os.path.join(PLUGIN_ROOT, 'skills', 'execute', 'SKILL.md')

# (phase, kind, actor, output keys a record must carry), in canonical order (ADR-0002).
LIBRARY = [
    ('intake',          'record',  'human', ['type', 'ask', 'source']),
    ('diagnose',        'record',  'agent', ['observed', 'expected', 'root_cause', 'confidence', 'test_plan']),
    ('investigate',     'record',  'agent', ['question', 'answer', 'facts']),
    ('decide',          'record',  'human', ['files']),
    ('review',          'record',  'agent', ['report']),
    ('spec',            'derived', 'agent', []),
    ('approve',         'derived', 'human', []),
    ('execute',         'derived', 'agent', []),
    ('finalize',        'record',  'agent', ['verdict', 'report']),
    ('deploy',          'record',  'human', ['sha', 'env', 'how']),
    ('verify-deployed', 'record',  'agent', ['checks', 'result']),
    ('report',          'record',  'agent', ['path']),
]
PHASES = {p: dict(kind=k, actor=a, keys=keys) for p, k, a, keys in LIBRARY}
ORDER = [p for p, *_ in LIBRARY]

FLOWS = {
    'feature':  ['intake', 'decide', 'review', 'spec', 'approve', 'execute', 'finalize', 'deploy', 'verify-deployed'],
    'bug':      ['intake', 'diagnose', 'spec', 'approve', 'execute', 'finalize', 'deploy', 'verify-deployed'],
    'refactor': ['intake', 'decide', 'spec', 'approve', 'execute', 'finalize'],   # provisional (ADR-0001)
    'chore':    ['intake', 'spec', 'approve', 'execute'],
    'spike':    ['intake', 'investigate', 'report'],                              # provisional (ADR-0001)
    'legacy':   ['spec', 'approve', 'execute', 'finalize'],                       # internal: items with no type
}
SPEC_SHAPE = {'bug': 2, 'chore': 1}   # bug: test-first, SPEC-001 + SPEC-002 (ADR-0004)
# The spec phase is yours where specs come from /speclane:init (disable-model-invocation: only you can start it);
# for bug and chore, /speclane:next drafts them (design §3.2, §4.5).
SPEC_BY_HUMAN = {'feature', 'refactor', 'legacy'}
MAX_ATTEMPTS = 2                       # failed attempts of a recorded agent phase before the item is blocked (design §3.1)
RUN_DEFAULT = {'chore': 'until-waiting'}
HUMAN_HINT = {
    'intake': 'confirm the type',
    'decide': 'accept the ADRs and close the questions that block delivery',
    'spec': 'run /speclane:init {slug}',
    'approve': 'set status: approved in each draft spec: {ids}',
    'deploy': 'deploy, then record sha, env and how',
}
# Past approval: blocked and skipped specs were approved before execute moved them (runbook State).
LATER = ('approved', 'committed', 'done', 'blocked', 'skipped')


class Error(Exception):
    pass


# ----------------------------------------------------------------------------- frontmatter
def parse_fm(text):
    """A YAML subset: `key: value`, and one level of `key:` + indented `sub: value`.

    Quoted values keep '#'; `{}` is an empty map; quotes around keys are dropped. A block scalar
    (`key: |` or `key: >`) is skipped with its indented lines, so text inside it can never set a key.
    Anything else nested is ignored rather than guessed at.
    """
    m = re.match(r'^\ufeff?---[ \t]*\n(.*?)\n---[ \t]*(\n|$)', text or '', re.S)
    if not m:
        return {}
    out, cur, skip = {}, None, False
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        indented = line[:1] in (' ', '\t')
        if indented and skip:
            continue
        skip = False
        if indented:
            if cur is not None:
                k, _, v = line.strip().partition(':')
                out[cur][_key(k)] = _value(v)
            continue
        k, _, v = line.partition(':')
        k, v = _key(k), v.strip()
        if v in ('|', '>', '|-', '>-', '|+', '>+') or re.match(r'^[|>][-+]?\s+#', v):
            out[k], cur, skip = None, None, True
        elif v == '' or v.startswith('#'):
            out[k], cur = {}, k
        elif re.match(r'^\{\s*\}(\s+#.*)?$', v):
            out[k], cur = {}, None
        else:
            out[k], cur = _value(v), None
    return out


def _key(k):
    return k.strip().strip('"\'')


def _value(v):
    v = v.strip()
    q = re.match(r'(["\'])((?:\\.|(?!\1).)*)\1', v)
    if q:
        return q.group(2)
    v = re.sub(r'\s+#.*$', '', v).strip()
    return None if v in ('', 'null', '~') else v


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


# ----------------------------------------------------------------------------- repo + config
def repo_root():
    r = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
    if r.returncode:
        raise Error('not inside a git repository')
    return r.stdout.strip()


def load_config(root):
    raw = read(os.path.join(root, '.claude', 'speclane.json'))
    try:
        cfg = json.loads(raw) if raw else {}
    except ValueError as e:
        raise Error(f'.claude/speclane.json is not valid JSON: {e}')
    if not isinstance(cfg, dict):
        raise Error('.claude/speclane.json: must be a JSON object')
    work_dir = cfg.get('workDir', '.claude/work')
    if not isinstance(work_dir, str) or not work_dir:
        raise Error('workDir: must be a non-empty string')
    flows = cfg.get('flows')
    flows = {} if flows is None else flows
    if not isinstance(flows, dict):
        raise Error('flows: must map type -> settings')
    for typ, f in flows.items():
        if not isinstance(f, dict):
            raise Error(f'flows.{typ}: must be an object with waive and/or run')
        if typ not in FLOWS or typ == 'legacy':
            raise Error(f'flows.{typ}: unknown type (one of {", ".join(t for t in FLOWS if t != "legacy")})')
        for k in f:
            if k not in ('waive', 'run'):
                raise Error(f'flows.{typ}.{k}: unknown setting (only waive and run)')
        if f.get('run') not in (None, 'one-phase', 'until-waiting'):
            raise Error(f'flows.{typ}.run: must be one-phase or until-waiting')
        check_waivers(f.get('waive') or {}, typ, f'flows.{typ}.waive')
    return dict(workDir=work_dir, flows=flows)


def check_waivers(w, typ, where):
    if not isinstance(w, dict):
        raise Error(f'{where}: must map phase -> reason')
    for ph, reason in w.items():
        if ph not in FLOWS[typ]:
            raise Error(f'{where}: {ph} is not a phase of the {typ} flow')
        if not isinstance(reason, str) or not reason.strip():
            raise Error(f'{where}.{ph}: a waiver needs a reason (text)')


# ----------------------------------------------------------------------------- spec state (execute's state script)
def state_script():
    text = read(EXECUTE_SKILL)
    m = re.search(r"<<'PYEOF'\n(.*?)\nPYEOF", text or '', re.S)
    if not m:
        raise Error(f'state script not found in {EXECUTE_SKILL}')
    return m.group(1)


def spec_state(root, item_abs):
    """execute's state script, read-only. -> (exit code, parsed output)."""
    r = subprocess.run(['python3', '-I', '-', item_abs, os.path.dirname(EXECUTE_SKILL)],
                       input=state_script(), cwd=root, capture_output=True, text=True)
    try:
        return r.returncode, json.loads(r.stdout)
    except ValueError:
        raise Error(f'state script failed ({r.returncode}): {r.stderr.strip()[:300]}')


# ----------------------------------------------------------------------------- reconcile
def load_item(root, item_abs):
    readme = read(os.path.join(item_abs, 'README.md'))
    if readme is None:
        raise Error(f'{os.path.relpath(item_abs, root)}: no README.md (not a work item)')
    fm = parse_fm(readme)
    records = {}
    pdir = os.path.join(item_abs, 'phases')
    for f in sorted(os.listdir(pdir)) if os.path.isdir(pdir) else []:
        if f.endswith('.md'):
            r = parse_fm(read(os.path.join(pdir, f)))
            records[r.get('phase') or f[:-3]] = r
    questions = read(os.path.join(item_abs, 'questions.md')) or ''   # format provisional: phase 3 (/speclane:next) defines it
    rdir = os.path.join(item_abs, 'reports')
    validated = os.path.isdir(rdir) and any(re.match(r'validation-.*\.md$', f) for f in os.listdir(rdir))
    return dict(fm=fm, records=records, validated=validated,
                open_questions=re.findall(r'^\s*- \[ \] (Q\d+)\b', questions, re.M))


def spec_shape_problem(typ, specs, lanes):
    """None when the specs have the type's shape; otherwise what is wrong (design §3.2, ADR-0004)."""
    need = SPEC_SHAPE.get(typ)
    if not specs:
        return 'no specs yet'
    if need is not None and len(specs) != need:
        return f'{typ} items need {need} spec(s), found {len(specs)}'
    if typ == 'bug':
        a, b = sorted(specs)
        la, lb = specs[a]['lane'], specs[b]['lane']
        if la == lb or la not in (lanes.get(lb) or {}).get('deps', []):
            return f'bug items are test-first: {a} (the failing test) and {b} (the fix) in two lanes, {b}\'s lane depending on {a}\'s'
    return None


def derived_pass(phase, typ, specs, lanes=None):
    sts = [s['status'] for s in specs.values()]
    if phase == 'spec':
        return spec_shape_problem(typ, specs, lanes or {}) is None
    if not specs:
        return False
    if phase == 'approve':
        return all(st in LATER for st in sts)
    if phase == 'execute':
        return all(st == 'done' for st in sts)
    raise ValueError(phase)


def reconcile(root, item_abs, cfg):
    slug = os.path.basename(item_abs.rstrip('/'))
    it = load_item(root, item_abs)
    fm = it['fm']
    typ = fm.get('type') or 'legacy'
    out = dict(item=slug, path=os.path.relpath(item_abs, root), type=typ, phase=None, state=None, why='',
               waived={}, run=None, specs={}, errors=[], dirty=[])
    if typ not in FLOWS or typ == 'legacy' and fm.get('type'):
        raise Error(f'{slug}: unknown type {typ!r}')
    out['run'] = (cfg['flows'].get(typ) or {}).get('run') or RUN_DEFAULT.get(typ, 'one-phase')

    waivers = dict((cfg['flows'].get(typ) or {}).get('waive') or {})
    item_w = fm.get('waivers') or {}
    check_waivers(item_w, typ, f'{slug}: README waivers')
    waivers.update(item_w)
    out['waived'] = waivers

    if fm.get('state') == 'dropped':
        out.update(state='dropped', why=fm.get('dropped_reason') or '')
        return out

    specs, lanes = {}, {}
    if os.path.isdir(os.path.join(item_abs, 'specs')):
        code, st = spec_state(root, item_abs)
        if code == 1:
            out.update(state='error', errors=st.get('errors', []), why='spec pre-flight failed')
            return out
        specs = st.get('specs') or {}
        lanes = st.get('laneTable') or {}
        out['dirty'] = st.get('dirty', [])
    out['specs'] = {k: dict(status=v['status'], lane=v['lane'], converge=v.get('converge')) for k, v in specs.items()}

    for ph in FLOWS[typ]:
        if ph in waivers:
            continue
        p = PHASES[ph]
        if p['kind'] == 'derived':
            if derived_pass(ph, typ, specs, lanes):
                continue
        else:
            rec = it['records'].get(ph) or {}
            if rec.get('exit') == 'pass':
                continue
            # Legacy items predate records: today's /speclane:finalize leaves reports/validation-<date>.md.
            if ph == 'finalize' and typ == 'legacy' and it['validated']:
                continue
            attempt = int(rec['attempt']) if str(rec.get('attempt') or '').isdigit() else 1
            if rec.get('exit') == 'fail' and p['actor'] == 'agent' and attempt >= MAX_ATTEMPTS:
                out.update(phase=ph, state='blocked', why=f'{ph} failed {attempt} times: {rec.get("why") or "see its record"}')
                return finish(out, specs, it)
        out['phase'] = ph
        actor = 'human' if ph == 'spec' and typ in SPEC_BY_HUMAN else p['actor']
        if actor == 'human':
            drafts = ', '.join(k for k, s in specs.items() if s['status'] == 'draft')
            out.update(state='waiting-on-human', why=HUMAN_HINT.get(ph, '').format(slug=slug, ids=drafts or '-'))
        else:
            out['state'] = 'active'
        if ph == 'spec' and specs:
            out['why'] = spec_shape_problem(typ, specs, lanes) or out['why']
        return finish(out, specs, it)
    out.update(state='done')
    return finish(out, specs, it)


def finish(out, specs, it):
    """States that override the walk: a blocked spec, open questions, untestable criteria."""
    if out['state'] == 'done':
        return out
    blocked = [k for k, s in specs.items() if s['status'] == 'blocked']
    if blocked:
        reasons = '; '.join(f'{k}: {specs[k].get("blocked_reason") or "see its frontmatter"}' for k in blocked)
        out.update(state='blocked', why=f'spec blocked ({reasons}); to unblock, fix the cause, then set status: approved, rounds: 0')
        return out
    if out['state'] == 'blocked':
        return out
    if it['open_questions']:
        out.update(state='waiting-on-human', why=f'answer {", ".join(it["open_questions"])} in questions.md')
        return out
    untestable = [k for k, s in specs.items() if s['status'] == 'committed' and str(s.get('converge') or '').startswith('untestable')]
    if untestable:
        out.update(state='waiting-on-human',
                   why=f'untestable criteria in {", ".join(untestable)}: check by hand and set status: done, converge: manual, or rewrite')
    return out


# ----------------------------------------------------------------------------- CLI
def main(argv):
    if len(argv) != 1 or argv[0] in ('-h', '--help'):
        print(__doc__.strip(), file=sys.stderr)
        return 1
    try:
        root = repo_root()
        cfg = load_config(root)
        if argv[0] == '--all':
            base = os.path.join(root, cfg['workDir'], 'items')
            names = sorted(n for n in os.listdir(base) if os.path.isfile(os.path.join(base, n, 'README.md'))) if os.path.isdir(base) else []
            res = []
            for n in names:
                try:
                    res.append(reconcile(root, os.path.join(base, n), cfg))
                except Error as e:
                    res.append(dict(item=n, state='error', errors=[str(e)]))
            print(json.dumps(dict(items=res), indent=1))
            return 0
        item = argv[0] if os.path.isabs(argv[0]) else os.path.join(root, argv[0])
        print(json.dumps(reconcile(root, os.path.normpath(item), cfg), indent=1))
        return 0
    except Error as e:
        print(json.dumps(dict(state='error', errors=[str(e)]), indent=1))
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
