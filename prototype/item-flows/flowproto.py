"""Prototype: work-item flow state engine (docs/work-item-flows, design §3-§4, §10).

Throwaway code to settle the state rules the second PR #1 review flagged, by running them:
which phases need records, how human phases advance, legacy items, redo/unblock, and an
inbox across branches. It is NOT wired into the skills, and it models spec statuses from
spec frontmatter only (no Spec: trailer reconcile). See FINDINGS.md for what it showed.

Model
- A flow is an ordered subset of LIBRARY. Each phase has a kind:
    record  - passes when phases/<phase>.md says `exit: pass` (written once, by next)
    derived - passes when a predicate over spec files / README holds (no record at all)
- An agent phase's work is simulated by a callback that returns its output keys.
- A human phase never runs work: next evaluates its check, and on a pass writes the record.
"""
import os
import re
import subprocess

LIBRARY = ['intake', 'diagnose', 'spec', 'approve', 'implement', 'converge', 'finalize', 'deploy', 'verify-deployed']

# phase -> (kind, actor, required output keys)
PHASES = {
    'intake':          ('record',  'human', ['type', 'ask']),
    'diagnose':        ('record',  'agent', ['observed', 'expected', 'root_cause', 'confidence', 'test_plan']),
    'spec':            ('derived', 'agent', []),   # passes when specs/ holds the flow's spec shape
    'approve':         ('derived', 'human', []),   # every spec approved or later
    'implement':       ('derived', 'agent', []),   # every spec committed or later
    'converge':        ('derived', 'agent', []),   # every spec done
    'finalize':        ('record',  'agent', ['verdict']),
    'deploy':          ('record',  'human', ['sha', 'env', 'how']),
    'verify-deployed': ('record',  'agent', ['checks', 'result']),
}

FLOWS = {
    'bug':    ['intake', 'diagnose', 'spec', 'approve', 'implement', 'converge', 'finalize', 'deploy', 'verify-deployed'],
    'chore':  ['intake', 'spec', 'approve', 'implement', 'converge'],
    'legacy': ['spec', 'approve', 'implement', 'converge', 'finalize'],
}
RUN_UNTIL_WAITING = {'chore'}
SPEC_SHAPE = {'bug': 2, 'chore': 1}  # specs the drafter must produce (bug: test-first, ADR-0004)
MAX_ATTEMPTS = 2
ORDER = {'draft': 0, 'approved': 1, 'committed': 2, 'done': 3}  # blocked / skipped handled separately


# ----------------------------------------------------------------------------- tiny frontmatter
def parse_fm(text):
    """Flat `key: value` frontmatter plus one level of `key:` + indented `sub: value` maps."""
    m = re.match(r'^---\n(.*?)\n---\n?', text, re.S)
    if not m:
        return {}
    out, cur = {}, None
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if line.startswith('  ') and cur is not None:
            k, _, v = line.strip().partition(':')
            out[cur][k.strip()] = v.strip().strip('"')
            continue
        k, _, v = line.partition(':')
        v = re.sub(r'\s+#.*$', '', v).strip().strip('"')
        if v == '':
            out[k.strip()] = {}
            cur = k.strip()
        else:
            out[k.strip()] = v
            cur = None
    return out


def dump_fm(d, body=''):
    lines = ['---']
    for k, v in d.items():
        if isinstance(v, dict):
            lines.append(f'{k}:')
            lines += [f'  {sk}: "{sv}"' for sk, sv in v.items()]
        else:
            lines.append(f'{k}: {v}')
    return '\n'.join(lines + ['---', body]).rstrip('\n') + '\n'


def read_text(p):
    with open(p) as f:
        return f.read()


def write_text(p, s):
    with open(p, 'w') as f:
        f.write(s)


# ----------------------------------------------------------------------------- readers
class FsReader:
    """Reads an item from the working tree."""
    def __init__(self, root):
        self.root = root

    def read(self, rel):
        p = os.path.join(self.root, rel)
        return read_text(p) if os.path.isfile(p) else None

    def ls(self, rel):
        p = os.path.join(self.root, rel)
        return sorted(os.listdir(p)) if os.path.isdir(p) else []


class GitReader:
    """Reads an item from a branch with `git show`, without checking anything out."""
    def __init__(self, root, ref):
        self.root, self.ref = root, ref

    def _git(self, *a):
        r = subprocess.run(['git', *a], cwd=self.root, capture_output=True, text=True)
        return r.stdout if r.returncode == 0 else None

    def read(self, rel):
        return self._git('show', f'{self.ref}:{rel}')

    def ls(self, rel):
        out = self._git('ls-tree', '--name-only', f'{self.ref}:{rel}')
        return sorted(out.split()) if out else []


# ----------------------------------------------------------------------------- reconcile (read-only)
def load(reader, item_rel):
    readme = reader.read(f'{item_rel}/README.md') or ''
    fm = parse_fm(readme)
    typ = fm.get('type') or 'legacy'
    specs = {}
    for f in reader.ls(f'{item_rel}/specs'):
        if f.endswith('.md'):
            s = parse_fm(reader.read(f'{item_rel}/specs/{f}') or '')
            specs[s.get('id', f[:-3])] = s
    records = {}
    for f in reader.ls(f'{item_rel}/phases'):
        if f.endswith('.md'):
            r = parse_fm(reader.read(f'{item_rel}/phases/{f}') or '')
            records[r.get('phase', f[:-3])] = r
    qs = reader.read(f'{item_rel}/questions.md') or ''
    open_qs = re.findall(r'^- \[ \] (Q\d+):', qs, re.M)
    return dict(type=typ, fm=fm, specs=specs, records=records, open_questions=open_qs)


def derived_pass(phase, it):
    specs = it['specs'].values()
    sts = [s.get('status') for s in specs]
    if phase == 'spec':
        need = SPEC_SHAPE.get(it['type'])
        return bool(specs) and (need is None or len(specs) == need)
    if not specs:
        return False
    if phase == 'approve':
        return all(st in ('approved', 'committed', 'done') for st in sts)
    if phase == 'implement':
        return all(st in ('committed', 'done') for st in sts)
    if phase == 'converge':
        return all(st == 'done' for st in sts)
    raise ValueError(phase)


def reconcile(it, settings=None):
    """-> dict(phase, state, why). Pure: reads `it`, runs no checks or commands."""
    settings = settings or {}
    if it['fm'].get('state') == 'dropped':
        return dict(phase=None, state='dropped', why=it['fm'].get('dropped_reason', ''))
    waivers = {**settings.get('waive', {}).get(it['type'], {}), **(it['fm'].get('waivers') or {})}
    if any(s.get('status') == 'blocked' for s in it['specs'].values()):
        b = [k for k, s in it['specs'].items() if s.get('status') == 'blocked']
        return dict(phase='converge', state='blocked', why=f'spec blocked: {", ".join(b)}')
    for ph in FLOWS[it['type']]:
        if ph in waivers:
            continue
        kind, actor, _ = PHASES[ph]
        if kind == 'derived':
            if derived_pass(ph, it):
                continue
        else:
            rec = it['records'].get(ph)
            if rec and rec.get('exit') == 'pass':
                continue
            if rec and rec.get('exit') == 'fail' and int(rec.get('attempt', 1)) >= MAX_ATTEMPTS:
                return dict(phase=ph, state='blocked', why=f'{ph} failed {rec["attempt"]} times: {rec.get("why", "")}')
        if it['open_questions']:
            return dict(phase=ph, state='waiting-on-human', why=f'answer {", ".join(it["open_questions"])} in questions.md')
        untestable = [k for k, s in it['specs'].items() if str(s.get('converge', '')).startswith('untestable')]
        if ph == 'converge' and untestable:
            return dict(phase=ph, state='waiting-on-human', why=f'untestable criteria in {", ".join(untestable)}: set converge: manual or rewrite')
        state = 'waiting-on-human' if actor == 'human' else 'active'
        return dict(phase=ph, state=state, why=HUMAN_HINT.get(ph, '') if actor == 'human' else '')
    return dict(phase=None, state='done', why='')


HUMAN_HINT = {
    'intake': 'confirm the type',
    'approve': 'set status: approved in each spec',
    'deploy': 'deploy, then record sha/env/how',
}


# ----------------------------------------------------------------------------- next (writes + commits)
def git(root, *a):
    return subprocess.run(['git', *a], cwd=root, capture_output=True, text=True, check=True).stdout


def write_record(root, item_rel, phase, exit_, by, outputs, attempt=1, why=''):
    head = git(root, 'rev-parse', '--short', 'HEAD').strip()
    d = dict(phase=phase, exit=exit_, at=head, checked_by=by, attempt=attempt)
    if why:
        d['why'] = why
    d.update(outputs)
    rel = f'{item_rel}/phases/{phase}.md'
    os.makedirs(os.path.join(root, item_rel, 'phases'), exist_ok=True)
    write_text(os.path.join(root, rel), dump_fm(d))
    git(root, 'add', '--', rel)
    git(root, 'commit', '-q', '--only', '-m', f'chore(items): {os.path.basename(item_rel)} {phase} {exit_}', '--', rel)


def current_branch(root):
    return git(root, 'rev-parse', '--abbrev-ref', 'HEAD').strip()


def next_(root, item_rel, agents, human=None, settings=None):
    """One /speclane:next call. agents: {phase: fn(it) -> outputs dict | None}. human: {phase: fn(it) -> outputs | None}
    (what the human already did, observed from files/chat). Returns list of (phase, result) steps taken and the final state."""
    human = human or {}
    win = inbox_winner(root, item_rel)
    if win and win != current_branch(root):
        return [], dict(phase=None, state='elsewhere', why=f'the furthest copy is on branch {win}; run next there')
    steps = []
    while True:
        it = load(FsReader(root), item_rel)
        st = reconcile(it, settings)
        ph = st['phase']
        if st['state'] in ('done', 'dropped', 'blocked') or (st['state'] == 'waiting-on-human' and PHASES.get(ph, ('', 'agent'))[1] != 'human'):
            return steps, st
        kind, actor, keys = PHASES[ph]
        if actor == 'human':
            # Blocker-1 fix: evaluate the human phase's check before declaring "waiting".
            if kind == 'derived':
                return steps, st  # derived human phases (approve) pass by themselves once you act
            outputs = (human.get(ph) or (lambda _it: None))(it)
            if outputs and all(k in outputs for k in keys):
                write_record(root, item_rel, ph, 'pass', 'human', outputs)
                steps.append((ph, 'pass (human)'))
                continue
            return steps, st
        # agent phase (record or derived): run its work once
        out = agents[ph](it)
        if kind == 'record':
            prev = it['records'].get(ph)
            attempt = int(prev['attempt']) + 1 if prev and prev.get('exit') == 'fail' else 1
            ok = bool(out) and all(k in out for k in keys)
            write_record(root, item_rel, ph, 'pass' if ok else 'fail', f'agent:{ph}',
                         {k: v for k, v in (out or {}).items() if k in keys}, attempt,
                         '' if ok else f'missing keys: {[k for k in keys if k not in (out or {})]}')
            steps.append((ph, 'pass' if ok else f'fail (attempt {attempt})'))
        else:
            steps.append((ph, 'ran'))  # derived: its effect shows in spec files (e.g. execute committed specs)
        if it['type'] not in RUN_UNTIL_WAITING:
            it2 = load(FsReader(root), item_rel)
            return steps, reconcile(it2, settings)


def redo(root, item_rel, phase):
    """Delete the record for `phase` and every later recorded phase, in one commit."""
    it = load(FsReader(root), item_rel)
    flow = FLOWS[it['type']]
    later = flow[flow.index(phase):]
    rels = [f'{item_rel}/phases/{p}.md' for p in later if p in it['records']]
    if not rels:
        return []
    git(root, 'rm', '-q', '--', *rels)
    git(root, 'commit', '-q', '-m', f'chore(items): {os.path.basename(item_rel)} redo from {phase}', '--', *rels)
    return [os.path.basename(r)[:-3] for r in rels]


def new(root, item_rel, typ, ask, confirmed=True, waivers=None):
    """/speclane:new: create the item. Intake asks you to confirm the type in the same call, so the
    intake record is written here (checked_by: human) when you confirmed."""
    os.makedirs(os.path.join(root, item_rel), exist_ok=True)
    fm = {'type': typ}
    if waivers:
        fm['waivers'] = waivers
    rel = f'{item_rel}/README.md'
    write_text(os.path.join(root, rel), dump_fm(fm, f'# {ask}\n'))
    git(root, 'add', '--', rel)
    git(root, 'commit', '-q', '-m', f'chore(items): new {os.path.basename(item_rel)}', '--', rel)
    if confirmed:
        write_record(root, item_rel, 'intake', 'pass', 'human', {'type': typ, 'ask': ask})


# ----------------------------------------------------------------------------- inbox across branches
def furthest(st, typ):
    if st['state'] == 'done':
        return 10_000
    flow = FLOWS[typ]
    return flow.index(st['phase']) if st['phase'] in flow else -1


def scan(root, items_dir):
    """{slug: [(branch, state, rank)]} over every local branch."""
    branches = git(root, 'for-each-ref', '--format=%(refname:short)', 'refs/heads').split()
    found = {}
    for b in branches:
        r = GitReader(root, b)
        for slug in r.ls(items_dir):
            it = load(r, f'{items_dir}/{slug}')
            st = reconcile(it)
            found.setdefault(slug, []).append((b, st, furthest(st, it['type'])))
    return found


def inbox_winner(root, item_rel):
    items_dir, slug = os.path.split(item_rel)
    copies = scan(root, items_dir).get(slug, [])
    if not copies:
        return None
    cur = current_branch(root)
    best = max(r for _, _, r in copies)
    tops = [b for b, _, r in copies if r == best]
    return cur if cur in tops else tops[0]


def inbox(root, items_dir):
    rows = []
    cur = current_branch(root)
    for slug, copies in scan(root, items_dir).items():
        best = max(r for _, _, r in copies)
        b, st, _ = next((c for c in copies if c[2] == best and c[0] == cur), None) or next(c for c in copies if c[2] == best)
        rows.append((0 if st['state'] == 'waiting-on-human' else 1 if st['state'] == 'active' else 2, slug, b, st))
    return [(slug, b, st) for _, slug, b, st in sorted(rows)]
