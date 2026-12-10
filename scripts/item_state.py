#!/usr/bin/env python3
"""speclane item state: which phase a work item is in, and who it is waiting on.

Read-only: it writes nothing in a working tree, the index, refs or commits, and runs no exit
checks. The only commands it runs are git and execute's state script without --write (extracted
at runtime from skills/execute/SKILL.md, so the spec rules live in one place). --inbox, and the
other-branch check for one item, read a branch that no worktree holds through a temporary
detached worktree with only .claude/, {workDir}/ and docs/adr/ on disk (docs/adr/ so lead mode resolves
repo ADRs the same way there), no hooks and no LFS smudge, created and removed again (git's worktree
metadata is the only write). Such copies report `worktree: null`.

Design: docs/work-item-flows/design.md §3-§4, ADR-0001..0003 and ADR-0006 (lead mode).
- A flow is an ordered subset of the phase library in flows.json (ADR-0007), chosen by the item's `type` (README frontmatter).
  An item with no type uses the internal `legacy` profile (every v5 item, and items made by
  /speclane:init until /speclane:new exists).
- Phases of kind `record` pass when phases/<phase>.md says `exit: pass`. Records are written
  once by /speclane:next and never re-checked here.
- Phases of kind `derived` (spec, approve, execute) pass when the spec files say so, using
  the statuses execute's state script reconciles from `Spec:` trailers.

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/item_state.py <item-dir>    one item; path relative to the repo root, or absolute
  python3 -I scripts/item_state.py <item-dir> --timeline
                                                 one item plus `timeline`: phase times, runs and the wait split
                                                 read from HEAD (timeline(); computed only with this flag)
  python3 -I scripts/item_state.py --all         every item under {workDir}/items/ in this checkout
  python3 -I scripts/item_state.py --inbox       every item on every local branch; furthest copy wins
One item also reports `elsewhere` when a copy on another branch has got further.
Prints JSON. Exit 0 when the state was worked out (whatever it is), 1 on a usage or config error.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXECUTE_SKILL = os.path.join(PLUGIN_ROOT, 'skills', 'execute', 'SKILL.md')

FLOWS_FILE = os.path.join(PLUGIN_ROOT, 'flows.json')
# Past approval: blocked and skipped specs were approved before execute moved them (runbook State).
LATER = ('approved', 'committed', 'done', 'blocked', 'skipped')


class Error(Exception):
    pass


# ----------------------------------------------------------------------------- flows.json (ADR-0007)
# The phase library and the flows are data in flows.json. Behaviour stays here, in four registries.
# flows.json names entries of three of them (CHECKS, SHAPE_RULES, TYPE_RULES); a name no registry knows
# is a load error, so a new check is a plugin change. The fourth, LEAD_RULES (ADR-0006), is never named
# by flows.json: every lead rule runs for every type with `leadable` phases.
# Exit checks of derived phases: (type, specs, lanes) -> passed.
CHECKS = {
    'spec-shape':   lambda typ, specs, lanes: spec_shape_problem(typ, specs, lanes) is None,
    # A deferred spec is parked on purpose (plan Decision 18): past approval, and finished for execute.
    'all-approved': lambda typ, specs, lanes: bool(specs) and all(s['status'] in LATER + ('deferred',) for s in specs.values()),
    # Every spec done or deferred (ADR-0007 decision 3, extended in place), and at least one done: an item
    # with nothing built never reaches finalize.
    'all-done':     lambda typ, specs, lanes: (all(s['status'] in ('done', 'deferred') for s in specs.values())
                                               and any(s['status'] == 'done' for s in specs.values())),
}
# specShape.rule: (type, specs, lanes) -> None, or what is wrong. Runs once the spec count is right.
SHAPE_RULES = {'test-first-lanes': lambda typ, specs, lanes: test_first_lanes(typ, specs, lanes)}
# A type's rules: (phase, item) -> True when a record phase passes without its record.
TYPE_RULES = {'legacy-finalize-report': lambda ph, it: ph == 'finalize' and it['validated']}
KINDS, ACTORS, RUNS = ('record', 'derived'), ('human', 'agent'), ('one-phase', 'until-waiting')
PHASE_KEYS = {'name', 'kind', 'actor', 'keys', 'check', 'hint'}
TYPE_KEYS = {'phases', 'actors', 'specShape', 'run', 'rules', 'leadable', 'provisional', 'internal'}


def _strs(v):
    return isinstance(v, list) and all(isinstance(x, str) and x for x in v)


def load_flows(path):
    """flows.json -> dict(max_attempts, phases, order, flows, types, internal), validated (ADR-0007 decision 4)."""
    try:
        with open(path) as f:
            data = json.load(f)
    except OSError as e:
        raise Error(f'flows.json: cannot read {path}: {e}')
    except ValueError as e:
        raise Error(f'flows.json is not valid JSON: {e}')
    if not isinstance(data, dict) or set(data) != {'maxAttempts', 'phases', 'types'}:
        raise Error('flows.json: must be an object with exactly maxAttempts, phases and types')
    ma = data['maxAttempts']
    if not isinstance(ma, int) or isinstance(ma, bool) or ma < 1:
        raise Error('flows.json: maxAttempts must be a positive integer')
    rows = data['phases']
    if not isinstance(rows, list) or not rows:
        raise Error('flows.json: phases must be a non-empty list')
    phases, order = {}, []
    for i, r in enumerate(rows):
        where = f'flows.json: phases[{i}]'
        if not isinstance(r, dict) or not isinstance(r.get('name'), str) or not r['name']:
            raise Error(f'{where}: must be an object with a name')
        name = r['name']
        where = f'flows.json: phase {name}'
        if name in phases:
            raise Error(f'{where}: listed twice')
        if set(r) - PHASE_KEYS:
            raise Error(f'{where}: unknown field(s) {", ".join(sorted(set(r) - PHASE_KEYS))}')
        if r.get('kind') not in KINDS:
            raise Error(f'{where}: kind must be record or derived')
        if r.get('actor') not in ACTORS:
            raise Error(f'{where}: actor must be human or agent')
        if r['kind'] == 'derived':
            if 'keys' in r or not isinstance(r.get('check'), str) or r['check'] not in CHECKS:
                raise Error(f'{where}: a derived phase has a registered check ({", ".join(CHECKS)}) and no keys')
        elif 'check' in r or not _strs(r.get('keys')) or not r['keys']:
            raise Error(f'{where}: a record phase has keys (a non-empty list of names) and no check')
        if 'hint' in r and not isinstance(r['hint'], str):
            raise Error(f'{where}: hint must be text')
        phases[name] = dict(kind=r['kind'], actor=r['actor'], keys=list(r.get('keys', [])),
                            check=r.get('check'), hint=r.get('hint', ''))
        order.append(name)
    types = data['types']
    if not isinstance(types, dict) or not types:
        raise Error('flows.json: types must be a non-empty object')
    flows = {}
    for typ, t in types.items():
        where = f'flows.json: types.{typ}'
        if not isinstance(t, dict):
            raise Error(f'{where}: must be an object')
        if set(t) - TYPE_KEYS:
            raise Error(f'{where}: unknown field(s) {", ".join(sorted(set(t) - TYPE_KEYS))}')
        flow = t.get('phases')
        if not _strs(flow) or not flow:
            raise Error(f'{where}.phases: must be a non-empty list of phase names')
        for ph in flow:
            if ph not in phases:
                raise Error(f'{where}.phases: {ph} is not a library phase')
        idx = [order.index(ph) for ph in flow]
        if any(a >= b for a, b in zip(idx, idx[1:])):
            raise Error(f'{where}.phases: must follow the library order without repeats ({" · ".join(order)})')
        actors = t.get('actors', {})
        if not isinstance(actors, dict):
            raise Error(f'{where}.actors: must map phase -> human or agent')
        for ph, a in actors.items():
            if ph not in flow or a not in ACTORS:
                raise Error(f'{where}.actors.{ph}: must be a phase of the flow, set to human or agent')
        shape = t.get('specShape')
        if shape is not None:
            if not isinstance(shape, dict) or set(shape) - {'count', 'rule'} or not any(phases[ph]['check'] == 'spec-shape' for ph in flow):
                raise Error(f'{where}.specShape: an object with count and/or rule, on a type whose flow has a spec-shape phase')
            n = shape.get('count')
            if n is not None and (not isinstance(n, int) or isinstance(n, bool) or n < 1):
                raise Error(f'{where}.specShape.count: must be a positive integer')
            if 'rule' in shape and (not isinstance(shape['rule'], str) or shape['rule'] not in SHAPE_RULES):
                raise Error(f'{where}.specShape.rule: unknown rule {shape["rule"]!r} (one of {", ".join(SHAPE_RULES)})')
            if shape.get('rule') == 'test-first-lanes' and n != 2:
                raise Error(f'{where}.specShape: test-first-lanes needs count 2')
        if t.get('run', 'one-phase') not in RUNS:
            raise Error(f'{where}.run: must be one-phase or until-waiting')
        rules = t.get('rules', [])
        if not _strs(rules) or any(r not in TYPE_RULES for r in rules):
            raise Error(f'{where}.rules: unknown rule in {rules!r} (one of {", ".join(TYPE_RULES)})')
        leadable = t.get('leadable', [])
        if not _strs(leadable) or any(ph not in flow for ph in leadable):
            raise Error(f'{where}.leadable: must name phases of the {typ} flow, got {leadable!r}')
        for k in ('provisional', 'internal'):
            if not isinstance(t.get(k, False), bool):
                raise Error(f'{where}.{k}: must be true or false')
        flows[typ] = list(flow)
    internal = [typ for typ, t in types.items() if t.get('internal')]
    if len(internal) != 1:
        raise Error(f'flows.json: exactly one type must be internal (the flow of items with no type), found {len(internal)}')
    return dict(max_attempts=ma, phases=phases, order=order, flows=flows, types=types, internal=internal[0])


try:
    _F = load_flows(FLOWS_FILE)
except Error as _e:
    print(json.dumps(dict(state='error', errors=[str(_e)]), indent=1))
    sys.exit(1)
# The names item_records.py and item_status.py read (st.PHASES, st.FLOWS, st.ORDER) keep their shapes.
PHASES = _F['phases']           # phase -> {kind, actor, keys, check, hint}
ORDER = _F['order']             # canonical order (ADR-0002 decision 2)
FLOWS = _F['flows']             # type -> its phases, the internal type included
TYPES = _F['types']             # type -> its flows.json entry
INTERNAL = _F['internal']       # the flow of items with no `type` (every v5 item)
MAX_ATTEMPTS = _F['max_attempts']   # failed attempts of a recorded agent phase before the item is blocked (design §3.1)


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
        return re.sub(r'\\(.)', r'\1', q.group(2)) if q.group(1) == '"' else q.group(2)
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
            raise Error(f'flows.{typ}: must be an object with waive, run and/or lead')
        if typ not in FLOWS or typ == INTERNAL:
            raise Error(f'flows.{typ}: unknown type (one of {", ".join(t for t in FLOWS if t != INTERNAL)})')
        for k in f:
            if k not in ('waive', 'run', 'lead'):
                raise Error(f'flows.{typ}.{k}: unknown setting (only waive, run and lead)')
        if f.get('run') not in (None, 'one-phase', 'until-waiting'):
            raise Error(f'flows.{typ}.run: must be one-phase or until-waiting')
        if 'lead' in f:
            # ADR-0006: which types may be led is plugin data (flows.json `leadable`), never named here.
            if not TYPES[typ].get('leadable'):
                raise Error(f'flows.{typ}.lead: {typ} has no leadable phases (flows.json)')
            if not isinstance(f['lead'], bool):
                raise Error(f'flows.{typ}.lead: must be true or false')
        check_waivers(f.get('waive') or {}, typ, f'flows.{typ}.waive')
    # ADR-0005: only the type is checked here, so a typo in `board` never breaks the inbox, reconcile or a
    # record writer. outbox.board_config is the one strict reader (it warns and disables the board).
    board = cfg.get('board')
    if board is not None and not isinstance(board, dict):
        raise Error('board: must be an object with url (ADR-0005)')
    return dict(workDir=work_dir, flows=flows, board=board)


def check_waivers(w, typ, where):
    if not isinstance(w, dict):
        raise Error(f'{where}: must map phase -> reason')
    for ph, reason in w.items():
        if ph not in FLOWS[typ]:
            raise Error(f'{where}: {ph} is not a phase of the {typ} flow')
        if not isinstance(reason, str) or not reason.strip():
            raise Error(f'{where}.{ph}: a waiver needs a reason (text)')


# ----------------------------------------------------------------------------- doc-set entries (ADR-0006)
ADR_ID = re.compile(r'^ADR-(\d{4})$')


def resolve_entries(root, item_abs, value):
    """'docs/plan.md, ADR-0007' -> ([{'entry': str, 'path': abs_path}...], [unresolved entries]). Never raises.

    A path entry is relative to the item folder, normalised, and must be an existing file inside it.
    `ADR-NNNN` is the first sorted match of {item}/docs/**/NNNN-*.md, else {root}/docs/adr/NNNN-*.md.
    Entries that resolve to the same file collapse to one (the first spelling is kept)."""
    resolved, unresolved, seen = [], [], set()
    try:
        entries = [e.strip() for e in str(value or '').split(',')]
    except Exception:
        return [], [str(value)]
    for e in entries:
        if not e:
            continue
        try:
            path = _resolve_entry(root, item_abs, e)
        except Exception:
            path = None
        if path is None:
            unresolved.append(e)
        elif path not in seen:
            seen.add(path)
            resolved.append(dict(entry=e, path=path))
    return resolved, unresolved


def _resolve_entry(root, item_abs, e):
    m = ADR_ID.match(e)
    if m:
        n = m.group(1)
        found = []
        docs = os.path.join(item_abs, 'docs')
        for d, _, fs in os.walk(docs):
            found += [os.path.join(d, f) for f in fs if f.startswith(n + '-') and f.endswith('.md')]
        if not found:
            adr = os.path.join(root, 'docs', 'adr')
            found = [os.path.join(adr, f) for f in (os.listdir(adr) if os.path.isdir(adr) else [])
                     if f.startswith(n + '-') and f.endswith('.md') and os.path.isfile(os.path.join(adr, f))]
        return os.path.normpath(sorted(found)[0]) if found else None
    if os.path.isabs(e):
        return None
    base = os.path.realpath(item_abs)
    real = os.path.realpath(os.path.join(item_abs, e))
    if not real.startswith(base + os.sep) or not os.path.isfile(real):
        return None
    return os.path.normpath(os.path.join(item_abs, os.path.relpath(real, base)))


def is_adr(entry):
    """A resolved entry that is an ADR: named by id, or a NNNN-*.md file in an `adr` folder."""
    return bool(ADR_ID.match(entry['entry'])) or (
        re.match(r'^\d{4}-.+\.md$', os.path.basename(entry['path'])) is not None
        and os.path.basename(os.path.dirname(entry['path'])) == 'adr')


def _header(path):
    """The ADR's lines before its first `## ` heading."""
    text = read(path) or ''
    m = re.search(r'^## ', text, re.M)
    return text[:m.start()] if m else text


def adr_status(path):
    """First word of the ADR's `- **Status:**` header value ('Accepted', 'Proposed' ...), or None."""
    m = re.search(r'^- \*\*Status:\*\*[ \t]*([A-Za-z]+)', _header(path), re.M)
    return m.group(1) if m else None


def is_ask_tier(adr_path):
    """ADR-0006 Consequences: ask-tier only when a header line says `- **Tier:** ask`."""
    return re.search(r'^- \*\*Tier:\*\* ask\b', _header(adr_path), re.M) is not None


# ----------------------------------------------------------------------------- lead mode (ADR-0006)
def accepted_plan(resolved):
    """The one accepted file with a `## Specification Breakdown` table, or None (none, or several)."""
    plans = [e['path'] for e in resolved if re.search(r'^## Specification Breakdown[ \t]*$', read(e['path']) or '', re.M)]
    return plans[0] if len(plans) == 1 else None


def _decide(ctx):
    rec = ctx['records'].get('decide')
    if not rec:
        return 'no decide record'
    if rec.get('exit') != 'pass':
        return f'the decide record is exit: {rec.get("exit")}, not pass'
    if rec.get('accepted_by') != 'human':
        return 'the decide record has no accepted_by: human'
    return None


def _full_acceptance(ctx):
    rec = ctx['records'].get('decide') or {}
    files, bad_f = ctx['files']
    acc, bad_a = ctx['accepted']
    bad = bad_f + [b for b in bad_a if b not in bad_f]
    if bad:
        return f'unresolved entries in the decide record: {", ".join(bad)}'
    if not acc:
        return 'the decide record has no accepted_files'
    paths = {e['path'] for e in acc}
    missing = [e['entry'] for e in files if e['path'] not in paths]
    if missing or not rec.get('files'):
        return f'not every file is accepted: {", ".join(missing) or "files is empty"} (lead mode needs full acceptance)'
    return None


def _single_plan(ctx):
    if accepted_plan(ctx['accepted'][0]) is None:
        return 'no single accepted plan with a Specification Breakdown'
    return None


def _review_not_waived(ctx):
    if 'review' in FLOWS[ctx['typ']] and 'review' in ctx['waivers']:
        return 'lead mode needs a review record; review is waived for this item'
    return None


def _readme_pinned(ctx):
    root, item_abs = ctx['root'], ctx['item_abs']
    rel = os.path.relpath(item_abs, root).replace(os.sep, '/')
    code, sha = git_once(root, 'log', '-1', '--format=%H', '--', f'{rel}/phases/decide.md')
    if code or not sha.strip():
        return 'the decide record is not committed'
    code, then = git(root, 'show', f'{sha.strip()}:{rel}/README.md')
    if code:
        return 'README.md is missing at the decide commit'
    now, was = ctx['fm'], parse_fm(then)
    if (now.get('type'), now.get('waivers') or {}) != (was.get('type'), was.get('waivers') or {}):
        return 'README type or waivers changed since your acceptance'
    return None


# Every rule runs, in this order (never named by flows.json). (ctx) -> None, or why lead mode is off.
LEAD_RULES = {
    'decide-accepted-by-human': _decide,
    'full-acceptance': _full_acceptance,
    'single-accepted-plan': _single_plan,
    'review-not-waived': _review_not_waived,
    'readme-pinned': _readme_pinned,
}


def decide_sha(root, item_abs):
    """The commit that last touched {item}/phases/decide.md, or None."""
    code, sha = git_once(root, 'log', '-1', '--format=%H', '--', f'{_rel(root, item_abs)}/phases/decide.md')
    return sha.strip() if code == 0 and sha.strip() else None


def settled_adr(root, path, accepted_paths, sha):
    """An ask-tier ADR you accepted (its path is an accepted_files entry's) that is unchanged since the decide commit.

    `git diff --quiet <sha> -- <rel>` compares with the working tree, so committed and uncommitted edits both count."""
    if not sha or not path:
        return False
    norm = os.path.normpath
    if norm(path) not in {norm(p) for p in accepted_paths}:
        return False
    rel = _rel(root, path)
    if git(root, 'cat-file', '-e', f'{sha}:{rel}')[0] != 0:
        return False
    return git(root, 'diff', '--quiet', sha, '--', rel)[0] == 0


def lead_configured(cfg, typ):
    return bool(TYPES.get(typ, {}).get('leadable')) and (cfg.get('flows') or {}).get(typ, {}).get('lead') is True


def lead_status(root, item_abs, cfg, typ, records):
    """{'on', 'why', 'leadable', 'accepted', 'ask_tier', 'ask_tier_open'}. Never raises: any failure is on: false with a why.

    `ask_tier_open` is `ask_tier` without the settled ADRs (accepted and unchanged since the decide commit)."""
    leadable = list(TYPES.get(typ, {}).get('leadable') or [])
    out = dict(on=False, why='', leadable=leadable, accepted=[], ask_tier=[], ask_tier_open=[])
    try:
        rec = (records or {}).get('decide') or {}
        acc = resolve_entries(root, item_abs, rec.get('accepted_files'))
        out['accepted'] = [e['entry'] for e in acc[0]]
        ask = [e for e in acc[0] if is_adr(e) and is_ask_tier(e['path'])]
        out['ask_tier'] = [e['entry'] for e in ask]
        sha, paths = decide_sha(root, item_abs), [e['path'] for e in acc[0]]
        out['ask_tier_open'] = [e['entry'] for e in ask if not settled_adr(root, e['path'], paths, sha)]
        if not leadable:
            out['why'] = f'{typ} has no leadable phases'
            return out
        if not lead_configured(cfg, typ):
            out['why'] = 'not opted in'
            return out
        fm = parse_fm(read(os.path.join(item_abs, 'README.md')))
        waivers = dict(((cfg.get('flows') or {}).get(typ) or {}).get('waive') or {})
        waivers.update(fm.get('waivers') or {})
        ctx = dict(root=root, item_abs=item_abs, cfg=cfg, typ=typ, records=records or {}, fm=fm, waivers=waivers,
                   files=resolve_entries(root, item_abs, rec.get('files')), accepted=acc)
        for name, rule in LEAD_RULES.items():
            why = rule(ctx)
            if why:
                out['why'] = why
                return out
        out.update(on=True, why='')
    except Exception as e:                      # never raises (plan Decision 5)
        out.update(on=False, why=f'lead check failed: {e}')
    return out


def plan_rows(plan_path):
    """{'SPEC-001': 'Title', ...} from the plan's `## Specification Breakdown` table."""
    text = read(plan_path) or ''
    m = re.search(r'^## Specification Breakdown[ \t]*\n(.*?)(?=^## |\Z)', text, re.M | re.S)
    rows = {}
    for line in (m.group(1) if m else '').splitlines():
        c = re.match(r'^\|\s*(SPEC-\d+)\s*\|\s*([^|]*?)\s*\|', line)
        if c:
            rows.setdefault(c.group(1), c.group(2))
    return rows


def plan_citations(plan_path, sid):
    """The plan's text about one spec: its Breakdown row and its Scope bullet (with indented lines)."""
    lines = (read(plan_path) or '').splitlines()
    out = [l for l in lines if re.match(rf'^\|\s*{sid}\s*\|', l)]
    for i, l in enumerate(lines):
        if re.match(rf'^- \*\*{sid}\b', l):
            out.append(l)
            for nxt in lines[i + 1:]:
                if not nxt.strip() or not nxt[:1].isspace():
                    break
                out.append(nxt)
    return '\n'.join(out)


HANDOFF = os.path.join('reports', 'handoff-check.md')


def handoff(item_abs):
    """reports/handoff-check.md, parsed: {'present', 'unparsed', 'clean', 'blockers', 'noted', 'checked', 'round'}.
    `noted`: ids in Warnings or Notes. `checked`: {id: git hash-object of the spec when it was checked}."""
    text = read(os.path.join(item_abs, HANDOFF))
    out = dict(present=text is not None, unparsed=False, clean=set(), blockers=set(), noted=set(), checked={}, round=0)
    if text is None:
        return out
    out['unparsed'] = re.search(r'^## Unparsed output', text, re.M) is not None
    for name, key in (('Blockers', 'blockers'), ('Warnings', 'noted'), ('Notes', 'noted')):
        m = re.search(rf'^## {name}[ \t]*\n(.*?)(?=^## |^\*\*Clean\*\*|\Z)', text, re.M | re.S)
        for line in (m.group(1) if m else '').splitlines():
            c = re.match(r'^\|([^|]*)\|', line)
            if c:
                out[key].update(re.findall(r'SPEC-\d+', c.group(1)))
    m = re.search(r'^\*\*Clean\*\*:(.*)$', text, re.M)
    out['clean'] = set(re.findall(r'SPEC-\d+', m.group(1))) if m else set()
    m = re.search(r'^\*\*Checked\*\*:(.*)$', text, re.M)
    out['checked'] = dict(re.findall(r'(SPEC-\d+)=([0-9a-f]+)', m.group(1))) if m else {}
    m = re.search(r'\*\*Round\*\*:\s*(\d+)', text)
    out['round'] = int(m.group(1)) if m else 0
    return out


def spec_files(item_abs):
    """{spec id: path} for the item's spec files (by frontmatter id, else the file name)."""
    d = os.path.join(item_abs, 'specs')
    res = {}
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        m = re.match(r'^(SPEC-\d+)-.*\.md$', f)
        if m:
            path = os.path.join(d, f)
            res.setdefault(parse_fm(read(path)).get('id') or m.group(1), path)
    return res


def _rel(root, path):
    return os.path.relpath(path, root).replace(os.sep, '/')


def cited_ask_tier(root, item_abs, sid, path, plan):
    """Ask-tier ADRs a spec is under: cited in its text, in any committed version, or in its plan row/Scope bullet."""
    text = read(path) or ''
    _, hist = git_once(root, 'log', '--branches', '--remotes', '-p', '--format=', '--', f'{_rel(root, item_abs)}/specs/{sid}-*')
    text += '\n' + hist + '\n' + (plan_citations(plan, sid) if plan else '')
    ids = sorted(set(re.findall(r'\bADR-\d{4}\b', text)))
    res, _ = resolve_entries(root, item_abs, ', '.join(ids))
    return [e['entry'] for e in res if is_ask_tier(e['path'])]


def lead_approvable(root, item_abs, lead, specs):
    """{spec_id: reason | None} for the draft specs: None when `approve --lead` may approve it (plan Decision 5)."""
    out = {}
    drafts = [k for k, s in specs.items() if s.get('status') == 'draft']
    if not drafts:
        return out
    if not lead.get('on'):
        return {k: f'lead mode off ({lead.get("why") or "not opted in"})' for k in drafts}
    acc, _ = resolve_entries(root, item_abs, ', '.join(lead.get('accepted') or []))
    plan = accepted_plan(acc)
    rows = plan_rows(plan) if plan else {}
    ho = handoff(item_abs)
    files = spec_files(item_abs)
    norm = lambda s: ' '.join(str(s or '').split()).lower()
    for sid in sorted(drafts):
        path = files.get(sid)
        reason = None
        if sid not in rows:
            reason = 'not a row of the accepted plan'
        elif norm(specs[sid].get('title')) != norm(rows[sid]):
            reason = f'title differs from the plan row ({rows[sid]})'
        elif git(root, 'log', '--branches', '--remotes', '--diff-filter=D', '--format=%H', '--',
                 f'{_rel(root, item_abs)}/specs/{sid}-*')[1].strip():
            reason = 'its spec file was deleted before: untraced'
        elif not ho['present']:
            reason = 'no hand-off report'
        elif ho['unparsed']:
            reason = 'hand-off output unparsed'
        elif sid in ho['blockers']:
            reason = 'hand-off blocker'
        elif sid not in ho['clean'] and sid not in ho['noted']:
            reason = 'not in the hand-off report'
        elif not path or git(root, 'hash-object', '--no-filters', path)[1].strip() != ho['checked'].get(sid):
            reason = 'changed since its hand-off check'
        else:
            ask = cited_ask_tier(root, item_abs, sid, path, plan)
            if ask:
                reason = f'cites ask-tier {", ".join(ask)}'
        out[sid] = reason
    return out


def _body(text):
    return re.sub(r'^\ufeff?---[ \t]*\n.*?\n---[ \t]*(\n|$)', '', text or '', count=1, flags=re.S)


RUN_CONTINUES = ('committed', 'done', 'skipped')   # execute's own status moves: they don't end an approval run


def _hand_approved(fm):
    return fm.get('status') == 'approved' and fm.get('approved_by') in (None, 'human')


def _compared_text(text):
    """The body up to (not including) execute's `### Converge Checklist` heading, trailing whitespace stripped."""
    body = _body(text)
    m = re.search(r'^### Converge Checklist[ \t]*$', body, re.M)
    return (body[:m.start()] if m else body).rstrip()


def changed_hand_approvals(root, item_abs, specs):
    """Specs you approved by hand whose body differs from the first version of the current approval run.

    Walks the spec's first-parent history newest first. Hand-approved versions (status approved, approved_by
    absent or human) and execute's statuses (committed, done, skipped) continue the run; anything else ends it
    (draft, blocked, deferred, approved_by: lead, an unknown status, the file missing). The baseline is the
    oldest hand-approved version in the run; an empty run is not flagged."""
    res = []
    for sid, path in spec_files(item_abs).items():
        text = read(path)
        fm = parse_fm(text)
        if (specs.get(sid) or {}).get('status') != 'approved' or not _hand_approved(fm):
            continue
        rel = _rel(root, path)
        _, shas = git(root, 'log', '--first-parent', '--format=%H', '--', rel)
        baseline = None
        for sha in shas.split():
            code, old = git(root, 'show', f'{sha}:{rel}')
            if code != 0:
                break
            ofm = parse_fm(old)
            if _hand_approved(ofm):
                baseline = old
            elif ofm.get('status') not in RUN_CONTINUES:
                break
        if baseline is not None and _compared_text(baseline) != _compared_text(text):
            res.append(sid)
    return res


def lead_approved(item_abs, specs):
    """Specs at status approved whose frontmatter says the lead approved them."""
    return sorted(sid for sid, path in spec_files(item_abs).items()
                  if (specs.get(sid) or {}).get('status') == 'approved' and parse_fm(read(path)).get('approved_by') == 'lead')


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
    body = re.sub(r'^\ufeff?---[ \t]*\n.*?\n---[ \t]*(\n|$)', '', readme, count=1, flags=re.S)   # not a frontmatter comment
    title = re.search(r'^#\s+(.+?)\s*$', body, re.M)
    return dict(fm=fm, records=records, validated=validated, title=title.group(1) if title else None,
                open_questions=re.findall(r'^\s*- \[ \] (Q\d+)\b', questions, re.M), open_entries=open_entries(questions),
                board_answers=board_answers(questions))


QUESTION_GROUP = re.compile(r'\s*\(\s*([^,()]+?)\s*,\s*(\d{4}-\d{2}-\d{2})\s*\)\s*$')


def open_entries(questions):
    """Open entries (`- [ ] Qn: ...`) in file order: [{id, text, phase, date}] (ADR-0005 bridge, plan Decision 5).

    text is the entry after `Qn: `, without a trailing `(phase, YYYY-MM-DD)` group; phase and date come
    from that group, or are None without one."""
    out = []
    for m in re.finditer(r'^\s*- \[ \] (Q\d+)\b:?[ \t]*(.*)$', questions, re.M):
        text, phase, date = m.group(2), None, None
        g = QUESTION_GROUP.search(text)
        if g:
            text, phase, date = text[:g.start()], g.group(1), g.group(2)
        out.append(dict(id=m.group(1), text=text.strip(), phase=phase, date=date))
    return out


def board_answers(questions):
    """Ids of answered questions (`- [x]`/`- [X]`) whose continuation lines carry `source: board` (ADR-0005 decision 5).

    Continuation lines are the indented lines under the entry, up to the next entry or unindented line.
    Open questions never count."""
    out, cur = [], None
    for line in questions.splitlines():
        m = re.match(r'^\s*- \[([ xX])\] (Q\d+)\b', line)
        if m:
            cur = m.group(2) if m.group(1) in 'xX' else None
        elif cur and re.match(r'^[ \t]+\S', line):
            if re.search(r'(?:^|[\s·])source:[ \t]*board\b', line) and cur not in out:
                out.append(cur)
        else:
            cur = None
    return out


def spec_shape_problem(typ, specs, lanes):
    """None when the specs have the type's shape (flows.json specShape); otherwise what is wrong (design §3.2, ADR-0004)."""
    shape = TYPES[typ].get('specShape') or {}
    need = shape.get('count')
    if not specs:
        return 'no specs yet'
    if need is not None and len(specs) != need:
        return f'{typ} items need {need} spec(s), found {len(specs)}'
    rule = shape.get('rule')
    return SHAPE_RULES[rule](typ, specs, lanes) if rule else None


def test_first_lanes(typ, specs, lanes):
    """Two specs in two lanes, the second's lane depending on the first's (ADR-0004)."""
    a, b = sorted(specs)
    la, lb = specs[a]['lane'], specs[b]['lane']
    if la == lb or la not in (lanes.get(lb) or {}).get('deps', []):
        return f'{typ} items are test-first: {a} (the failing test) and {b} (the fix) in two lanes, {b}\'s lane depending on {a}\'s'
    return None


def derived_pass(phase, typ, specs, lanes=None):
    """The phase's exit check from flows.json, by its registered name."""
    check = PHASES[phase]['check']
    if not check:
        raise ValueError(phase)
    return CHECKS[check](typ, specs, lanes or {})


def reconcile(root, item_abs, cfg):
    """The item's state. Read-only git queries asked twice within it run once (git_once)."""
    global _GIT_ONCE
    outer, _GIT_ONCE = _GIT_ONCE, {}
    try:
        return _reconcile(root, item_abs, cfg)
    finally:
        _GIT_ONCE = outer


def _reconcile(root, item_abs, cfg):
    slug = os.path.basename(item_abs.rstrip('/'))
    it = load_item(root, item_abs)
    fm = it['fm']
    typ = fm.get('type') or INTERNAL
    out = dict(item=slug, path=os.path.relpath(item_abs, root), title=it['title'] or slug, type=typ, phase=None, state=None, why='',
               waived={}, run=None, specs={}, lanes={}, errors=[], dirty=[], board_answers=[],
               open_questions=[])
    if typ not in FLOWS or typ == INTERNAL and fm.get('type'):   # the internal type is never written
        raise Error(f'{slug}: unknown type {typ!r}')
    out['board_answers'] = it['board_answers']
    out['open_questions'] = it['open_entries']      # read-only; the board's item.state carries them (ADR-0005)
    out['run'] = (cfg['flows'].get(typ) or {}).get('run') or TYPES[typ].get('run', 'one-phase')
    out['lead'] = lead = lead_status(root, item_abs, cfg, typ, it['records'])

    waivers = dict((cfg['flows'].get(typ) or {}).get('waive') or {})
    item_w = fm.get('waivers') or {}
    check_waivers(item_w, typ, f'{slug}: README waivers')
    waivers.update(item_w)
    out['waived'] = waivers

    if fm.get('state') == 'dropped':
        out.update(state='dropped', why=fm.get('dropped_reason') or '')
        return out

    specs, lanes, held_by = {}, {}, {}
    if os.path.isdir(os.path.join(item_abs, 'specs')):
        code, st = spec_state(root, item_abs)
        if code == 1:
            out.update(state='error', errors=st.get('errors', []), why='spec pre-flight failed')
            return out
        specs = st.get('specs') or {}
        lanes = st.get('laneTable') or {}
        held_by = st.get('heldBy') or {}
        out['dirty'] = st.get('dirty', [])
    out['specs'] = {k: dict(status=v['status'], lane=v['lane'], converge=v.get('converge'), title=v.get('title') or '',
                            deps=v.get('deps') or [], blocked_reason=v.get('blocked_reason'),
                            deferred_reason=v.get('deferred_reason'), rounds=int(v.get('rounds') or 0))
                    for k, v in specs.items()}
    out['lanes'] = lanes
    guard = {}
    if lead['on']:
        files = spec_files(item_abs)
        acc, _ = resolve_entries(root, item_abs, ', '.join(lead['accepted']))
        plan = accepted_plan(acc)
        sha, paths = decide_sha(root, item_abs), [e['path'] for e in acc]
        lead.setdefault('ask_tier_open', [])
        for sid in sorted(specs):
            if sid in files:
                cited = cited_ask_tier(root, item_abs, sid, files[sid], plan)
                lead['ask_tier'] += [a for a in cited if a not in lead['ask_tier']]
                for e in resolve_entries(root, item_abs, ', '.join(cited))[0]:
                    if e['entry'] not in lead['ask_tier_open'] and not settled_adr(root, e['path'], paths, sha):
                        lead['ask_tier_open'].append(e['entry'])
        changed = changed_hand_approvals(root, item_abs, specs)
        if changed:
            guard['error'] = '; '.join(f'{k} changed after you approved it: revert the edit, or set it to draft and approve it again'
                                       for k in changed)
        revoked = []
    else:
        revoked = lead_approved(item_abs, specs)   # acceptance gone: the lead's approvals wait on you

    for ph in FLOWS[typ]:
        if ph in waivers:
            continue
        p = PHASES[ph]
        if p['kind'] == 'derived':
            if derived_pass(ph, typ, specs, lanes) and not (p['check'] == 'all-approved' and revoked):
                continue
        else:
            rec = it['records'].get(ph) or {}
            if rec.get('exit') == 'pass':
                continue
            # A type rule can pass a record phase without its record: legacy items predate records, and
            # today's /speclane:finalize leaves reports/validation-<date>.md (legacy-finalize-report).
            if any(TYPE_RULES[r](ph, it) for r in TYPES[typ].get('rules', [])):
                continue
            attempt = int(rec['attempt']) if str(rec.get('attempt') or '').isdigit() else 1
            if rec.get('exit') == 'fail' and p['actor'] == 'agent' and attempt >= MAX_ATTEMPTS:
                out.update(phase=ph, state='blocked', why=f'{ph} failed {attempt} times: {rec.get("why") or "see its record"}')
                return finish(out, specs, it, guard, held_by)
        out['phase'] = ph
        actor = (TYPES[typ].get('actors') or {}).get(ph, p['actor'])
        if lead['on'] and ph in lead['leadable'] and actor == 'human':
            actor = 'lead'                      # the lead replaces only a human (plan Decision 6)
        if actor == 'lead':
            out.update(state='active', actor='lead',
                       why='lead: run lead-check, then init --lead' if p['check'] == 'spec-shape' else f'lead: {ph}')
        elif actor == 'human':
            drafts = ', '.join(k for k, s in specs.items() if s['status'] == 'draft')
            out.update(state='waiting-on-human', why=p['hint'].format(slug=slug, ids=drafts or '-'))
            if lead_configured(cfg, typ):       # configured but off: say why, around the flows.json hint
                if ph == 'decide':
                    out['why'] = (f'{out["why"]}; write the decide record: item_records.py write {out["path"]} decide '
                                  '--by human files=… accepted_by=human accepted_files=…')
                elif p['check'] == 'spec-shape':
                    out['why'] = f'lead mode off ({lead["why"]}): {out["why"]}'
        else:
            out['state'] = 'active'
        if p['check'] == 'spec-shape' and specs:
            out['why'] = spec_shape_problem(typ, specs, lanes) or out['why']
        if actor == 'lead' and p['check'] in ('spec-shape', 'all-approved'):
            lead_row(root, item_abs, out, lead, specs, p['check'])
        if p['check'] == 'all-approved' and revoked:
            out.update(state='waiting-on-human',
                       why=f'{", ".join(revoked)} approved by the lead without a current acceptance: '
                           'approve by hand (remove approved_by) or restore the decide record')
        return finish(out, specs, it, guard, held_by)
    out.update(state='done')
    return finish(out, specs, it, guard, held_by)


def deferred_hold(out, specs, held_by):
    """At the execute phase: why the item waits on you when deferred specs leave nothing runnable, else None.
    Every spec deferred, or every unfinished spec deferred or held behind a deferred one. While another spec
    can still run, execute stays active (it runs that spec)."""
    if not specs or PHASES.get(out.get('phase') or '', {}).get('check') != 'all-done':
        return None
    if all(s['status'] == 'deferred' for s in specs.values()):
        return 'every spec is deferred: undefer one or drop the item'
    behind = {}
    for d, ids in held_by.items():
        if (specs.get(d) or {}).get('status') == 'deferred':
            for k in ids:
                behind.setdefault(k, []).append(d)
    unfinished = [k for k, s in specs.items() if s['status'] not in ('done', 'deferred')]
    if not behind or not unfinished or any(k not in behind for k in unfinished):
        return None
    parts = []
    for k in sorted(behind):
        ds = sorted(behind[k])
        named = ', '.join(f'{d} ({specs[d].get("deferred_reason") or "no reason"})' for d in ds)
        parts.append(f'{k} waits on deferred {named}: defer {k} too, or undefer {", ".join(ds)}')
    return '; '.join(parts)


def lead_row(root, item_abs, out, lead, specs, check):
    """The spec and approve rows when the lead owns them: the round limit, then (approve) every draft approvable."""
    ho = handoff(item_abs)
    if ho['round'] >= 3 and ho['blockers']:
        out.pop('actor', None)
        out.update(state='waiting-on-human', why=f'hand-off blockers after {ho["round"]} rounds: {", ".join(sorted(ho["blockers"]))}')
        return
    if check != 'all-approved':
        return
    reasons = lead_approvable(root, item_abs, lead, specs)
    held = {k: v for k, v in reasons.items() if v}
    if held:
        out.pop('actor', None)
        out.update(state='waiting-on-human', why='approve by hand: ' + ', '.join(f'{k} ({v})' for k, v in sorted(held.items())))
    else:
        out['why'] = f'lead: run approve --lead {", ".join(sorted(reasons))}'


def finish(out, specs, it, guard=None, held_by=None):
    """States that override the walk: a spec changed after your approval, a blocked spec, open questions,
    deferred specs nothing can get past, untestable criteria."""
    if out['state'] == 'done':
        return out
    if (guard or {}).get('error'):
        out.pop('actor', None)
        out.update(state='error', why=guard['error'])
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
    deferred_wait = deferred_hold(out, specs, held_by or {})
    if deferred_wait:
        out.pop('actor', None)
        out.update(state='waiting-on-human', why=deferred_wait)
        return out
    untestable = [k for k, s in specs.items() if s['status'] == 'committed' and str(s.get('converge') or '').startswith('untestable')]
    if untestable:
        out.update(state='waiting-on-human',
                   why=f'untestable criteria in {", ".join(untestable)}: check by hand and set status: done, converge: manual, or rewrite')
    return out


# ----------------------------------------------------------------------------- inbox across branches
STATE_ORDER = {'waiting-on-human': 0, 'blocked': 1, 'active': 2, 'error': 3, 'dropped': 4, 'done': 5}


def rank(st):
    """How far an item has got: done or dropped beats everything (both are final), otherwise its
    phase's place in the library."""
    if st.get('state') in ('done', 'dropped'):
        return len(ORDER) + 1
    return ORDER.index(st['phase']) if st.get('phase') in ORDER else -1


def git(cwd, *a, stdin=None, env=None):
    r = subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True, input=stdin,
                       env=dict(os.environ, **env) if env else None)
    return r.returncode, r.stdout


_GIT_ONCE = None    # {(cwd, *args): result} while a reconcile runs, else None


def git_once(cwd, *a):
    """git() for a read-only query asked more than once in one reconcile. Outside a reconcile (item_records.py
    calls lead_status and lead_approvable after writing commits), it is plain git()."""
    if _GIT_ONCE is None:
        return git(cwd, *a)
    key = (cwd,) + a
    if key not in _GIT_ONCE:
        _GIT_ONCE[key] = git(cwd, *a)
    return _GIT_ONCE[key]


def current_branch(root):
    code, out = git(root, 'symbolic-ref', '--quiet', '--short', 'HEAD')
    return out.strip() if code == 0 else '(detached)'


def worktrees(root):
    """{branch: path} for every branch checked out in a worktree of this repository."""
    _, out = git(root, 'worktree', 'list', '--porcelain')
    res, path = {}, None
    for line in out.splitlines():
        if line.startswith('worktree '):
            path = line[len('worktree '):]
        elif line.startswith('branch refs/heads/'):
            res[line[len('branch refs/heads/'):]] = path
    return res


def scan_tree(path, branch, only=None, known=None):
    """Every item in one checkout, each state tagged with its branch and worktree.

    known: (root, item_abs, row) for an item already reconciled at that root; that item's row is reused
    rather than reconciled again (same repository, same files: the same row)."""
    cfg = load_config(path)
    base = os.path.join(path, cfg['workDir'], 'items')
    names = sorted(n for n in os.listdir(base) if os.path.isfile(os.path.join(base, n, 'README.md'))) if os.path.isdir(base) else []
    res = []
    for n in names:
        if only and n != only:
            continue
        item_abs = os.path.join(base, n)
        reuse = known and known[0] == path and os.path.normpath(known[1]) == os.path.normpath(item_abs)
        try:
            st = dict(known[2]) if reuse else reconcile(path, item_abs, cfg)
        except Error as e:
            st = dict(item=n, state='error', errors=[str(e)], phase=None)
        st.update(branch=branch, worktree=path)
        res.append(st)
    return res


def scan(root, only=None, known=None):
    """Items on every local branch. A branch checked out in a worktree is read there, so its
    uncommitted approvals count. Any other branch that holds items is read through a temporary
    detached worktree, removed afterwards. known: see scan_tree."""
    cur = current_branch(root)
    if cur.startswith('speclane/'):            # a lane worktree: the fallback below would read the lane branch as current
        raise Error('run this from the session worktree, not a lane worktree')
    wts = worktrees(root)
    work_dir = load_config(root)['workDir']
    copies, seen_root = [], False
    # Full ref names: with a tag of the same name, %(refname:short) would say heads/<b>.
    _, refs = git(root, 'for-each-ref', '--format=%(refname)', 'refs/heads')
    for ref in refs.splitlines():
        if ref.startswith('refs/heads/speclane/'):   # parallel-run lane branches: never a copy of an item
            continue
        b = ref[len('refs/heads/'):]
        if b in wts:
            if os.path.isdir(wts[b]):           # a worktree whose folder is gone is skipped
                copies += scan_tree_safe(wts[b], b, only, known)
                seen_root = seen_root or os.path.realpath(wts[b]) == os.path.realpath(root)
            continue
        code, ls = git(root, 'ls-tree', '-d', '--name-only', ref, '--', f'{work_dir}/items' + (f'/{only}' if only else ''))
        if code or not ls.strip():
            continue
        tmp = tempfile.mkdtemp(prefix='speclane-inbox-')
        try:
            if checkout_for_reading(root, tmp, ref, work_dir):
                # The temporary folder is gone once the scan ends: no worktree to name for this copy.
                copies += [dict(c, worktree=None) for c in scan_tree_safe(tmp, b, only)]
        finally:
            git(root, 'worktree', 'remove', '--force', tmp)
            shutil.rmtree(tmp, ignore_errors=True)
    if not seen_root:                           # a detached HEAD is in no branch list
        copies += scan_tree(root, cur, only, known)
    return cur, copies


def checkout_for_reading(root, tmp, ref, work_dir):
    """A detached worktree of `ref` at `tmp` with only `.claude/`, `{workDir}/` and `docs/adr/` on disk
    (`docs/adr/`: lead_status resolves repo ADRs there, so a copy's lead state matches its worktree's).

    No hooks run (core.hooksPath), and no file outside those folders is written, so no smudge
    filter (git-lfs ...) runs on the rest of the tree; GIT_LFS_SKIP_SMUDGE covers LFS files inside
    them. The index is full, with every other path marked skip-worktree, so `git status` in the
    copy reports nothing for files that were never written. No repository config is changed
    (unlike `git sparse-checkout`, which turns on extensions.worktreeConfig)."""
    if git(root, '-c', 'core.hooksPath=/dev/null', 'worktree', 'add', '--detach', '--no-checkout', '--quiet', tmp, ref)[0]:
        return False
    if git(tmp, 'read-tree', 'HEAD')[0]:
        return False
    _, files = git(tmp, 'ls-files', '-z')
    keep = ('.claude/', work_dir.rstrip('/') + '/', 'docs/adr/')
    skip = [f for f in files.split('\0') if f and not f.startswith(keep)]
    if skip and git(tmp, 'update-index', '--skip-worktree', '-z', '--stdin', stdin='\0'.join(skip) + '\0')[0]:
        return False
    return git(tmp, 'checkout-index', '--all', '--force', env={'GIT_LFS_SKIP_SMUDGE': '1'})[0] == 0


def scan_tree_safe(path, branch, only, known=None):
    """scan_tree for another branch: a config error there becomes one error row, not a failed scan."""
    try:
        return scan_tree(path, branch, only, known)
    except Error as e:
        return [dict(item=f'({branch})', state='error', errors=[str(e)], phase=None, branch=branch, worktree=path)]


def pick(cur, copies):
    """One row per item: its furthest copy (this branch's on a tie), plus where the others are."""
    by = {}
    for c in copies:
        by.setdefault(c['item'], []).append(c)
    rows = []
    for slug, cs in by.items():
        best = max(rank(c) for c in cs)
        tops = [c for c in cs if rank(c) == best]
        win = next((c for c in tops if c['branch'] == cur), tops[0])
        rows.append(dict(win, current=win['branch'] == cur,
                         copies=[dict(branch=c['branch'], phase=c.get('phase'), state=c.get('state')) for c in cs]))
    rows.sort(key=lambda r: (STATE_ORDER.get(r.get('state'), 9), r['item']))
    return rows


def elsewhere(root, out, item_abs=None):
    """For one item: the copy on another branch that has got further than this one, if any.
    item_abs: where `out` was reconciled, so the scan reuses it for this checkout."""
    known = (root, item_abs, out) if item_abs else None
    cur, copies = scan(root, only=out['item'], known=known)
    rows = pick(cur, copies + [dict(out, branch=cur, worktree=root)])
    win = next((r for r in rows if r['item'] == out['item']), None)   # other rows are branch errors
    if win and not win['current'] and rank(win) > rank(out):
        # worktree is None when no worktree holds that branch: switch to it to act on the item.
        return dict(branch=win['branch'], worktree=win.get('worktree'), phase=win.get('phase'), state=win.get('state'))
    return None


# ----------------------------------------------------------------------------- timeline (plan Decision 2)
# Data only: no glyphs, no wording (item_status.py renders it). Times are git author times (%at) read from
# `ref`. Nothing here is ever used to derive state: `Started:` trailers are timing metadata (ADR-0003).
STARTED = re.compile(r'^\d{9,11}$')


def _tl_git(root, *a):
    """git for the timeline: the output, or Error on a non-zero exit (timeline() turns it into {"error": …})."""
    code, out = git(root, *a)
    if code:
        raise Error(f'git {a[0]} failed (exit {code})')
    return out


def _commits(text):
    """`%h %at` lines (optionally followed by a tab and more) -> [(short sha, author time, rest)]."""
    res = []
    for line in text.splitlines():
        head, _, rest = line.partition('\t')
        parts = head.split()
        if len(parts) == 2 and parts[1].isdigit():
            res.append((parts[0], int(parts[1]), rest))
    return res


def _spec_history(root, ref, item_rel):
    """Oldest first: [(sha, time, {spec file: [statuses its status: line was set to]}, [spec files added])]."""
    out = _tl_git(root, 'log', ref, '--reverse', '--no-renames', '-p', '--format=%x00%h %at',
                  '--', f'{item_rel}/specs/')
    res = []
    for chunk in out.split('\0')[1:]:
        head, _, body = chunk.partition('\n')
        c = _commits(head)
        if not c:
            continue
        sets, added, cur = {}, [], None
        for line in body.splitlines():
            m = re.match(r'^diff --git a/\S+ b/(\S+)', line)
            if m:
                cur = m.group(1)
            elif line.startswith('new file mode') and cur:
                added.append(cur)
            elif cur and re.match(r'^\+status:', line):
                sets.setdefault(cur, []).append(_value(line[len('+status:'):]))
        res.append((c[0][0], c[0][1], sets, added))
    return res


def _ref_specs(root, ref, item_rel):
    """{spec id: status} for the spec files as they stand at `ref` (a dropped item's reconcile has no specs)."""
    names = _tl_git(root, 'ls-tree', '--name-only', ref, f'{item_rel}/specs/').split()
    res = {}
    for n in names:
        m = re.match(r'^(SPEC-\d+)-.*\.md$', os.path.basename(n))
        if m:
            fm = parse_fm(_tl_git(root, 'show', f'{ref}:{n}'))
            res[fm.get('id') or m.group(1)] = fm.get('status')
    return res


def timeline(root, ref, item_rel, row, now):
    """The item's phases with times, runs and the wait split, read from `ref` (plan Decision 2).

    row = a reconcile() result for the copy at `ref`; item_rel = the item folder relative to root.
    Never raises: any exception returns {"error": "<one line>"}."""
    try:
        return _timeline(root, ref, item_rel.replace(os.sep, '/').rstrip('/'), row, now)
    except Exception as e:                      # never breaks the caller (plan Decision 2)
        return {'error': (str(e) or type(e).__name__).splitlines()[0][:300]}


def _timeline(root, ref, item_rel, row, now):
    _tl_git(root, 'rev-parse', '--verify', '--quiet', f'{ref}^{{commit}}')
    typ = row.get('type') or INTERNAL
    flow = FLOWS[typ]
    waived = row.get('waived') or {}
    slug = os.path.basename(item_rel)
    work_dir = os.path.dirname(os.path.dirname(item_rel))
    at_ref = set(_tl_git(root, 'ls-tree', '-r', '--name-only', ref, '--', item_rel).split('\n'))
    specs = row.get('specs') or {}
    lead = row.get('lead') or {}

    def first(path):
        c = _commits(_tl_git(root, 'log', ref, '--reverse', '--format=%h %at', '--', path))
        return c[0] if c else None

    def latest_added(path):
        c = _commits(_tl_git(root, 'log', ref, '-1', '--diff-filter=A', '--format=%h %at', '--', path))
        return c[0] if c else None

    # Runs: every `Started: <epoch>` trailer on a commit touching the item, from Started to that commit's time.
    runs = []
    for sha, t, rest in _commits(_tl_git(root, 'log', ref, '--format=%h %at%x09%(trailers:key=Started,valueonly,separator=%x2C)',
                                          '--', item_rel)):
        for v in rest.split(','):
            v = v.strip()
            if STARTED.match(v):
                runs.append((int(v), t, sha))
    runs.sort(key=lambda r: r[1])
    # The item's Spec: trailer commits (any path), oldest first.
    spec_commits = []
    for sha, t, rest in _commits(_tl_git(root, 'log', ref, '-F', f'--grep=Spec: {slug}/',
                                         '--format=%h %at%x09%(trailers:key=Spec,valueonly,separator=%x2C)')):
        if any(v.strip().startswith(f'{slug}/') for v in rest.split(',')):
            spec_commits.append((sha, t))
    spec_commits.sort(key=lambda c: c[1])
    hist = _spec_history(root, ref, item_rel)

    # ---- phase ends: phase -> (time, short sha, estimate) or None
    def end_spec():
        for sha, t, _, added in hist:
            if any(re.match(r'^SPEC-\d+-.*\.md$', os.path.basename(a)) for a in added):
                return t, sha, False
        return None

    def end_approve():
        # The commit at which each spec last moved past approval (from draft, or from no file, to approved or a
        # later status: approvals often land only with execute's bookkeeping, as `committed`). Latest one wins.
        past, cur, appr = LATER + ('deferred',), {}, None
        for sha, t, sets, _ in hist:
            for f, vals in sets.items():
                for v in vals:
                    if v in past and cur.get(f) not in past:
                        appr = (t, sha)
                    cur[f] = v
        if not appr:
            return None
        t, sha = appr
        first_spec = spec_commits[0] if spec_commits else None
        start = None
        if first_spec:          # execute's first run: the recorded run that contains its first Spec: commit
            start = next(((s, c) for s, e, c in runs if s <= first_spec[1] <= e), None)
        if start and t > start[0]:
            return start[0], start[1], False
        if not start and first_spec and t > first_spec[1]:
            return first_spec[1], first_spec[0], True
        return t, sha, False

    def end_execute():
        last = {}               # spec file -> (time, sha) of the last commit setting its current status
        for sha, t, sets, _ in hist:
            for f, vals in sets.items():
                if vals and vals[-1] in ('done', 'deferred'):
                    last[f] = (t, sha)
                elif vals:
                    last.pop(f, None)
        files = [f for f in at_ref if re.match(r'^SPEC-\d+-.*\.md$', os.path.basename(f)) and '/specs/' in f]
        if not files or any(f not in last for f in files):
            return None
        t, sha = max(last[f] for f in files)
        return t, sha, False

    def end_record(ph):
        path = f'{item_rel}/phases/{ph}.md'
        if path in at_ref:
            c = latest_added(path)
            if c:
                return c[1], c[0], False
        if ph == 'finalize' and 'legacy-finalize-report' in TYPES[typ].get('rules', []):
            out = _tl_git(root, 'log', ref, '--diff-filter=A', '--name-only', '--format=%x00%h %at', '--', f'{item_rel}/reports/')
            for chunk in out.split('\0')[1:]:       # newest first
                head, _, names = chunk.partition('\n')
                c = _commits(head)
                if c and any(re.match(r'^validation-.*\.md$', os.path.basename(n)) for n in names.split()):
                    return c[0][1], c[0][0], False
        return None

    def end_of(ph):
        if ph == 'spec':
            return end_spec()
        if ph == 'approve':
            return end_approve()
        if ph == 'execute':
            return end_execute()
        return end_record(ph)

    # ---- which phases are done, current, pending, waived or dropped
    names = ([] if 'review' in flow else ['plan']) + list(flow)
    state_of = {}
    if row.get('state') == 'done':
        state_of = {ph: 'done' for ph in flow}
    elif row.get('phase') in flow:
        i = flow.index(row['phase'])
        state_of = {ph: 'done' if j < i else 'current' if j == i else 'pending' for j, ph in enumerate(flow)}
    else:                   # dropped, or no phase worked out: done while each phase's exit holds at `ref`
        st = _ref_specs(root, ref, item_rel)
        ok = {'spec': bool(st), 'approve': bool(st) and all(v in LATER + ('deferred',) for v in st.values()),
              'execute': bool(st) and all(v in ('done', 'deferred') for v in st.values()) and 'done' in st.values()}
        dropped, stopped = row.get('state') == 'dropped', False
        for ph in flow:
            if ph in waived:
                continue
            if not stopped and (ok[ph] if PHASES[ph]['kind'] == 'derived' else end_record(ph) is not None):
                state_of[ph] = 'done'
            else:
                state_of[ph] = 'dropped' if dropped else 'pending' if stopped else 'current'
                stopped = True
    # A record phase that was redone (its record committed once, then deleted at `ref`) is pending again:
    # no times, until work on it is recorded anew.
    for ph, st in list(state_of.items()):
        if st == 'current' and PHASES[ph]['kind'] != 'derived':
            path = f'{item_rel}/phases/{ph}.md'
            if path not in at_ref and latest_added(path):
                state_of[ph] = 'pending'
    for ph in waived:
        if ph in flow:
            state_of[ph] = 'waived'

    plan_path = None
    for p in (f'{work_dir}/plans/{slug}.md', f'{item_rel}/context/PLAN.md'):
        if first(p):
            plan_path = p
            break
    if 'plan' in names and not plan_path:
        names.remove('plan')
    readme = first(f'{item_rel}/README.md')

    actors = TYPES[typ].get('actors') or {}
    phases, prev_end = [], None
    for ph in names:
        if ph == 'plan':
            c = first(plan_path)
            p = dict(phase='plan', actor='agent', state='done', start=c[1], end=None, commit=None, estimate=False)
            # The plan ends where the item starts (its README's first commit): the flow's first phase begins there.
            e = readme or c
            p.update(end=e[1], commit=e[0])
        else:
            actor = actors.get(ph, PHASES[ph]['actor'])
            if lead.get('on') and ph in (lead.get('leadable') or []) and actor == 'human':
                actor = 'lead'
            state = state_of.get(ph, 'pending')
            p = dict(phase=ph, actor=actor, state=state, start=None, end=None, commit=None, estimate=False)
            if state == 'done':
                p['start'] = prev_end if prev_end is not None else (readme[1] if readme else None)
                e = end_of(ph)
                if e:
                    p.update(end=e[0], commit=e[1], estimate=e[2])
                if p['start'] is None or p['end'] is None:
                    p['estimate'] = True
            elif state == 'current':
                p.update(start=prev_end if prev_end is not None else (readme[1] if readme else None), end=now, estimate=True)
        if p['start'] is not None and p['end'] is not None and p['end'] < p['start']:
            p.update(end=p['start'], estimate=True)
        p['duration'] = p['end'] - p['start'] if p['start'] is not None and p['end'] is not None else None
        p['runs'], p['agent'], p['wait'] = 0, None, None
        if p['state'] in ('done', 'current') and p['start'] is not None:
            lo = (lambda t: t >= p['start']) if ph == names[0] else (lambda t: t > p['start'])   # (start, end]
            mine = [r for r in runs if lo(r[1]) and (p['end'] is None or r[1] <= p['end'])]
            p['runs'] = len(mine)
            if p['duration'] is not None:
                if p['actor'] == 'human':
                    p['agent'], p['wait'] = 0, p['duration']
                elif mine:
                    agent = sum(max(0, min(e, p['end']) - max(s, p['start'])) for s, e, _ in mine)
                    p['agent'] = min(agent, p['duration'])
                    p['wait'] = p['duration'] - p['agent']
        if ph == 'execute':
            lanes = {}
            for name, l in (row.get('lanes') or {}).items():
                ids = l.get('specs') or []
                lanes[name] = dict(done=sum(1 for k in ids if (specs.get(k) or {}).get('status') == 'done'), total=len(ids))
            p['execute'] = dict(lanes=lanes,
                                specs=dict(done=sum(1 for s in specs.values() if s.get('status') == 'done'), total=len(specs)),
                                converge_rounds_min=sum(int(s.get('rounds') or 0) for s in specs.values()))
        if p['end'] is not None:
            prev_end = p['end']
        elif p['start'] is not None and p['state'] == 'done':
            prev_end = p['start']
        phases.append({k: p[k] for k in ('phase', 'actor', 'state', 'start', 'end', 'duration', 'agent', 'wait',
                                         'commit', 'runs', 'estimate') + (('execute',) if 'execute' in p else ())})
    res = {'phases': phases, 'now': now}
    if now is not None:
        known = lambda k: [p[k] for p in phases if p[k] is not None]
        res['total'] = dict(duration=sum(known('duration')),
                            agent=sum(known('agent')) if known('agent') else None,
                            wait=sum(known('wait')) if known('wait') else None)
    return res


# ----------------------------------------------------------------------------- CLI
def main(argv):
    flag = '--timeline' in argv
    argv = [a for a in argv if a != '--timeline']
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
        if argv[0] == '--inbox':
            cur, copies = scan(root)
            print(json.dumps(dict(branch=cur, items=pick(cur, copies)), indent=1))
            return 0
        item = argv[0] if os.path.isabs(argv[0]) else os.path.join(root, argv[0])
        item = os.path.normpath(item)
        out = reconcile(root, item, cfg)
        out['elsewhere'] = elsewhere(root, out, item)
        if flag:                                # only on request: next and pre-flight never pay for it
            out['timeline'] = timeline(root, 'HEAD', _rel(root, item), out, int(time.time()))
        print(json.dumps(out, indent=1))
        return 0
    except Error as e:
        print(json.dumps(dict(state='error', errors=[str(e)]), indent=1))
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
