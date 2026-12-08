#!/usr/bin/env python3
"""speclane item records: the only writer of a work item's `phases/<phase>.md` records.

Every change is committed at once with `git commit --only -- <its own files>`, so nothing else in
the tree or index is touched, and records stay what ADR-0003 says they are: committed, written once,
never re-checked by item_state.py. Writes go through this script (not the Write/Edit tools), so a
workDir under .claude/ asks for no approval (design N6).

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/item_records.py write <item-dir> <phase> [--fail] [--by WHO] [--why TEXT] [key=value ...]
      record a recorded phase's result. `attempt` counts up after a `fail` record.
  python3 -I scripts/item_records.py human <item-dir>
      if the item's current phase is a recorded human phase you have already done, record it.
      Today that is `intake`: done when the README sets `type`.
  python3 -I scripts/item_records.py redo <item-dir> <phase>
      delete that phase's record and every later record of the item's flow, in one commit.
      Refused for derived phases (spec, approve, execute): they keep no record.
Prints JSON. Exit 0 on success (including "nothing to do"), 1 on an error.
"""
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import item_state as st  # noqa: E402


def git(root, *a):
    r = subprocess.run(['git', *a], cwd=root, capture_output=True, text=True)
    if r.returncode:
        raise st.Error(f'git {a[0]} failed: {r.stderr.strip()[:300]}')
    return r.stdout


def quote(v):
    v = str(v).replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ')
    return f'"{v}"'


def resolve(root, item):
    path = os.path.normpath(item if os.path.isabs(item) else os.path.join(root, item))
    if not os.path.isfile(os.path.join(path, 'README.md')):
        raise st.Error(f'{os.path.relpath(path, root)}: no README.md (not a work item)')
    return path


def item_type(item_abs):
    return st.parse_fm(st.read(os.path.join(item_abs, 'README.md'))).get('type') or 'legacy'


def commit(root, paths, msg):
    """Stage and commit exactly these paths; anything else in the tree or index is left alone."""
    rel = [os.path.relpath(p, root) for p in paths]
    git(root, 'add', '--', *rel)
    git(root, 'commit', '-q', '--only', '-m', msg, '--', *rel)
    return git(root, 'rev-parse', '--short', 'HEAD').strip()


def write(root, item_abs, phase, ok=True, by='agent', why=None, outputs=None):
    outputs = outputs or {}
    typ = item_type(item_abs)
    if phase not in st.PHASES:
        raise st.Error(f'unknown phase {phase!r}')
    if st.PHASES[phase]['kind'] != 'record':
        raise st.Error(f'{phase} keeps no record: it is worked out from the spec files')
    if phase not in st.FLOWS[typ]:
        raise st.Error(f'{phase} is not a phase of the {typ} flow')
    missing = [k for k in st.PHASES[phase]['keys'] if k not in outputs]
    if ok and missing:
        raise st.Error(f'{phase}: a pass record needs {", ".join(missing)}')
    path = os.path.join(item_abs, 'phases', f'{phase}.md')
    prev = st.parse_fm(st.read(path)) if os.path.isfile(path) else {}
    if prev.get('exit') == 'pass':
        raise st.Error(f'{phase} already passed: records are written once (use redo to run it again)')
    attempt = (int(prev['attempt']) + 1 if str(prev.get('attempt') or '').isdigit() else 2) if prev.get('exit') == 'fail' else 1
    head = git(root, 'rev-parse', '--short', 'HEAD').strip()
    lines = ['---', f'phase: {phase}', f'exit: {"pass" if ok else "fail"}', f'at: {head}',
             f'checked_by: {quote(by)}', f'attempt: {attempt}']
    if why:
        lines.append(f'why: {quote(why)}')
    lines += [f'{k}: {quote(v)}' for k, v in outputs.items() if re.match(r'^[a-z_]+$', k)]
    for k in (k for k in outputs if not re.match(r'^[a-z_]+$', k)):
        print(f'warning: output key {k!r} dropped: keys are lower_snake_case', file=sys.stderr)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as f:
        f.write('\n'.join(lines + ['---', '']))
    sha = commit(root, [path], f'chore(items): {os.path.basename(item_abs)} {phase} {"pass" if ok else "fail"}')
    return dict(recorded=phase, exit='pass' if ok else 'fail', attempt=attempt, commit=sha)


def human(root, item_abs):
    cfg = st.load_config(root)
    s = st.reconcile(root, item_abs, cfg)
    if s.get('state') != 'waiting-on-human' or s.get('phase') != 'intake':
        return dict(recorded=None, phase=s.get('phase'), state=s.get('state'))
    far = st.elsewhere(root, s)
    if far:                                     # recording here would fork the item's records
        return dict(recorded=None, phase='intake', state='waiting-on-human', elsewhere=far)
    readme = st.read(os.path.join(item_abs, 'README.md')) or ''
    fm = st.parse_fm(readme)
    if not fm.get('type'):
        return dict(recorded=None, phase='intake', state='waiting-on-human')
    title = re.search(r'^#\s+(.+)$', readme, re.M)
    return write(root, item_abs, 'intake', by='human', outputs=dict(
        type=fm['type'], ask=(title.group(1).strip() if title else os.path.basename(item_abs)), source=fm.get('issue') and f'#{fm["issue"]}' or 'README'))


def redo(root, item_abs, phase):
    typ = item_type(item_abs)
    flow = st.FLOWS[typ]
    if phase not in flow:
        raise st.Error(f'{phase} is not a phase of the {typ} flow')
    if st.PHASES[phase]['kind'] != 'record':
        raise st.Error(f'{phase} keeps no record, so there is nothing to redo. A blocked spec unblocks as the runbook says: '
                       f'fix the cause, then set status: approved, rounds: 0 and clear blocked_reason in its frontmatter')
    if typ == 'legacy' and phase == 'finalize':
        raise st.Error('a legacy item keeps no finalize record: its reports/validation-*.md counts instead. '
                       'To finalize again, run /speclane:finalize directly (it writes a new report)')
    gone = [os.path.join(item_abs, 'phases', f'{p}.md') for p in flow[flow.index(phase):]]
    gone = [p for p in gone if os.path.isfile(p)]
    if not gone:
        return dict(removed=[])
    tracked = [p for p in gone if subprocess.run(['git', 'ls-files', '--error-unmatch', '--', p], cwd=root, capture_output=True).returncode == 0]
    for p in set(gone) - set(tracked):
        os.remove(p)
    sha = None
    if tracked:
        rel = [os.path.relpath(p, root) for p in tracked]
        git(root, 'rm', '-q', '--', *rel)
        git(root, 'commit', '-q', '--only', '-m', f'chore(items): {os.path.basename(item_abs)} redo from {phase}', '--', *rel)
        sha = git(root, 'rev-parse', '--short', 'HEAD').strip()
    return dict(removed=[os.path.basename(p)[:-3] for p in gone], commit=sha)


def main(argv):
    if len(argv) < 2 or argv[0] not in ('write', 'human', 'redo'):
        print(__doc__.strip(), file=sys.stderr)
        return 1
    try:
        root = st.repo_root()
        item_abs = resolve(root, argv[1])
        if argv[0] == 'human':
            res = human(root, item_abs)
        elif argv[0] == 'redo':
            if len(argv) != 3:
                raise st.Error('usage: redo <item-dir> <phase>')
            res = redo(root, item_abs, argv[2])
        else:
            if len(argv) < 3:
                raise st.Error('usage: write <item-dir> <phase> [--fail] [--by WHO] [--why TEXT] [key=value ...]')
            ok, by, why, outputs, rest = True, 'agent', None, {}, argv[3:]
            while rest:
                a = rest.pop(0)
                if a == '--fail':
                    ok = False
                elif a in ('--by', '--why') and rest:
                    v = rest.pop(0)
                    by, why = (v, why) if a == '--by' else (by, v)
                elif '=' in a:
                    k, v = a.split('=', 1)
                    outputs[k] = v
                else:
                    raise st.Error(f'unexpected argument {a!r}')
            res = write(root, item_abs, argv[2], ok, by, why, outputs)
        print(json.dumps(res, indent=1))
        return 0
    except st.Error as e:
        print(json.dumps(dict(errors=[str(e)]), indent=1))
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
