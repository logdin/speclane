---
name: execute
description: Execute a speclane work item's approved specs. Pre-flight and reconcile state from git, run lanes through the speclane execute workflow (one at a time, or in parallel waves of lane worktrees when maxParallelLanes is 2 or more), record results, converge each lane, and merge each wave's lanes back.
argument-hint: {work-item} [SPEC-ID] [--dry-run]
user-invocable: true
allowed-tools:
  - Read
  - Write
  - Edit
  - Bash
  - Glob
  - Grep
  - Skill
  - Workflow
  - Agent
---

# Execute Specification Work Item (speclane, v5 state model)

Execute: **$ARGUMENTS**

> **Project config**: first `Read` `${CLAUDE_PROJECT_DIR}/.claude/speclane.json` (schema: `${CLAUDE_PLUGIN_ROOT}/schema/speclane.schema.json`, docs: `${CLAUDE_PLUGIN_ROOT}/docs/config.md`). Take `workDir` from it (default `.claude/work`); below, `{workDir}` means that value. If the file is missing, every default applies: say so once and continue. The state script reads the same file itself and passes `commands`, `derivedFiles`, `contextFiles`, `mcpTools` and `graderModel` (plus `maxParallelLanes`, `maxParallelGraders` and `worktreeDir`, only when the file sets them) to the workflow, so never copy them by hand.
> **Grader model**: converge, and its shared suite run (`speclane:suite`), run on `graderModel` (default: the agents' pinned `claude-opus-4-6`). Lane workers run on your session model. The state script passes it to the workflow as is; never change it. If it names the model you are running on (the default-lane workers' model), print one line before the run: "Warning: graderModel equals the session model, so converge isn't cross-model for default lanes." Then carry on.
> **State model**: git is the authority. A spec's `Spec: <item>/SPEC-NNN` commit trailer says its code landed. Frontmatter is a cache this skill reconciles forward, and **this skill is its only writer** (workers write code and commits only). You (the user) write `draft → approved` and unblock.

## Modes

```
/speclane:execute {item}              # run every approved lane, then converge, record, bookkeeping
/speclane:execute {item} --dry-run    # §1–§4 only: print what would run; write nothing, commit nothing
/speclane:execute {item} SPEC-NNN     # one spec as a one-spec lane (rules in §7)
```

Every run resumes: there is no separate resume flag. Re-running after a crash, a block or an unblock is the normal path.

## States

| Status | Meaning | Who sets it |
|--------|---------|-------------|
| `draft` | Written by /speclane:init, not yet approved | init |
| `approved` | Approved, no commit yet | You |
| `committed` | Its `Spec:` trailer commit exists; not yet graded | This skill (reconcile) |
| `done` | Committed **and** converge `pass` (or `manual`: a criterion checked by hand) | This skill (§8), or you for `manual` |
| `blocked` | 3 failed converge rounds, or the worker failed before committing | This skill |
| `skipped` | Didn't run because a dependency or earlier lane-mate is blocked | This skill |
| `deferred` | Parked on purpose: never runs, and counts as finished for lane order and finalize. Carries `deferred_reason` | You, only through `item_records.py defer` (`undefer` returns it to `draft`) |

A spec is **held** while any spec in its `depends_on`, or any earlier spec in its lane, is `blocked`, is still `draft`, is `deferred`, or is itself held (so holding passes down a chain of dependencies). Held specs are never sent to the workflow, not even `committed` ones, so nothing builds past a blocked spec.

## §1 Pre-flight, §2 Reconcile, §3 Guard, §4 Build Input: the state script

These four steps are one deterministic script, so the state rules are never applied by memory. Run it from the repo root (the second argument is this skill's folder; it tells workers where the §5 contract lives):

```bash
python3 -I - "{workDir}/items/{item}" "${CLAUDE_SKILL_DIR}" [--write] <<'PYEOF'
import json, os, re, subprocess, sys
item = sys.argv[1].rstrip('/'); write = '--write' in sys.argv[2:]
skill_dir = next((a for a in sys.argv[2:] if a != '--write'), '')
slug = os.path.basename(item)
root = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True).stdout.strip()
STATUSES = {'draft', 'approved', 'committed', 'done', 'blocked', 'skipped', 'deferred'}
def fm(t, k):  # frontmatter value; a trailing '# comment' is dropped unless the value is quoted
    m = re.search(r'^' + k + r':[ \t]*(.*)$', t, re.M)
    if not m: return None
    v = m.group(1).strip()
    q = re.match(r'(["\'])((?:\\.|(?!\1).)*)\1', v)
    return q.group(2) if q else re.sub(r'\s+#.*$', '', v).strip('"\'')
out = {'item': slug, 'errors': [], 'changes': [], 'held': [], 'awaiting': [], 'dirty': [], 'input': None, 'order': [], 'wouldSkip': []}
# ---- speclane config (.claude/speclane.json at the repo root; every key optional)
cfg_path = os.path.join(root, '.claude', 'speclane.json'); cfg = {}
if os.path.exists(cfg_path):
    try: cfg = json.load(open(cfg_path))
    except ValueError as e: out['errors'].append(f'.claude/speclane.json is not valid JSON: {e}')
settings = dict(workDir=cfg.get('workDir', '.claude/work'), contractFile=os.path.join(skill_dir, 'SKILL.md') if skill_dir else '',
                commands=cfg.get('commands', {}), derivedFiles=cfg.get('derivedFiles', []),
                contextFiles=cfg.get('contextFiles', []), mcpTools=cfg.get('mcpTools', []), graderModel=cfg.get('graderModel'))
settings.update({k: cfg[k] for k in ('maxParallelLanes', 'maxParallelGraders', 'worktreeDir') if k in cfg})  # only when set: output unchanged without them
if not os.path.isdir(os.path.join(item, 'specs')):
    out['errors'].append(f'{item}: no specs/ folder (wrong item name, or workDir in .claude/speclane.json)'); print(json.dumps(out, indent=1)); sys.exit(1)
# ---- §1 Pre-flight: parse specs + README, check v5 format and lane rules 1-5
specs = {}
for f in sorted(os.listdir(os.path.join(item, 'specs'))):
    if not f.endswith('.md'): continue
    p = os.path.join(item, 'specs', f); t = open(p).read()
    sid = fm(t, 'id') or f.split('-', 2)[0] + '-' + f.split('-', 2)[1]
    if not fm(t, 'id'): out['errors'].append(f'{f}: no id: in frontmatter'); continue
    st, ln = fm(t, 'status'), fm(t, 'lane')
    if st is None or ln is None:
        out['errors'].append(f'{sid}: no status:/lane: in frontmatter. Start from skills/init/spec-template.md, or see speclane docs/upgrading-v4.md for specs in an older format'); continue
    if st not in STATUSES: out['errors'].append(f'{sid}: unknown status {st!r}')
    files = []
    sec = re.search(r'^## Files[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    if sec:
        files = [m.strip() for m in re.findall(r'^\|\s*(?:CREATE|MODIFY|DELETE|TEST)\s*\|\s*`([^`]+)`', sec.group(1), re.M)]
    specs[sid] = dict(path=p, status=st, lane=ln, deps=re.findall(r'SPEC-\d+', fm(t, 'depends_on') or ''),
                      commits=re.findall(r'[0-9a-f]{7,40}', fm(t, 'commits') or ''), rounds=int(fm(t, 'rounds') or 0), files=files,
                      title=re.sub(r'\\(.)', r'\1', fm(t, 'title') or ''), converge=fm(t, 'converge'), blocked_reason=fm(t, 'blocked_reason'),
                      deferred_reason=fm(t, 'deferred_reason'))
    if st == 'deferred':  # only `item_records.py defer` sets it: a reason, a clean file, and its commit last changed status:
        if (fm(t, 'deferred_reason') or '').strip() in ('', 'null'):
            out['errors'].append(f'{sid}: deferred without a deferred_reason: defer a spec with item_records.py defer')
        if subprocess.run(['git', 'status', '--porcelain', '--', p], capture_output=True, text=True).stdout.strip():
            out['errors'].append(f'{sid}: deferred, but its file has uncommitted changes: defer a spec with item_records.py defer')
        subj = subprocess.run(['git', 'log', '-1', '-G^status:', '--format=%s', '--', p], capture_output=True, text=True).stdout.strip()
        if subj != f'chore(items): {slug} defer {sid}':
            out['errors'].append(f'{sid}: deferred, but its status: line was last changed by {subj or "no commit"!r}, not `chore(items): {slug} defer {sid}`: defer a spec with item_records.py defer')
lanes, order_in = {}, []
for m in re.finditer(r'^\|\s*([A-Z])\s*\|\s*(SPEC[^|]*)\|\s*(\w+)\s*\|\s*([^|]*)\|', open(os.path.join(item, 'README.md')).read(), re.M):
    lanes[m.group(1)] = dict(specs=re.findall(r'SPEC-\d+', m.group(2)), worker=m.group(3), deps=re.findall(r'\b[A-Z]\b', m.group(4)))
    order_in.append(m.group(1))
if not out['errors']:
    listed = sorted(s for l in lanes.values() for s in l['specs'])
    if listed != sorted(specs): out['errors'].append(f'README lanes table lists {listed}, spec files are {sorted(specs)}')
    for name, l in lanes.items():
        if l['worker'] not in ('default', 'sonnet'): out['errors'].append(f'lane {name}: worker must be default or sonnet, got {l["worker"]!r}')
        for d in l['deps']:
            if d not in lanes: out['errors'].append(f'lane {name}: depends on unknown lane {d}')
    for sid, s in specs.items():
        if sid not in lanes.get(s['lane'], {}).get('specs', []): out['errors'].append(f'{sid}: frontmatter lane {s["lane"]} does not match the README lanes table')
    for sid, s in specs.items():
        for d in s['deps']:
            if d not in specs: out['errors'].append(f'{sid}: depends on unknown {d}'); continue
            dl, L = specs[d]['lane'], s['lane']
            if dl == L and lanes[L]['specs'].index(d) > lanes[L]['specs'].index(sid): out['errors'].append(f'rule 1: {sid} comes before its dependency {d} in lane {L}')
            if dl != L and lanes[dl]['specs'][-1] != d: out['errors'].append(f'rule 3: {sid} (lane {L}) depends on {d}, which is mid-lane in {dl}')
            if dl != L and dl not in lanes[L]['deps']: out['errors'].append(f'rule 2: lane {L} must list lane {dl} in "Depends on lanes"')
    seen, stack = set(), []
    def cyc(n):
        if n in stack: return stack[stack.index(n):] + [n]
        if n in seen: return None
        seen.add(n); stack.append(n)
        for m in lanes[n]['deps']:
            if m in lanes:
                c = cyc(m)
                if c: return c
        stack.pop(); return None
    for n in lanes:
        c = cyc(n)
        if c: out['errors'].append('rule 4: lane cycle ' + ' -> '.join(c)); break
ops = (('MERGE_HEAD', 'merge'), ('CHERRY_PICK_HEAD', 'cherry-pick'), ('REVERT_HEAD', 'revert'), ('rebase-merge', 'rebase'), ('rebase-apply', 'rebase'))
gps = subprocess.run(['git', 'rev-parse', *[a for h, _ in ops for a in ('--git-path', h)]], capture_output=True, text=True, cwd=root).stdout.splitlines()  # one call, one path per line, in order
for (head, what), gp in zip(ops, gps):
    if gp and os.path.exists(os.path.join(root, gp)):
        out['errors'].append(f'a {what} is in progress in the main tree: finish or abort it (git {what} --continue / --abort), then re-run'); break
if out['errors']:
    print(json.dumps(out, indent=1)); sys.exit(1)
# ---- §2 Reconcile: commits from exact trailer values (HEAD and this item's lane branches); forward-only status moves
def trailers(*revs):  # [(sha, specId)] for this item's Spec: trailers, newest first
    log = subprocess.run(['git', 'log', *revs, '--format=%H%x09%(trailers:key=Spec,valueonly)'], capture_output=True, text=True, cwd=root).stdout
    res = []
    for line in log.splitlines():
        if '\t' not in line: continue
        sha, val = line.split('\t', 1)
        if val.strip().startswith(slug + '/'): res.append((sha, val.strip()[len(slug) + 1:]))
    return res
lane_refs = subprocess.run(['git', 'for-each-ref', '--format=%(refname)', f'refs/heads/speclane/{slug}/'], capture_output=True, text=True, cwd=root).stdout.split()
found = {}
for sha, sid in trailers('HEAD', f'--branches=speclane/{slug}/*'): found.setdefault(sid, []).insert(0, sha)  # oldest first
unmerged = {}  # lane -> specs whose trailer commits are on speclane/<item>/<lane> but not in HEAD
for ref in lane_refs:
    for sha, sid in trailers(ref, '--not', 'HEAD'):
        if sid in specs and sid not in unmerged.setdefault(ref.rsplit('/', 1)[1], []): unmerged[ref.rsplit('/', 1)[1]].append(sid)
unmerged = {l: sorted(v) for l, v in sorted(unmerged.items()) if v}
new = {}
recorded = {sid: list(s['commits']) for sid, s in specs.items()}  # commits: as recorded before this run
for sid, s in specs.items():
    have = s['commits']; add = [x for x in found.get(sid, []) if not any(x.startswith(h) or h.startswith(x) for h in have)]
    st = s['status']
    if add and st == 'draft': out['changes'].append(f'{sid}: has trailer commits but is still draft; left as draft')
    elif add and st == 'deferred': out['changes'].append(f'{sid}: has trailer commits but is deferred; left as deferred (undefer it, approve it, then execute)')
    elif add or (st == 'approved' and have):
        # approved + any commit (new or already recorded, e.g. after an unblock) -> committed;
        # never touches done / blocked / skipped / committed
        nst = 'committed' if st == 'approved' else st
        new[sid] = dict(status=nst, commits=have + add)
        out['changes'].append(f'{sid}: ' + (f'commits +{len(add)}' if add else 'has commits') + (f', {st} -> {nst}' if nst != st else ''))
    if sid in new: s['status'], s['commits'] = new[sid]['status'], new[sid]['commits']
# Recorded shas no ref contains. A rewritten one (rebase, amend) whose commit object still exists is replaced by the
# spec's reachable trailer commit it became: patch-id first (any candidate), then subject (only candidates not recorded
# before this run), one to one, status kept. The rest (e.g. a lane branch deleted with `prune --force`): cleared,
# spec back to approved. The only backward move reconcile makes. A draft, blocked or deferred spec keeps its status.
known = {x for v in found.values() for x in v}
def gitout(*a, inp=None):
    return subprocess.run(['git', *a], input=inp, capture_output=True, text=True, cwd=root).stdout.strip()
def patch_id(sha):
    p = gitout('patch-id', '--stable', inp=subprocess.run(['git', 'show', '--format=', sha], capture_output=True, text=True, cwd=root).stdout)
    return p.split()[0] if p else None
for sid, s in specs.items():
    gone = [h for h in s['commits'] if not any(x.startswith(h) for x in known)
            and subprocess.run(['git', 'merge-base', '--is-ancestor', h, 'HEAD'], capture_output=True, cwd=root).returncode
            and not subprocess.run(['git', 'for-each-ref', '--contains', h], capture_output=True, text=True, cwd=root).stdout.strip()]
    if not gone: continue
    repl = {}  # gone sha -> (new sha, how)
    if s['status'] not in ('draft', 'deferred'):
        olds = [h for h in gone if subprocess.run(['git', 'cat-file', '-e', h + '^{commit}'], capture_output=True, cwd=root).returncode == 0]
        cands, used = found.get(sid, []), set()  # oldest first
        pids = {c: patch_id(c) for c in cands}
        for h in olds:
            pid = patch_id(h)
            c = next((c for c in cands if c not in used and pid and pids[c] == pid), None)
            if c: repl[h] = (c, 'patch-id'); used.add(c)
        fresh = [c for c in cands if not any(c.startswith(r) or r.startswith(c) for r in recorded[sid])]
        subj = {c: gitout('log', '-1', '--format=%s', c) for c in fresh}
        for h in olds:
            if h in repl: continue
            hs = gitout('log', '-1', '--format=%s', h)
            c = next((c for c in fresh if c not in used and subj[c] == hs), None)
            if c: repl[h] = (c, 'subject'); used.add(c)
    if repl:
        s['commits'] = list(dict.fromkeys(repl[h][0] if h in repl else h for h in s['commits']))
        out.setdefault('rewritten', {})[sid] = {h: c for h, (c, _) in repl.items()}
        new[sid] = dict(status=s['status'], commits=s['commits'])
        for h, (c, how) in repl.items():
            out['changes'].append(f'{sid}: recorded commit {h[:7]} rewritten as {c[:7]} ({how}), {s["status"]} kept')
        gone = [h for h in gone if h not in repl]
    if not gone: continue
    out.setdefault('unreachable', {})[sid] = gone
    st = s['status']; s['commits'] = [h for h in s['commits'] if h not in gone]
    if st not in ('draft', 'blocked', 'deferred'): s['status'] = 'approved'
    new[sid] = dict(status=s['status'], commits=s['commits'])
    out['changes'].append(f'{sid}: {len(gone)} recorded commit(s) on no branch, cleared' + (f', {st} -> approved' if s['status'] != st else ''))
if unmerged:
    out['unmerged'] = unmerged
    par = cfg.get('maxParallelLanes')
    if not (isinstance(par, int) and not isinstance(par, bool) and par >= 2):
        out['errors'].append('unmerged lane branches ' + ', '.join(f'speclane/{slug}/{l} ({", ".join(v)})' for l, v in unmerged.items())
                             + f' hold spec commits not in HEAD, and maxParallelLanes is not 2 or more: re-run with parallel lanes on to merge them, or delete them with the lane helper\'s `lane prune {slug} --force` (§9)')
        print(json.dumps(out, indent=1)); sys.exit(1)
blocked = {sid for sid, s in specs.items() if s['status'] == 'blocked'}
holding = blocked | {sid for sid, s in specs.items() if s['status'] in ('draft', 'deferred')}  # a draft hasn't been approved, a deferred spec never runs: nothing builds on either
_held = {}
def held(sid, seen=()):  # transitive: behind a blocked, draft or deferred spec, or behind a spec that is itself held
    if sid not in _held:
        s = specs[sid]; mates = lanes[s['lane']]['specs']
        before = [d for d in s['deps'] + mates[:mates.index(sid)] if d not in seen]
        _held[sid] = any(d in holding or held(d, seen + (sid,)) for d in before)
    return _held[sid]
for sid, s in specs.items():
    if s['status'] == 'skipped' and not held(sid):
        s['status'] = 'approved'; new.setdefault(sid, {'commits': s['commits']})['status'] = 'approved'
        out['changes'].append(f'{sid}: skipped -> approved (no longer held)')
    if s['status'] in ('approved', 'committed', 'skipped') and held(sid): out['held'].append(sid)
    if s['status'] == 'draft': out['awaiting'].append(sid)
def holders(sid, seen=()):  # the holding specs a spec sits behind, through every chain of deps and earlier lane-mates
    s = specs[sid]; mates = lanes[s['lane']]['specs']; res = set()
    for d in s['deps'] + mates[:mates.index(sid)]:
        if d in seen: continue
        if d in holding: res.add(d)
        res |= holders(d, seen + (sid,))
    return res
held_by = {}
for sid in out['held']:
    for h in holders(sid):
        if specs[h]['status'] in ('blocked', 'deferred'): held_by.setdefault(h, []).append(sid)
if held_by: out['heldBy'] = {h: sorted(v) for h, v in sorted(held_by.items())}
# Every spec after reconcile (in memory), for readers other than the workflow (scripts/item_state.py)
nul = lambda v: None if v in (None, '', 'null') else v
out['specs'] = {sid: dict(title=s['title'], lane=s['lane'], status=s['status'], deps=s['deps'], rounds=s['rounds'],
                          commits=s['commits'], converge=nul(s['converge']), blocked_reason=nul(s['blocked_reason']),
                          deferred_reason=nul(s['deferred_reason']))
                for sid, s in specs.items()}
out['laneTable'] = {n: dict(specs=l['specs'], worker=l['worker'], deps=l['deps']) for n, l in lanes.items()}  # not input.lanes (the workflow's)
# ---- §3 Guard: uncommitted changes in any non-draft, non-done, non-deferred spec's ## Files (pathspecs passed as argv, never shell-globbed)
for sid, s in specs.items():
    if s['status'] in ('draft', 'done', 'deferred') or not s['files']: continue
    st = subprocess.run(['git', 'status', '--porcelain', '--'] + s['files'], capture_output=True, text=True, cwd=root).stdout
    paths = [l[3:] for l in st.splitlines() if l.strip()]
    if paths: out['dirty'].append({'spec': sid, 'paths': paths})
wt_list, cur_wt = {}, None  # lane worktrees of this item: lane -> path
for line in subprocess.run(['git', 'worktree', 'list', '--porcelain'], capture_output=True, text=True, cwd=root).stdout.splitlines():
    if line.startswith('worktree '): cur_wt = line[9:]
    elif line.startswith(f'branch refs/heads/speclane/{slug}/') and cur_wt: wt_list[line.rsplit('/', 1)[1]] = cur_wt
for ln, wt in sorted(wt_list.items()):
    for sid in lanes.get(ln, {}).get('specs', []):
        s = specs[sid]
        if s['status'] in ('draft', 'done', 'deferred') or not s['files'] or not os.path.isdir(wt): continue
        st = subprocess.run(['git', 'status', '--porcelain', '--'] + s['files'], capture_output=True, text=True, cwd=wt).stdout
        paths = [l[3:] for l in st.splitlines() if l.strip()]
        if paths: out['dirty'].append({'spec': sid, 'paths': paths, 'worktree': wt})
# ---- §4 Build the workflow input (workflows/execute.js args) + the serial order it would run
done_lane = lambda n: all(specs[x]['status'] in ('done', 'deferred') for x in lanes[n]['specs'])  # a deferred spec counts as finished
inp = []
for n in order_in:
    send = [x for x in lanes[n]['specs'] if specs[x]['status'] in ('approved', 'committed') and x not in out['held']]
    if send:
        inp.append(dict(lane=n, worker=lanes[n]['worker'], dependsOn=[d for d in lanes[n]['deps'] if not done_lane(d)],
                        specs=[dict(specId=x, title=specs[x]['title'], specPath=os.path.relpath(specs[x]['path'], root), files=specs[x]['files'],
                                    status=specs[x]['status'], commits=specs[x]['commits'], rounds=specs[x]['rounds']) for x in send]))
out['input'] = {'workItem': slug, 'settings': settings, 'lanes': inp}
names, fin, bad = {l['lane'] for l in inp}, set(), set()
for l in inp:
    if any(d not in names for d in l['dependsOn']): bad.add(l['lane']); out['wouldSkip'].append(f'{l["lane"]}: dependency lane not runnable')
while True:
    for l in inp:
        if l['lane'] not in fin | bad and any(d in bad for d in l['dependsOn']):
            bad.add(l['lane']); out['wouldSkip'].append(f'{l["lane"]}: depends on a lane that would not run')
    nxt = next((l for l in inp if l['lane'] not in fin | bad and all(d in fin for d in l['dependsOn'])), None)
    if not nxt: break
    fin.add(nxt['lane']); out['order'].append(nxt['lane'] + ': ' + ' -> '.join(x['specId'] for x in nxt['specs']))
# Waves (only with maxParallelLanes >= 2): greedy in input order, from lanes whose dependency lanes are all planned in an
# earlier wave; a lane waits for the next wave when its ## Files meet a lane already in this one (rule 6). Every lane is
# assumed to finish; the skill re-plans after each wave. Unmerged lanes whose specs all passed converge are merged first.
par = cfg.get('maxParallelLanes')
if isinstance(par, int) and not isinstance(par, bool) and par >= 2:
    plan = [l for l in inp if l['lane'] not in bad
            and not (l['lane'] in out.get('unmerged', {}) and all(specs[x['specId']]['converge'] == 'pass' for x in l['specs']))]
    planned = {l['lane'] for l in plan}
    lane_files = {l['lane']: {os.path.normpath(f) for x in l['specs'] for f in x['files']} for l in plan}
    waves, placed = [], set()
    while len(placed) < len(plan):
        wave, used = [], set()
        for l in plan:
            n = l['lane']
            if n in placed or len(wave) >= par or lane_files[n] & used: continue
            if all(d in placed for d in l['dependsOn'] if d in planned):
                wave.append(n); used |= lane_files[n]
        if not wave: break
        waves.append(wave); placed |= set(wave)
    out['waves'] = waves
# ---- Write the reconciled cache (only with --write, and only when nothing blocks the run)
if write and not out['dirty']:
    for sid, ch in new.items():
        p = specs[sid]['path']; t = open(p).read()
        t = re.sub(r'^status:.*$', 'status: ' + specs[sid]['status'], t, count=1, flags=re.M)
        t = re.sub(r'^commits:.*$', 'commits: [' + ', '.join(specs[sid]['commits']) + ']', t, count=1, flags=re.M)
        open(p, 'w').write(t)
    out['written'] = sorted(new)
print(json.dumps(out, indent=1))
sys.exit(2 if out['dirty'] else 0)
PYEOF
```

Exit code: `0` ready, `1` pre-flight errors (including a merge, rebase, cherry-pick or revert in progress in the main tree, and unmerged lane branches while `maxParallelLanes` is unset or 1), `2` dirty tree.

Pre-flight rejects a `deferred` spec that `item_records.py defer` didn't set: it needs a non-empty `deferred_reason`, no uncommitted change to its file, and the last commit changing its `status:` line (`git log -1 -G'^status:' -- <spec>`) must have the subject `chore(items): {item} defer SPEC-NNN`.

`heldBy` (`{specId: [held specIds]}`, keyed by each `blocked` or `deferred` spec that holds others back) appears only when non-empty. Two more keys appear only when non-empty, so a run without lane branches prints what it always did: `unmerged` (`{lane: [specId]}`: specs whose `Spec:` commits are on `speclane/{item}/<lane>` but not in HEAD, left by a parallel run) `unreachable` (`{specId: [sha]}`: recorded shas that no ref contains and that matched no rewritten commit) and `rewritten` (`{specId: {oldSha: newSha}}`: recorded shas replaced by the commit a rebase or amend rewrote them into).

The output's `specs` (every spec after reconcile: title, lane, status, deps, rounds, commits, converge, blocked_reason, deferred_reason) and `laneTable` (the README lanes table) are read by `${CLAUDE_PLUGIN_ROOT}/scripts/item_state.py`. This skill doesn't print them.

### §1 Pre-flight
Always run the script **without** `--write` first. On exit `1`, stop before anything else: print each entry of `errors` and change nothing. A spec without `status:`/`lane:` is in an older format, or was written by hand without the template. Point the user to `${CLAUDE_PLUGIN_ROOT}/docs/upgrading-v4.md`.

### §2 Reconcile
Report `changes` to the user. Reconcile only moves forward:
- It fills `commits` from trailer values that match `<item>/SPEC-NNN` exactly. It doesn't search commit messages.
- `approved` becomes `committed` when a commit exists. It never sets `done` (that takes a converge pass, §8).
- It never overrides `done`, `blocked`, `skipped`, `committed` or `deferred`. A trailer commit on a `deferred` spec leaves it `deferred` (a `changes` note says so) and `--write` never records it: undefer it, approve it, then execute.
- A `skipped` spec returns to `approved` once it's no longer held.
- Trailers are read from HEAD **and** from this item's lane branches (`git log HEAD --branches='speclane/{item}/*'`). A spec committed only on a lane branch is `committed` and listed in `unmerged` under its lane. With `maxParallelLanes` unset or 1, unmerged lane branches are a pre-flight error: re-run with parallel lanes on to merge them, or delete them with `lane prune {item} --force` (§9).
- A recorded sha that no ref contains but whose commit object still exists (`git cat-file -e`) was usually rewritten: a rebase of a lane branch or of the item branch, or an amend. For a spec that isn't `draft` or `deferred`, it is replaced by one of the spec's reachable trailer commits (HEAD and the item's lane branches): first by `git patch-id --stable` against any of them (tried for every gone sha before any subject match), then by subject against those not in `commits:` before this run. Each candidate matches at most once; gone shas are taken in recorded order, candidates oldest first. The new sha takes the old one's place in `commits` (duplicates removed), the status is kept, the pair is listed in `rewritten`, and `changes` says `SPEC-NNN: recorded commit <old7> rewritten as <new7> (patch-id|subject), <status> kept`.
- The one backward move: a recorded sha that no ref contains and that matched nothing (listed in `unreachable`, e.g. after `lane prune --force`, or once `git gc` pruned the old object) is cleared from `commits`, and the spec goes back to `approved` (a `draft`, `blocked` or `deferred` spec keeps its status). `changes` says so.
- It edits frontmatter one line at a time (`status:`, `commits:`), so keys it doesn't know, such as `approved_by`, are kept.

### §3 Guard
The guard also checks every existing lane worktree of the item (`speclane/{item}/<lane>`) for uncommitted changes in its specs' `## Files`; those `dirty` entries carry the `worktree` path, and their recovery commands run there (`git -C <worktree> …`).

On exit `2`, stop. For each `dirty` entry, print the spec and its paths, then offer the user the two recovery options, and run **neither** yourself:
1. Commit the changes (if they're wanted work), or
2. Discard them: `git restore --source=HEAD --staged --worktree -- <paths>`

Never set work aside with the stash stack: it's shared with other sessions and worktrees. The dirty spec is usually the one a killed run or a failed worker was in the middle of.

### §4 Build input and run
Print `order` (lanes in run order, specs in each), `wouldSkip`, `held` ("held behind a blocked, draft or deferred spec", naming the holder from `heldBy`) and `awaiting` ("awaiting approval: set `status: approved` to include").

When the output has `waves` (only with `maxParallelLanes` ≥ 2), print them too, one line per wave (`wave 1: A, B`), in `--dry-run` as well. A wave is built greedily in lane order from lanes whose dependency lanes are in earlier waves, holds at most `maxParallelLanes` lanes, and never holds two lanes whose specs share a `## Files` path (lane rule 6). Lanes in `wouldSkip`, and unmerged lanes whose specs all passed converge (they are merged before the first wave), are not planned. The plan assumes every lane finishes; it is re-planned from real state after each wave. Without `waves` in the output, nothing here changes.

- **`--dry-run`**: stop here. You've written nothing and committed nothing, so `git log -1` is unchanged.
- If `input.lanes` is empty and there is no `unmerged` lane to merge: say there's nothing to run, and stop.
- Otherwise run the script again **with `--write`** to store the reconciled cache. Then, **without `waves`** in the output (serial mode), first do the **run start** below, then:

```
Workflow({ name: 'speclane:execute-lanes', args: <input from the script output> })
```

Pass `input` exactly as printed, `settings` included, plus `pipelineHeader` from the run start (left out when it's empty). In serial mode the workflow runs one lane at a time and returns `{ lanes, skipped }` (see `${CLAUDE_PLUGIN_ROOT}/workflows/execute.js`). §5–§8 handle the worker contract, recording results, bookkeeping and converge results.

**Run start** (right before each `Workflow` call: the serial one, and each wave's in step 5). Timing metadata only: nothing derives state from it, and a failure here never stops the run.

```bash
M="${TMPDIR:-/tmp}/speclane-run/{item}.json"
START=$(sed -n 's/.*"started": *\([0-9][0-9]*\).*/\1/p' "$M" 2>/dev/null); START=${START:-$(date +%s)}
mkdir -p "${TMPDIR:-/tmp}/speclane-run"
printf '{"started": %s, "lanes": [%s]}\n' "$START" '<this run or wave lane letters, JSON strings, e.g. "A","B">' > "$M"
echo "START=$START"
python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/item_status.py" "{item}" --pipeline-header
```

- `START` is the run's start time (epoch seconds): now, or the `started` of a marker that is already there (below). Shell state doesn't carry between Bash calls, so keep the printed value: §7 needs it.
- The run marker `${TMPDIR}/speclane-run/{item}.json` holds `started` and `lanes` (the lanes this run or wave runs). The status view reads it for its live lane progress line. When a marker is already there (an earlier run whose §7 made no commit, or one that was interrupted), keep its `started` and write only the new `lanes`: the next bookkeeping commit closes that earlier run too.
- The line `item_status.py` prints (after `START=…`) is `HEADER`. Pass it as `pipelineHeader` in the `Workflow` args, so the run's first /workflows section shows the item's pipeline. Leave `pipelineHeader` out when the line is empty.

#### Wave loop (`waves` in the output)

Every git write between waves goes through the §9 lane helper, from the main tree. Each wave is a fresh Workflow run: never pass `resumeFromRunId`. Steps, in this order:

1. **Baseline**: `lane baseline` (right after `--write`).
2. **Pending unmerged lanes first**: for each lane in the state script's `unmerged` whose specs all have `converge: pass`, in lane order: `lane merge X`, `lane remove X` and the post-merge check, exactly as in step 6. Then record with §8 on an empty return (`{"lanes": [], "skipped": []}`) with `--merged` / `--stopped`, and make the §7 bookkeeping commit. A stop ends the run here. Otherwise run `lane baseline` again, so the check's output isn't charged to the first wave.
3. **Plan**: re-run the state script with `--write` and take the first entry of `waves`. No `waves` left, or an empty `input.lanes`: the run is over (print the §7 summary).
4. **Create**: `lane create X` for each lane of the wave (one Bash call each, with a long timeout: it runs `commands.setup`). `merged: true`: run `lane remove X` and count X as merged. `ok: false` (setup failed, or the worktree couldn't be made): skip the lane, as a stop with result `setup-failed`, and print the setup `tail`.
5. **Run**: from `input`, keep the wave's lanes; give each its `workspace` (the `path` from `create`), make every `specPath` absolute (main-tree root + `specPath`) and set `dependsOn: []` (their dependency lanes are merged and `done`). Then do the **run start** (above) with the wave's lanes, and:

```
Workflow({ name: 'speclane:execute-lanes', args: { ...input, mode: 'wave', lanes: <the wave's lanes>, pipelineHeader: HEADER } })
```

Leave `pipelineHeader` out when `HEADER` is empty.

6. **Compare, then merge in input order**:
   - `lane compare <the wave's lanes>` (comma-separated, e.g. `lane compare A,B`). When it returns `moved`, a commit on the target branch since the baseline (or a rewind of it) touched a path a lane of the wave owns: every lane of the wave stops with `main-moved` and nothing merges. Print its `message`. `moved` wins over `ambiguous`; print both when both apply.
   - A changed path with `lane: null` means something edited the main tree outside every worktree: every lane of the wave stops with `ambiguous` and nothing merges. Print the paths; never discard them.
   - For each lane whose return has `finished: true`, in input order: `lane merge X`.
     - `ff`: `lane remove X`. No check: the tree equals what converge graded.
     - `merge`: `lane remove X`, then run the check in the main tree on the whole project, `commands.test` then `commands.analyze` (a command using `{files}` gets `.`). The check runs **only after a real merge commit, never after a fast-forward**. If it fails, the lane stops with `check-failed`: print `git revert -m 1 <merge sha>` (the `head` from `merge`) and **do not run it**: the user decides. Merge no more lanes in this wave (the rest stay unmerged; the next run merges them first, step 2).
     - `conflict`, `dirty-overlap` or `wrong-branch`: the lane stops with that result.
     - `main-moved` (a commit landed on the target after `compare`, touching lane X's paths; nothing merged): the lane stops with `main-moved`, printing its `error`. Merge no more lanes in this wave.
   - A lane that didn't finish (converge failed, blocked or untestable) isn't merged and isn't a stop: §8 records it as usual and its worktree stays for the next run.
7. **Record**: save the return, then §6 and §8 with `--merged <lanes that merged and whose check passed or wasn't needed>` (comma-separated; `''` when none) and one `--stopped X:<result>` per stopped lane. §8 sets `done` only for merged lanes and writes one `questions.md` entry per stopped lane.
8. **Bookkeeping**: the §7 bookkeeping commit (it includes `questions.md`).
9. **Stop or next wave**: after any stop, start **no later wave**: print the §7 summary and end the run. The same holds when a lane of this wave didn't finish (step 6): the next run picks it up, so one run never re-runs an unfinished lane. A stop **keeps the lane's worktree and branch** (except `check-failed`, whose merge is already in HEAD), and its specs stay `committed` with `blocked_reason` set to the result. Otherwise run `lane baseline` again and go back to step 3.

## §5 Worker contract

The workflow's lane worker follows this section for every spec. It's the one source of truth for how spec work is committed.

1. **Never touch `{workDir}/items/`**, with one exception: a path there that the spec's `## Files` lists explicitly may change (for example a spec that moves another work item into `archive/`). `## Files` wins for those paths only. Even when listed, never edit **this item's** spec frontmatter, its `README.md` or its `reports/`: report state in your result and this skill records it. The workflow's worker and fix prompts carry the same rule (`ITEMS_RULE` in `workflows/execute.js`).
2. **One commit per spec**, made only after its checks pass:

```bash
git add -- <new/modified path> <another path>      # each path is its own argument; zsh won't split a variable
git rm -r -- <deleted path>                        # deletions: git add fails on a path that's gone from disk
git mv <old> <new>                                 # moves: then pass BOTH old and new paths below
git commit --only -F <msgfile> -- <every new, modified, deleted, old and new path>
```

   - `--only` commits exactly those paths and leaves anything else in the tree or index alone.
   - `<msgfile>` is written **outside the repo** (the session scratchpad, or `${TMPDIR:-/tmp}`). Its last paragraph is the trailer block:

```
<type>(<scope>): <summary>

<what and why, short>

Spec: <item>/SPEC-NNN
Refs: #N
```

   - Use exactly one `Spec:` trailer. Add `Refs: #N` only if the work-item README names an issue. Never use `fixes`/`closes`: the closing keyword goes in the `--no-ff` merge commit, once the whole item is done.
3. **Paths** = the spec's `## Files` (rule 1 limits any under `{workDir}/items/`) plus derived files (tests for the changed code, and the project's `derivedFiles` from `.claude/speclane.json`, which the workflow prompt lists). Anything else you had to change goes in `deviations`.
4. **On failure, stop.** Return `failedAt`/`failure`. **Leave your partial edits in place**: don't discard, revert or set them aside. The user decides (§7 prints the commands).
5. **In a lane worktree** (parallel runs: the prompt names a workspace, `<worktreeDir>/{item}/<lane>`):
   - Your Bash cwd resets between calls, so run every Bash command as `cd <workspace> && …`, and use absolute paths in Read/Edit/Write/Glob/Grep (relative paths resolve to the session's tree, not yours).
   - Read the spec, contract and context files from the absolute main-tree paths the prompt gives: the item folder is usually uncommitted and not in your worktree. Edit, stage and commit code only inside the workspace.
   - Worktrees share one `.git`, so commit as `git -c gc.auto=0 -c maintenance.auto=false commit --only -F <msgfile> -- <paths>` (same paths and message file as rule 2). If it fails on an `index.lock` or `packed-refs.lock` error, retry it once; a second failure is a failure (rule 4).
   - The grader grades at the workspace's HEAD (`git -C <workspace>`). Without a workspace, none of this applies.

## §6 Write results

After the workflow returns, save its return to `{returnFile}`: run `printf '%s\n' "${TMPDIR:-/tmp}"` once and use `<that folder>/speclane-{item}-return.json` (an absolute path, outside the repo; the `Write` tool doesn't expand variables). Then run the results script. It's the only thing that writes spec state from a run:

```bash
python3 -I - "{workDir}/items/{item}" "{returnFile}" <<'PYEOF'
import json, os, re, subprocess, sys, datetime
item, ret = sys.argv[1].rstrip('/'), json.load(open(sys.argv[2]))
slug = os.path.basename(item)
def fm(t, k):  # frontmatter value; a trailing '# comment' is dropped unless the value is quoted
    m = re.search(r'^' + k + r':[ \t]*(.*)$', t, re.M)
    if not m: return None
    v = m.group(1).strip()
    q = re.match(r'(["\'])((?:\\.|(?!\1).)*)\1', v)
    return q.group(2) if q else re.sub(r'\s+#.*$', '', v).strip('"\'')
specs = {}
for f in sorted(os.listdir(os.path.join(item, 'specs'))):
    if not f.endswith('.md'): continue
    p = os.path.join(item, 'specs', f); t = open(p).read()
    sec = re.search(r'^## Files[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    specs[fm(t, 'id')] = dict(path=p, text=t, status=fm(t, 'status'), lane=fm(t, 'lane'),
        commits=re.findall(r'[0-9a-f]{7,40}', fm(t, 'commits') or ''), reason=None,
        files=[m.strip() for m in re.findall(r'^\|\s*(?:CREATE|MODIFY|DELETE|TEST)\s*\|\s*`([^`]+)`', sec.group(1), re.M)] if sec else [])
lane_specs = {}
for sid, s in sorted(specs.items()): lane_specs.setdefault(s['lane'], []).append(sid)
readme = open(os.path.join(item, 'README.md')).read()
for m in re.finditer(r'^\|\s*([A-Z])\s*\|\s*(SPEC[^|]*)\|', readme, re.M): lane_specs[m.group(1)] = re.findall(r'SPEC-\d+', m.group(2))
out = {'item': slug, 'interrupted': [], 'failed': [], 'skippedLanes': [], 'deviations': 0}
changed = set()
def setstatus(sid, st, reason=None):
    s = specs[sid]
    if s['status'] != st or reason: s['status'] = st; s['reason'] = reason; changed.add(sid)
for r in ret.get('lanes', []):
    for sid in r.get('completed', []):
        s = specs[sid]; add = [x for x in r.get('commits', {}).get(sid, []) if not any(x.startswith(h) or h.startswith(x) for h in s['commits'])]
        if add: s['commits'] += add; changed.add(sid)
        if s['status'] == 'approved' and s['commits']: setstatus(sid, 'committed')
    x = r.get('failedAt')
    if x and (r.get('failure') or '').startswith('worker returned no result'):
        out['interrupted'].append(r['lane'])  # dead agent: leave state for the next reconcile
    elif x:
        setstatus(x, 'blocked', (r.get('failure') or 'worker failed').replace('\n', ' '))
        st = subprocess.run(['git', 'status', '--porcelain', '--'] + specs[x]['files'], capture_output=True, text=True).stdout
        out['failed'].append({'spec': x, 'reason': specs[x]['reason'], 'dirty': [l[3:] for l in st.splitlines() if l.strip()]})
        mates = lane_specs[r['lane']]
        for m in mates[mates.index(x) + 1:]:
            if specs[m]['status'] == 'approved': setstatus(m, 'skipped')
    devs = r.get('deviations', [])
    if devs:
        os.makedirs(os.path.join(item, 'reports'), exist_ok=True)
        with open(os.path.join(item, 'reports', 'deviations.md'), 'a') as f:
            f.write(f"\n## {datetime.date.today()} · lane {r['lane']}\n\n| Spec | What | Why | Paths |\n|------|------|-----|-------|\n")
            for d in devs: f.write(f"| {d['specId']} | {d['what']} | {d['why']} | {', '.join(d.get('paths', []))} |\n")
        out['deviations'] += len(devs)
for sk in ret.get('skipped', []):
    out['skippedLanes'].append(sk)
    for sid in lane_specs.get(sk['lane'], []):
        if specs[sid]['status'] == 'approved': setstatus(sid, 'skipped')
for sid in changed:
    s = specs[sid]; t = s['text']
    t = re.sub(r'^status:.*$', 'status: ' + s['status'], t, count=1, flags=re.M)
    t = re.sub(r'^commits:.*$', 'commits: [' + ', '.join(s['commits']) + ']', t, count=1, flags=re.M)
    if s['reason'] is not None: t = re.sub(r'^blocked_reason:.*$', 'blocked_reason: ' + json.dumps(s['reason']), t, count=1, flags=re.M)
    open(s['path'], 'w').write(t)
def sync_readme(item, status):  # README "## Specifications" Status column <- frontmatter status
    p = os.path.join(item, 'README.md'); t = open(p).read(); moved = []
    sec = re.search(r'^## Specifications[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    if not sec: return moved
    def row(m):
        cells = m.group(0).split('|'); ids = re.findall(r'SPEC-\d+', cells[1])
        if len(cells) < 4 or not ids or ids[0] not in status or cells[-2].strip() == status[ids[0]]: return m.group(0)
        moved.append(f'{ids[0]}: {cells[-2].strip()} -> {status[ids[0]]}'); cells[-2] = f' {status[ids[0]]} '; return '|'.join(cells)
    body = re.sub(r'^\|.*\|[ \t]*$', row, sec.group(1), flags=re.M)
    if moved: open(p, 'w').write(t[:sec.start(1)] + body + t[sec.end(1):])
    return moved
out['readme'] = sync_readme(item, {k: v['status'] for k, v in specs.items()})
by = lambda st: sorted(k for k, v in specs.items() if v['status'] == st)
out.update(written=sorted(changed), done=by('done'), committed=by('committed'), skipped=by('skipped'), awaiting=by('draft'),
           blocked=[{'spec': k, 'reason': fm(open(specs[k]['path']).read(), 'blocked_reason')} for k in by('blocked')])
print(json.dumps(out, indent=1))
PYEOF
```

- Completed specs get their new commit shas. `approved` becomes `committed` (`done` needs converge, §8).
- `failedAt` makes that spec `blocked`, with the failure as `blocked_reason`. Its uncommitted later lane-mates become `skipped`. A dead worker (no result) only goes in `interrupted`: the next run's reconcile picks up whatever it committed.
- Lanes the workflow skipped: their `approved` specs become `skipped`. `committed` ones stay `committed`.
- `deviations` are appended to `reports/deviations.md` as a dated table per lane.
- The work-item README's **Specifications** table gets its Status column rewritten from frontmatter (`readme` in the output lists each row it moved). §8 does the same after converge, so the README matches the frontmatter in the bookkeeping commit. Frontmatter stays the source; the column is a copy.

## §7 Bookkeeping, summary, single-spec mode

**Bookkeeping commit** after every run that changed item files (never in `--dry-run`). It carries no `Spec:` trailer, so trailer reconcile never mistakes it for spec work:

```bash
git add -- "{workDir}/items/{item}"
git diff --cached --quiet -- "{workDir}/items/{item}" || git commit --only -m "chore(specs): {item} status" -m "Started: {START}" -- "{workDir}/items/{item}"
```

- `{START}` is the run marker's `started`: the start of the first run this commit closes (§4 run start). The `Started:` trailer is timing metadata for the status view's timeline; nothing derives state from it. With no marker (no `Workflow` run since the last bookkeeping commit, e.g. wave step 2), leave out `-m "Started: {START}"`.
- After §7, remove the marker when the commit was made: `rm -f "${TMPDIR:-/tmp}/speclane-run/{item}.json"`. When no commit was made (nothing staged), keep the marker: its `started` goes on the next bookkeeping commit.

**Summary** for the user, from the results script output:

```markdown
## speclane:execute: {item}

| Done | Committed (awaiting converge) | Blocked | Skipped | Awaiting approval |
|------|-------------------------------|---------|---------|-------------------|
| SPEC-001 | SPEC-004 | SPEC-002 | SPEC-003 | SPEC-005 |

**Blocked**
- SPEC-002: {blocked_reason}
  Uncommitted edits it left: {dirty paths}. Keep them by committing, or discard them:
  `git restore --source=HEAD --staged --worktree -- {dirty paths}`

**Held behind a blocked, draft or deferred spec**: {held spec} (behind {holder from heldBy})
**Skipped lanes**: {lane}: {reason}
**Deviations**: {N} recorded in reports/deviations.md
**Interrupted lanes**: {lane} (worker died; re-run to reconcile and continue)

**Stopped lanes** (wave runs; each has a question in questions.md: {Q id})
- Lane {X}: {result}, specs {ids} stay `committed`. {recovery for the result, below}

**Kept workspaces** (wave runs: every lane worktree still on disk, from `lane status`)
- Lane {X}: `{path}` on `speclane/{item}/{X}` ({result, or "not finished"})
  Inspect: `git -C {path} log --oneline {target}..HEAD`
  Delete it and its commits: the §9 helper's `remove {X} --force` (prints which specs' shas it clears)

Recovery by result, then tick the question and run `/speclane:next {item}` (the next run retries the merge first):
- `conflict`: merge by hand, `git merge --no-ff speclane/{item}/{X}`, resolve, commit; or fix the lane in its worktree.
- `dirty-overlap`: commit or discard the listed main-tree paths ({paths}).
- `wrong-branch`: `git switch {target}`.
- `check-failed`: the merge is in HEAD. Fix forward, or undo it with `git revert -m 1 {merge sha}` (not run by this skill).
- `ambiguous`: the listed paths changed in the main tree outside every worktree: commit them or `git restore --source=HEAD --staged --worktree -- {paths}`.
- `main-moved`: a commit on {target} during the wave touched the lane's paths (printed above). Look at that commit. If the lane's work still holds, tick the question and re-run: that accepts the lane as graded (the next run merges it first as a real merge commit and runs the post-merge check, but converge doesn't grade it again). Otherwise revert the outside commit, or fix the lane in its worktree, before re-running.
- `setup-failed`: fix `commands.setup` (its output tail is above).

**Needs your decision** (converge `untestable`: not a pass, so the spec stays `committed`)
- SPEC-004: untestable (1/4)
  - {each untestable criterion's text}
  Either check it yourself, then set `status: done` and `converge: manual` and note the evidence on its `UNTESTABLE` checklist line; or rewrite the criterion so it can be checked and re-run (the next run grades it again).

**To unblock** a spec: fix the cause, then set `status: approved` and `rounds: 0` and clear `blocked_reason` in its frontmatter.
**To resume**: `/speclane:execute {item}` (every run reconciles and continues).
```

Omit empty rows and sections.

**Single-spec mode** (`/speclane:execute {item} SPEC-NNN`): run §1–§3 as usual (the state script with `--write`; stop on exit `1` or `2` as usual). Then **always** run this check, even if you expect it to refuse: it is the only thing that decides whether the spec may run, and it builds the one-spec lane. It refuses unless every `depends_on` spec **and every earlier lane-mate** is `done`, and refuses a spec whose lane has unmerged commits on its lane branch (single-spec mode always runs in the main tree; a full run merges the lane first):

```bash
python3 -I - "{workDir}/items/{item}" SPEC-NNN "${CLAUDE_SKILL_DIR}" <<'PYEOF'
import json, os, re, subprocess, sys
item, target = sys.argv[1].rstrip('/'), sys.argv[2]
skill_dir = sys.argv[3] if len(sys.argv) > 3 else ''
root = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True).stdout.strip()
cfg_path = os.path.join(root, '.claude', 'speclane.json')
try: cfg = json.load(open(cfg_path)) if os.path.exists(cfg_path) else {}
except ValueError as e: print(json.dumps({'refused': f'.claude/speclane.json is not valid JSON: {e}'})); sys.exit(1)
settings = dict(workDir=cfg.get('workDir', '.claude/work'), contractFile=os.path.join(skill_dir, 'SKILL.md') if skill_dir else '',
                commands=cfg.get('commands', {}), derivedFiles=cfg.get('derivedFiles', []),
                contextFiles=cfg.get('contextFiles', []), mcpTools=cfg.get('mcpTools', []), graderModel=cfg.get('graderModel'))
settings.update({k: cfg[k] for k in ('maxParallelLanes', 'maxParallelGraders', 'worktreeDir') if k in cfg})  # only when set: output unchanged without them
def fm(t, k):  # frontmatter value; a trailing '# comment' is dropped unless the value is quoted
    m = re.search(r'^' + k + r':[ \t]*(.*)$', t, re.M)
    if not m: return None
    v = m.group(1).strip()
    q = re.match(r'(["\'])((?:\\.|(?!\1).)*)\1', v)
    return q.group(2) if q else re.sub(r'\s+#.*$', '', v).strip('"\'')
specs = {}
for f in sorted(os.listdir(os.path.join(item, 'specs'))):
    if f.endswith('.md'):
        p = os.path.join(item, 'specs', f); t = open(p).read(); sec = re.search(r'^## Files[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
        specs[fm(t, 'id')] = dict(path=p, title=re.sub(r'\\(.)', r'\1', fm(t, 'title') or ''), status=fm(t, 'status'), lane=fm(t, 'lane'), deps=re.findall(r'SPEC-\d+', fm(t, 'depends_on') or ''),
            commits=re.findall(r'[0-9a-f]{7,40}', fm(t, 'commits') or ''), rounds=int(fm(t, 'rounds') or 0),
            files=[m.strip() for m in re.findall(r'^\|\s*(?:CREATE|MODIFY|DELETE|TEST)\s*\|\s*`([^`]+)`', sec.group(1), re.M)] if sec else [])
lanes = {m.group(1): dict(specs=re.findall(r'SPEC-\d+', m.group(2)), worker=m.group(3))
         for m in re.finditer(r'^\|\s*([A-Z])\s*\|\s*(SPEC[^|]*)\|\s*(\w+)\s*\|', open(os.path.join(item, 'README.md')).read(), re.M)}
if target not in specs: print(json.dumps({'refused': f'{target} not found'})); sys.exit(1)
s = specs[target]; mates = lanes[s['lane']]['specs']
lb = f'speclane/{os.path.basename(item)}/{s["lane"]}'  # single-spec mode stays serial: an unmerged lane goes through a full run
if any(v.strip().startswith(os.path.basename(item) + '/') for v in subprocess.run(['git', 'log', lb, '--not', 'HEAD', '--format=%(trailers:key=Spec,valueonly)', '--'],
                                                                                  capture_output=True, text=True, cwd=root).stdout.splitlines()):
    print(json.dumps({'refused': f'lane {s["lane"]} has unmerged spec commits on {lb}: run the full /speclane:execute {os.path.basename(item)} to merge them first'})); sys.exit(1)
blocking = [d for d in dict.fromkeys(s['deps'] + mates[:mates.index(target)]) if specs[d]['status'] != 'done']
if blocking: print(json.dumps({'refused': f'{target} needs these done first: ' + ', '.join(f'{d} ({specs[d]["status"]})' for d in blocking)})); sys.exit(1)
if s['status'] not in ('approved', 'committed'): print(json.dumps({'refused': f'{target} is {s["status"]}; only approved or committed specs run'})); sys.exit(1)
print(json.dumps({'workItem': os.path.basename(item), 'settings': settings, 'lanes': [dict(lane=s['lane'], worker=lanes[s['lane']]['worker'], dependsOn=[],
    specs=[dict(specId=target, title=s['title'], specPath=s['path'], files=s['files'], status=s['status'], commits=s['commits'], rounds=s['rounds'])])]}))
PYEOF
```

On exit `1`, print `refused`. If the state script's output listed `written` specs, make the §7 bookkeeping commit (reconcile only moves state forward, so it's safe to keep); then stop. Otherwise pass the printed JSON to `Workflow({ name: 'speclane:execute-lanes', args: … })`, then run §6, §8 and §7 as usual. Single-spec mode never runs `/speclane:finalize`.

## §8 Write converge results

The workflow converges each lane with the independent `speclane:converge` agent (pinned `claude-opus-4-6`). It runs fix rounds itself and stops a lane at 3 failed rounds. Before grading at a new HEAD, the read-only `speclane:suite` agent runs the project's test and analyze commands once (those without `{files}`), logging their output in the repository's git directory; when they pass, up to `maxParallelGraders` graders (default 4) run at once and read those logs instead of re-running the suite. A failing or unusable shared run, a worker that stopped mid-lane, or `maxParallelGraders: 1`, grades one spec at a time. None of this changes the return below. Its return carries, per lane:
- `converge`: `{ specId: { result, rounds, criteria, outOfScope } }`
- `blocked`: `[{ specId, reason }]`
- `notRun`: specIds

Run this **after §6**, on the same saved return, and **before** the §7 bookkeeping commit. A serial run passes neither option. A wave run (§4) always passes `--merged` (an empty value, `--merged ''`, when no lane merged) and one `--stopped <lane>:<result>` per stopped lane:

```bash
python3 -I - "{workDir}/items/{item}" "{returnFile}" [--merged A,B] [--stopped <lane>:<result>]... <<'PYEOF'
import json, os, re, sys, datetime
item, ret = sys.argv[1].rstrip('/'), json.load(open(sys.argv[2]))
merged, stopped, opts = None, {}, sys.argv[3:]  # merged None = serial mode: every pass may become done
def one_line(t):  # every line terminator (whatever str.splitlines() splits on) becomes a space
    return ''.join(l.splitlines()[0] + ' ' if l.splitlines()[0] != l else l for l in str(t).splitlines(True))
while opts:
    o = opts.pop(0); v = opts.pop(0) if opts else None
    if o == '--merged' and v is not None: merged = (merged or set()) | {x.strip() for x in v.split(',') if x.strip()}
    elif o == '--stopped' and v and ':' in v: stopped[v.split(':', 1)[0].strip()] = one_line(v.split(':', 1)[1].strip())
    else: print(json.dumps({'error': f'bad option {o} {v!r}: use --merged A,B and --stopped <lane>:<result>'})); sys.exit(1)
wave = merged is not None or bool(stopped)
if wave: merged = (merged or set()) - set(stopped)  # a stopped lane never counts as merged
def fm(t, k):  # frontmatter value; a trailing '# comment' is dropped unless the value is quoted
    m = re.search(r'^' + k + r':[ \t]*(.*)$', t, re.M)
    if not m: return None
    v = m.group(1).strip()
    q = re.match(r'(["\'])((?:\\.|(?!\1).)*)\1', v)
    return q.group(2) if q else re.sub(r'\s+#.*$', '', v).strip('"\'')
specs = {}
for f in sorted(os.listdir(os.path.join(item, 'specs'))):
    if f.endswith('.md'):
        p = os.path.join(item, 'specs', f); t = open(p).read()
        specs[fm(t, 'id')] = dict(path=p, text=t, status=fm(t, 'status'), lane=fm(t, 'lane'))
lanes = {m.group(1): re.findall(r'SPEC-\d+', m.group(2))
         for m in re.finditer(r'^\|\s*([A-Z])\s*\|\s*(SPEC[^|]*)\|', open(os.path.join(item, 'README.md')).read(), re.M)}
def setf(sid, key, val):
    s = specs[sid]; s['text'] = re.sub(r'^' + key + r':.*$', f'{key}: {val}', s['text'], count=1, flags=re.M)
    if key == 'status': s['status'] = val
blocked = {sid for sid, s in specs.items() if s['status'] == 'blocked'}
for r in ret.get('lanes', []):
    for b in r.get('blocked', []): blocked.add(b['specId'])
out = {'done': [], 'failed': [], 'untestable': [], 'blocked': [], 'skipped': [], 'heldPass': []}
if wave: out.update(unmerged=[], stopped=[])
today = datetime.date.today()
for r in ret.get('lanes', []):
    for sid, c in r.get('converge', {}).items():
        setf(sid, 'converge', c['result']); setf(sid, 'rounds', c['rounds'])
        lines = [f'<!-- converge {today}, round {c["rounds"]} -->']
        for cr in c.get('criteria', []):
            tag = {'pass': '- [x] PASS', 'fail': '- [ ] FAIL', 'untestable': '- [ ] UNTESTABLE'}[cr['status']]
            lines.append(f'{tag}: {cr["text"]} ({cr["ref"]})' + (f' (introduced by {cr["introducedBy"]})' if cr.get('introducedBy') else ''))
        lines += [f'- [ ] OUT OF SCOPE: {p}' for p in c.get('outOfScope', [])]
        s = specs[sid]
        if '### Converge Checklist' not in s['text']: s['text'] = s['text'].rstrip('\n') + '\n\n### Converge Checklist\n'
        s['text'] = re.sub(r'(### Converge Checklist[ \t]*\n)(?:.*\n?)*\Z', lambda m: m.group(1) + '\n'.join(lines) + '\n', s['text'], count=1)
        mates = lanes[s['lane']]
        held = any(m in blocked for m in mates[:mates.index(sid)])
        if c['result'] == 'pass' and s['status'] == 'committed' and sid not in blocked:
            if held: out['heldPass'].append(sid)       # passed, but behind a blocked spec: stays committed
            elif wave and s['lane'] not in merged: out['unmerged'].append(sid)  # passed, but its lane isn't merged
            else: setf(sid, 'status', 'done'); setf(sid, 'blocked_reason', 'null'); out['done'].append(sid)
        elif c['result'].startswith('untestable'):     # not a pass: stays committed until you decide
            out['untestable'].append({'spec': sid, 'result': c['result'],
                                      'criteria': [cr['text'] for cr in c.get('criteria', []) if cr['status'] == 'untestable']})
        elif c['result'] != 'pass': out['failed'].append(sid)
    for b in r.get('blocked', []):
        setf(b['specId'], 'status', 'blocked'); setf(b['specId'], 'blocked_reason', json.dumps(b['reason'])); out['blocked'].append(b['specId'])
    for sid in r.get('notRun', []):
        if specs[sid]['status'] == 'approved': setf(sid, 'status', 'skipped'); setf(sid, 'blocked_reason', 'null'); out['skipped'].append(sid)
if wave:  # lanes not in this return (e.g. pending lanes merged before the first wave) whose specs already passed converge
    graded = {sid for r in ret.get('lanes', []) for sid in r.get('converge', {})}
    for sid, s in sorted(specs.items()):
        if sid in graded or sid in blocked or s['status'] != 'committed' or fm(s['text'], 'converge') != 'pass': continue
        mates = lanes.get(s['lane']) or []
        if any(m in blocked for m in (mates[:mates.index(sid)] if sid in mates else [])): out['heldPass'].append(sid)
        elif s['lane'] in merged: setf(sid, 'status', 'done'); setf(sid, 'blocked_reason', 'null'); out['done'].append(sid)
        else: out['unmerged'].append(sid)
    qp = os.path.join(item, 'questions.md'); qt = open(qp).read() if os.path.exists(qp) else ''
    for ln, res in stopped.items():  # the lane keeps its worktree and branch; its committed specs say why
        for sid, s in sorted(specs.items()):
            if (s['lane'] == ln or sid in lanes.get(ln, [])) and s['status'] == 'committed': setf(sid, 'blocked_reason', json.dumps(res))
        lane_txt = one_line(ln)
        if any(f'Lane {lane_txt} stopped:' in l and '(execute,' in l for l in qt.splitlines() if re.match(r'\s*- \[ \] ', l)):
            out['stopped'].append({'lane': ln, 'result': res, 'question': None}); continue  # one open entry per lane
        n = max([int(x) for x in re.findall(r'^\s*- \[[ xX]\] Q(\d+):', qt, re.M)] or [0]) + 1
        line = one_line(f'- [ ] Q{n}: Lane {lane_txt} stopped: {res}. Resolve it (see the run summary), tick this entry, '
                        f'then run /speclane:next {os.path.basename(item)}. (execute, {today.isoformat()})')
        qt = (qt if not qt or qt.endswith('\n') else qt + '\n') + line + '\n'
        out['stopped'].append({'lane': ln, 'result': res, 'question': f'Q{n}'})
    if qt != (open(qp).read() if os.path.exists(qp) else ''): open(qp, 'w').write(qt)
for s in specs.values():
    if s['text'] != open(s['path']).read(): open(s['path'], 'w').write(s['text'])
def sync_readme(item, status):  # README "## Specifications" Status column <- frontmatter status
    p = os.path.join(item, 'README.md'); t = open(p).read(); moved = []
    sec = re.search(r'^## Specifications[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    if not sec: return moved
    def row(m):
        cells = m.group(0).split('|'); ids = re.findall(r'SPEC-\d+', cells[1])
        if len(cells) < 4 or not ids or ids[0] not in status or cells[-2].strip() == status[ids[0]]: return m.group(0)
        moved.append(f'{ids[0]}: {cells[-2].strip()} -> {status[ids[0]]}'); cells[-2] = f' {status[ids[0]]} '; return '|'.join(cells)
    body = re.sub(r'^\|.*\|[ \t]*$', row, sec.group(1), flags=re.M)
    if moved: open(p, 'w').write(t[:sec.start(1)] + body + t[sec.end(1):])
    return moved
out['readme'] = sync_readme(item, {k: v['status'] for k, v in specs.items()})
print(json.dumps(out, indent=1))
PYEOF
```

- **`pass`** on a `committed` spec makes it `done`, with a checklist of `file:line` evidence. Exception: if an earlier lane-mate is blocked, it stays `committed` (`heldPass`), so nothing is marked done behind a blocked spec.
- **`untestable (n/m)`**: no criterion failed, but the grader couldn't decide n of m. That is **not** a pass: the spec stays `committed` with `converge: untestable (n/m)`, the workflow ran no fix round, and lanes that depend on its lane were skipped. List it in the §7 summary under **Needs your decision**. Never mark it `done` yourself.
- **`fail`** without hitting the cap only happens if the run was cut short. The spec stays `committed` with `converge: fail (n/m)`, and the next run converges it first.
- **`blocked`**: status `blocked`, plus `blocked_reason` and `rounds`. Add these to the §7 summary with the unblock procedure.
- **`notRun`**: approved specs the lane never reached become `skipped`. They return to `approved` automatically once they're no longer held (§2).
- **Wave runs** (`--merged` / `--stopped`): a lane is finished only when converge passed, `lane merge` returned `ff` or `merge`, and the post-merge check passed or wasn't needed. So only specs of lanes in `--merged` become `done`; every other `pass` spec stays `committed` and is listed in `unmerged`. A lane in `--merged` that isn't in this return (a pending unmerged lane merged before the first wave) has its `committed` specs whose `converge` is already `pass` made `done`.
- **`--stopped X:<result>`** (`conflict`, `dirty-overlap`, `wrong-branch`, `main-moved`, `check-failed`, `ambiguous`, `setup-failed`): lane X's `committed` specs get `blocked_reason: "<result>"` (status unchanged, so the next run retries the merge), and `questions.md` (created if missing) gains one line, unless an open line already contains `Lane X stopped:` and `(execute,`:
  `- [ ] Q<n>: Lane X stopped: <result>. Resolve it (see the run summary), tick this entry, then run /speclane:next {item}. (execute, <YYYY-MM-DD>)`
  `<n>` is the highest existing `Q` number plus one. Every line terminator in the text becomes a space, so the entry is exactly one line (the open-entry reader matches `^\s*- \[ \] (Q\d+)\b` on any line). `stopped` in the output lists each lane, its result and the new `Q` id (`null` when an open entry already existed). The recovery commands go in the §7 summary, never in `questions.md`.
- Without `--merged` and `--stopped` (serial runs), nothing in this list applies and the output has no `unmerged` or `stopped` key.

Then make the §7 bookkeeping commit and print the summary.

**Board shipping** (ADR-0005): the very last step of a run, after the summary is printed. Skip it on `--dry-run`. It sends the board outbox to the board when one is configured (without `board` in `.claude/speclane.json`, or without credentials, it prints `skipped` and makes no network call):

```bash
python3 -I "${CLAUDE_PLUGIN_ROOT}/scripts/board_ship.py"
```

It is **non-fatal**: whatever it prints or returns, it never changes the run's result, and nothing else runs after it. Print nothing from it unless its JSON has a `warning`; then print that one line.

## §9 Lane helper (parallel runs)

Parallel runs (`maxParallelLanes` ≥ 2) do every git write between waves through this helper: lane worktrees, their merges, their removal and the main-tree baseline. Run it from the repo root (the main tree, never a lane worktree) through Bash, one subcommand per call, and give `create` an explicit long timeout because it runs `commands.setup`. It prints JSON and exits `0` when `ok`, else `1`. A lane `X` lives in the worktree `<root>/<worktreeDir>/{item}/X` (`worktreeDir` defaults to `.speclane/worktrees`) on the branch `speclane/{item}/X`; the run's state (merge target, per-lane base, baseline, and the baseline's `head`, `head_branch` and `own`: the HEAD and branch at `baseline`, and the lane tips and merge commits this helper merged since) is kept in `$(git rev-parse --git-common-dir)/speclane/{item}.json`. Its delimiter is `LANEEOF`, not `PYEOF`, so readers of the first `PYEOF` heredoc (the state script) are unaffected.

```bash
python3 -I - "{workDir}/items/{item}" <create|merge|remove|prune|status|baseline|compare> [<lane> | <lanes, for compare: A,B>] [--force] <<'LANEEOF'
import json, os, re, shutil, subprocess, sys
args = [a for a in sys.argv[1:] if a != '--force']; force = '--force' in sys.argv[1:]
item = args[0].rstrip('/') if args else ''; cmd = args[1] if len(args) > 1 else ''; lane = args[2] if len(args) > 2 else None
slug = os.path.basename(item)
def git(*a, cwd=None, check=False):
    r = subprocess.run(['git', *a], capture_output=True, text=True, cwd=cwd or root)
    if check and r.returncode: raise RuntimeError(f'git {" ".join(a)}: {r.stderr.strip()}')
    return r
def done(ok, **kw):
    print(json.dumps(dict(ok=ok, **kw), indent=1)); sys.exit(0 if ok else 1)
root = subprocess.run(['git', 'rev-parse', '--show-toplevel'], capture_output=True, text=True).stdout.strip()
if not root: done(False, error='not inside a git repository')
if cmd not in ('create', 'merge', 'remove', 'prune', 'status', 'baseline', 'compare'):
    done(False, error=f'unknown command {cmd!r}: create|merge|remove|prune|status|baseline|compare')
if cmd in ('create', 'merge', 'remove') and not (lane and re.fullmatch(r'[A-Z]', lane)): done(False, error=f'{cmd}: needs a lane (A-Z)')
if cmd == 'compare' and lane and not re.fullmatch(r'[A-Z](,[A-Z])*', lane): done(False, error=f'compare: lanes must be like A,B, got {lane!r}')
if not os.path.isdir(os.path.join(item, 'specs')): done(False, error=f'{item}: no specs/ folder')
branch_now = git('symbolic-ref', '-q', '--short', 'HEAD').stdout.strip()
if branch_now.startswith('speclane/'): done(False, error=f'the main tree is on lane branch {branch_now}: run this from the session worktree, not a lane worktree')
item_rel = os.path.normpath(os.path.relpath(os.path.abspath(item), root))
cfg_path = os.path.join(root, '.claude', 'speclane.json'); cfg = {}
if os.path.exists(cfg_path):
    try: cfg = json.load(open(cfg_path))
    except ValueError as e: done(False, error=f'.claude/speclane.json is not valid JSON: {e}')
wt_dir = os.path.normpath(cfg.get('worktreeDir') or '.speclane/worktrees').strip('/')
common = os.path.join(root, git('rev-parse', '--git-common-dir', check=True).stdout.strip())
state_path = os.path.join(common, 'speclane', slug + '.json')
state = json.load(open(state_path)) if os.path.exists(state_path) else {}
def save():  # atomic: written after every merge
    os.makedirs(os.path.dirname(state_path), exist_ok=True)
    tmp = f'{state_path}.{os.getpid()}.tmp'
    with open(tmp, 'w') as f: json.dump(state, f, indent=1)
    os.replace(tmp, state_path)
def br(l): return f'speclane/{slug}/{l}'
def wt_path(l): return os.path.join(root, wt_dir, slug, l)
def rev(ref): r = git('rev-parse', '-q', '--verify', ref + '^{commit}'); return r.stdout.strip() if r.returncode == 0 else None
def ahead(b): return int(git('rev-list', '--count', 'HEAD..' + b).stdout.strip() or 0)
def merged(l):  # every lane commit is in HEAD, and the lane has commits of its own (a fresh branch isn't "merged")
    tip = rev(br(l))
    if not tip or ahead(br(l)): return False
    base = state.get('lanes', {}).get(l, {}).get('base')
    return tip != base
def worktrees():  # path -> branch (refs/heads/... stripped), for every registered worktree
    out, cur = {}, None
    for line in git('worktree', 'list', '--porcelain').stdout.splitlines():
        if line.startswith('worktree '): cur = os.path.realpath(line[9:]); out[cur] = None
        elif line.startswith('branch ') and cur: out[cur] = line[7:].replace('refs/heads/', '', 1)
    return out
def has_wt(l): return os.path.realpath(wt_path(l)) in worktrees()
def lane_branches(): return sorted(x.rsplit('/', 1)[1] for x in git('for-each-ref', '--format=%(refname:short)', f'refs/heads/speclane/{slug}/').stdout.split())
def ensure_exclude():
    p = os.path.join(common, 'info', 'exclude'); line = f'/{wt_dir}/'
    t = open(p).read() if os.path.exists(p) else ''
    if line not in t.splitlines():
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'a').write(('' if not t or t.endswith('\n') else '\n') + line + '\n')
def fm(t, k):
    m = re.search(r'^' + k + r':[ \t]*(.*)$', t, re.M)
    if not m: return None
    v = m.group(1).strip(); q = re.match(r'(["\'])((?:\\.|(?!\1).)*)\1', v)
    return q.group(2) if q else re.sub(r'\s+#.*$', '', v).strip('"\'')
specs = {}
for f in sorted(os.listdir(os.path.join(item, 'specs'))):
    if not f.endswith('.md'): continue
    t = open(os.path.join(item, 'specs', f)).read(); sid = fm(t, 'id')
    if not sid: continue
    sec = re.search(r'^## Files[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    specs[sid] = dict(lane=fm(t, 'lane'), commits=re.findall(r'[0-9a-f]{7,40}', fm(t, 'commits') or ''),
                      files=[m.strip() for m in re.findall(r'^\|\s*(?:CREATE|MODIFY|DELETE|TEST)\s*\|\s*`([^`]+)`', sec.group(1), re.M)] if sec else [])
def remove(l):  # -> (ok, removed, cleared, error)
    b, p = br(l), wt_path(l); tip = rev(b)
    if tip and ahead(b) and not force:
        return False, False, [], f'{b} has {ahead(b)} commit(s) not in HEAD: merge it, or re-run with --force to delete them'
    if has_wt(l) and not force and git('status', '--porcelain', '--untracked-files=no', cwd=p).stdout.strip():
        return False, False, [], f'{p} has uncommitted changes: commit or discard them, or re-run with --force'
    cleared = []
    if tip and ahead(b):
        others = [x for x in git('for-each-ref', '--format=%(objectname) %(refname)').stdout.splitlines() if x.split(' ', 1)[1] != 'refs/heads/' + b]
        only = set(git('rev-list', b, '--not', 'HEAD', *[x.split(' ', 1)[0] for x in others]).stdout.split())
        cleared = sorted(sid for sid, s in specs.items() if any(o.startswith(h) for h in s['commits'] for o in only))
    removed = False
    if has_wt(l): git('worktree', 'remove', '--force', p, check=True); removed = True
    elif os.path.isdir(p) and not os.listdir(p): os.rmdir(p)
    git('worktree', 'prune')
    if tip: git('branch', '-D', b, check=True); removed = True
    try: os.rmdir(os.path.dirname(p))  # the item's folder, once its last lane is gone
    except OSError: pass
    state.get('lanes', {}).pop(l, None); save()
    return True, removed, cleared, None
def snapshot():  # path -> [XY, blob hash or None]; skips this item's folder and the worktree folder
    raw = git('status', '--porcelain', '-z', '--untracked-files=all').stdout.split('\0'); snap, i = {}, 0
    while i < len(raw):
        e = raw[i]; i += 1
        if len(e) < 4: continue
        xy, p = e[:2], e[3:]
        if xy[0] in 'RC': i += 1  # rename/copy: the next field is the old path
        np = os.path.normpath(p)
        if np == item_rel or np.startswith(item_rel + os.sep) or np == wt_dir or np.startswith(wt_dir + os.sep): continue
        full = os.path.join(root, p)
        h = git('hash-object', '--', p).stdout.strip() if os.path.isfile(full) else None
        snap[np] = [xy, h]
    return snap
def skip_path(np): return np == item_rel or np.startswith(item_rel + os.sep) or np == wt_dir or np.startswith(wt_dir + os.sep)
def owns(l):  # the paths lane l owns: its specs' ## Files (an entry ending in / is a prefix), plus what its branch changed
    files = [f for s in specs.values() if s['lane'] == l for f in s['files']]
    exact = {os.path.normpath(f) for f in files if not f.endswith('/')}
    dirs = tuple(os.path.normpath(f) + os.sep for f in files if f.endswith('/'))
    base = state.get('lanes', {}).get(l, {}).get('base')
    if base and rev(br(l)):
        exact |= {os.path.normpath(x) for x in git('diff', '--name-only', '--no-renames', '-z', f'{base}...{br(l)}').stdout.split('\0') if x}
    return lambda p: p in exact or bool(dirs and p.startswith(dirs))
def outside(check):  # -> (moved [{commit, path, lane}], rewound) for commits on the target since baseline, not the wave's own merges
    head = state.get('head')
    if not head or state.get('head_branch') != branch_now or not rev(head): return [], False
    own = state.get('own', [])
    ours = {x for x in own if (rev(x + '^2') or '') in own}  # merge commits this helper made (their second parent is a lane tip)
    rewound = git('merge-base', '--is-ancestor', head, 'HEAD').returncode != 0
    hits = []  # (commit or None, path)
    if rewound:
        hits = [(None, os.path.normpath(p)) for p in git('diff', '--name-only', '--no-renames', '-z', head, 'HEAD').stdout.split('\0') if p]
    else:
        tips = [x for x in own if x not in ours]
        for c in git('rev-list', '--reverse', f'{head}..HEAD', '--not', *tips).stdout.split():
            if c in ours: continue
            par = rev(c + '^1')
            names = (git('diff', '--name-only', '--no-renames', '-z', par, c) if par else git('show', '--format=', '--name-only', '--no-renames', '-z', c)).stdout
            hits += [(c, os.path.normpath(p)) for p in names.split('\0') if p]
    who = {l: owns(l) for l in check}
    moved, seen = [], set()
    for c, p in hits:
        if skip_path(p): continue
        for l in sorted(check):
            if who[l](p) and (c, p, l) not in seen: seen.add((c, p, l)); moved.append(dict(commit=c, path=p, lane=l))
    order = {c: i for i, (c, _) in enumerate(hits)}
    moved.sort(key=lambda m: (order[m['commit']], m['path'], m['lane']))
    return moved, rewound
def moved_msg(moved, rewound):
    what = '; '.join(f"{m['path']} (lane {m['lane']}, " + (f"commit {m['commit'][:7]})" if m['commit'] else 'rewound branch)') for m in moved)
    return (f'{branch_now} was rewound or rewritten since the baseline' if rewound else f'commits on {branch_now} since the baseline') + f' touch lane paths: {what}'
try:
    if cmd == 'create':
        if not branch_now: done(False, error='the main tree has a detached HEAD: check out the branch the lanes should merge into')
        b, p = br(lane), wt_path(lane); head = rev('HEAD')
        if not lane_branches() or 'target' not in state: state['target'] = branch_now
        ensure_exclude()
        lanes = state.setdefault('lanes', {})
        res = dict(path=p, branch=b, target=state['target'], reused=False, merged=False, setup=dict(ran=False, ok=True, tail=''))
        if rev(b) and merged(lane):
            save(); done(True, base=lanes.get(lane, {}).get('base'), **{**res, 'merged': True})
        git('worktree', 'prune')
        if has_wt(lane): res['reused'] = True
        elif os.path.exists(p): done(False, error=f'{p} exists but is not a worktree of this repo: move it away', **res)
        elif rev(b):
            git('worktree', 'add', '-q', p, b, check=True)
            lanes.setdefault(lane, {'base': git('merge-base', 'HEAD', b).stdout.strip()})
        else:
            git('worktree', 'add', '-q', '-b', b, p, head, check=True); lanes[lane] = {'base': head}
        lanes.setdefault(lane, {'base': head}); save()
        res['base'] = lanes[lane]['base']
        setup = (cfg.get('commands') or {}).get('setup')
        run = setup.get('run') if isinstance(setup, dict) else setup
        marker = os.path.join(git('rev-parse', '--absolute-git-dir', cwd=p).stdout.strip(), 'speclane-setup-done')
        if run and not os.path.exists(marker):
            r = subprocess.run([shutil.which('zsh') or 'sh', '-c', run], cwd=p, capture_output=True, text=True)
            ok = r.returncode == 0
            res['setup'] = dict(ran=True, ok=ok, tail='\n'.join((r.stdout + r.stderr).strip().splitlines()[-20:]))
            if ok: open(marker, 'w').write(run + '\n')
        done(res['setup']['ok'], **res)
    elif cmd == 'merge':
        b = br(lane); res = dict(result=None, head=rev('HEAD'), paths=[])
        if not rev(b): done(False, error=f'no branch {b}', **res)
        if not state.get('target') or branch_now != state['target']:
            done(False, error=f'the main tree is on {branch_now or "a detached HEAD"}, the lanes were created from {state.get("target")}: switch back first',
                 **{**res, 'result': 'wrong-branch'})
        mv, rw = outside([lane])
        if mv:
            done(False, error=f'main-moved: {moved_msg(mv, rw)}. Nothing merged for lane {lane}',
                 **{**res, 'result': 'main-moved', 'paths': sorted({m['path'] for m in mv})})
        dirty = set(snapshot())
        lane_paths = {os.path.normpath(x) for x in git('diff', '--name-only', '-z', 'HEAD...' + b).stdout.split('\0') if x}
        overlap = sorted(dirty & lane_paths)
        if overlap: done(False, **{**res, 'result': 'dirty-overlap', 'paths': overlap})
        before = rev('HEAD'); tip = rev(b)
        r = git('-c', 'merge.log=false', 'merge', '--ff', '--no-edit', '-m', f'speclane: merge lane {lane} of {slug}', b)
        if r.returncode:
            conflicted = git('diff', '--name-only', '--diff-filter=U').stdout.split()
            if rev('MERGE_HEAD'): git('merge', '--abort')
            done(False, error=(r.stderr or r.stdout).strip()[-500:], **{**res, 'result': 'conflict', 'head': rev('HEAD'), 'paths': conflicted})
        after = rev('HEAD')
        state.setdefault('own', []).extend([tip] + ([after] if after not in (tip, before) else [])); save()
        done(True, **{**res, 'result': 'ff' if after in (tip, before) else 'merge', 'head': after,
                      'paths': sorted(git('diff', '--name-only', before, after).stdout.split())})
    elif cmd == 'remove':
        ok, removed, cleared, err = remove(lane)
        done(ok, removed=removed, cleared=cleared, **({'error': err} if err else {}))
    elif cmd == 'prune':
        base = os.path.join(root, wt_dir, slug)
        lanes = sorted(set(lane_branches()) | {d for d in (os.listdir(base) if os.path.isdir(base) else []) if re.fullmatch(r'[A-Z]', d)})
        removed, cleared, refused = [], set(), []
        for l in lanes:
            ok, rm, cl, err = remove(l)
            if rm: removed.append(l)
            cleared |= set(cl)
            if not ok: refused.append({'lane': l, 'error': err})
        done(not refused, removed=removed, cleared=sorted(cleared), **({'refused': refused} if refused else {}))
    elif cmd == 'status':
        base = os.path.join(root, wt_dir, slug)
        names = sorted(set(lane_branches()) | {d for d in (os.listdir(base) if os.path.isdir(base) else []) if re.fullmatch(r'[A-Z]', d)})
        done(True, target=state.get('target'), lanes=[dict(lane=l, path=wt_path(l), branch=br(l), exists=has_wt(l), merged=merged(l),
                                                           ahead=ahead(br(l)) if rev(br(l)) else 0) for l in names])
    elif cmd == 'baseline':
        ensure_exclude(); snap = snapshot(); state['baseline'] = snap
        state.update(head=rev('HEAD'), head_branch=branch_now, own=[]); save()
        done(True, entries=sorted(snap))
    elif cmd == 'compare':
        if 'baseline' not in state: done(False, error=f'no baseline recorded for {slug}: run baseline first')
        old, now = state['baseline'], snapshot()
        owners = {}
        for sid, s in specs.items():
            for f in s['files']: owners.setdefault(os.path.normpath(f), set()).add(s['lane'])
        changed = sorted(p for p in set(old) | set(now) if old.get(p) != now.get(p))
        mv, rw = outside(lane.split(',') if lane else lane_branches())
        done(True, changed=[dict(path=p, lane=next(iter(owners[p])) if len(owners.get(p, ())) == 1 else None) for p in changed],
             **(dict(moved=mv, message=moved_msg(mv, rw)) if mv else {}))
except RuntimeError as e:
    done(False, error=str(e))
LANEEOF
```

| Subcommand | Output (besides `ok`, and `error` when not ok) | What it does |
|------------|-----------------------------------------------|--------------|
| `create X` | `path, branch, base, target, reused, merged, setup: {ran, ok, tail}` | Worktree on `speclane/{item}/X` from the main tree's HEAD. Records the main tree's branch as `target` on the first create. Adds `/<worktreeDir>/` to `info/exclude` once. Runs `commands.setup` in the worktree unless its marker (in the worktree's git dir, written only on success) exists. A branch already merged into HEAD returns `merged: true` and creates nothing |
| `merge X` | `result: ff\|merge\|conflict\|dirty-overlap\|wrong-branch\|main-moved, head, paths` | Checks in this order: refuses (`wrong-branch`) if the main tree left `target`; (`main-moved`, nothing merged) when commits on the target since `baseline`, other than this helper's own merges, touch a path lane X owns (or the target was rewound), its `error` naming the paths, lane X and the commits; and (`dirty-overlap`, no merge attempted) when dirty main-tree paths meet the lane's changes. Otherwise fast-forwards or makes the merge commit `speclane: merge lane X of {item}` (no `Spec:` trailer); a failed merge is aborted, only when `MERGE_HEAD` exists, as `conflict`. On success it adds the lane tip, and the merge commit if any, to the state's `own` |
| `remove X [--force]` | `removed, cleared` | Deletes the worktree and branch. Refuses a branch with commits not in HEAD (or a worktree with uncommitted changes) unless `--force`; then `cleared` names the specs whose recorded shas exist only on that branch |
| `prune [--force]` | `removed: [lane], cleared` | `remove` for every lane of the item (`refused` lists the ones it kept) |
| `status` | `target, lanes: [{lane, path, branch, exists, merged, ahead}]` | Read-only |
| `baseline` | `entries` | Snapshots the main tree's dirty paths (with blob hashes), skipping the item folder and the worktree folder. Also records `head` (HEAD) and `head_branch`, and resets `own` to `[]` |
| `compare [A,B]` | `changed: [{path, lane}]`; `moved: [{commit, path, lane}]` and `message`, only when non-empty | `changed`: paths changed since `baseline`, each attributed to the one lane whose specs' `## Files` list it (`null` when no lane or several do). `moved`: commits on the target since `baseline` (first-parent diff, `--no-renames`), leaving out this helper's own merges, that touch a path one of the given lanes (default: every lane with a branch) owns: its specs' `## Files` (an entry ending in `/` is a prefix) or a path its branch changed since its base. A rewound target lists `git diff <head> HEAD` paths with `commit: null`. Skipped when the state has no `head` (an older helper's run) or `head_branch` isn't the current branch. Always `ok: true`: the skill decides (`main-moved`, §4 step 6) |

The `head` stays fixed during a wave, so a commit that lands between two merges is still seen by the later lane. `merge` belongs to the wave loop: run by hand long after a run, it reports `main-moved` for every commit since that run's last `baseline`, which `baseline` resets.
