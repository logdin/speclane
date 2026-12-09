#!/usr/bin/env python3
"""speclane status view: every work item on every local branch, by phase (design §6.2).

Read-only. It reads items through item_state.py's inbox scan (same branches, same worktree reads,
same "furthest copy wins" rule), so it shows exactly what `/speclane:next` would act on. It writes
one file outside the repository: a self-contained HTML page, by default
${TMPDIR}/speclane-status.html. Nothing in any working tree, index, ref or commit changes; the scan's
temporary worktrees are created and removed as for the inbox.

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/item_status.py                every item: a markdown table, then the HTML path
  python3 -I scripts/item_status.py <item>         one item (slug or path): its row, copies, lanes and specs
  options: --json (print JSON instead of markdown), --html PATH (write the HTML there)
Exit 0 when it rendered (whatever the states), 1 on a usage, config or unknown-item error.
"""
import html
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import item_state as st  # noqa: E402

SHORT = {'intake': 'intake', 'diagnose': 'diag', 'investigate': 'invest', 'decide': 'decide', 'review': 'review',
         'spec': 'spec', 'approve': 'approve', 'execute': 'execute', 'finalize': 'final', 'deploy': 'deploy',
         'verify-deployed': 'verify', 'report': 'report'}
CURRENT = {'waiting-on-human': '▶ you', 'active': '▶ run', 'blocked': '✗ blocked', 'error': '! error'}
GLYPH = {None: '', 'pass': '✓', 'waived': '~', 'pending': '·', 'dropped': '-', 'unknown': '?'}
LEGEND = ('Legend: ✓ passed, ~ waived, ▶ you = waiting on you, ▶ run = ready to run, ✗ blocked, ! error, '
          '· pending, - dropped, ? unknown (error)')
# CSS classes come only from these fixed names, never from repo text.
STATE_CLASS = {s: s for s in ('waiting-on-human', 'active', 'blocked', 'error', 'dropped', 'done')}
CELL_CLASS = {k: k for k in ('pass', 'waived', 'pending', 'dropped', 'unknown', 'current')}
SPEC_CLASS = {s: s for s in ('draft', 'approved', 'committed', 'done', 'blocked', 'skipped', 'deferred')}


# ----------------------------------------------------------------------------- model
def cells(row):
    """{phase: kind} for every library phase. kind: None (not in the flow), pass, waived, pending,
    dropped, unknown, or current (the row's current phase; its look follows the row's state)."""
    flow = st.FLOWS.get(row.get('type') or '') or []
    waived = row.get('waived') or {}
    state, phase = row.get('state'), row.get('phase')
    out = {p: None for p in st.ORDER}
    for i, p in enumerate(flow):
        if p in waived:
            out[p] = 'waived'
        elif state == 'done':
            out[p] = 'pass'
        elif state == 'dropped':
            out[p] = 'dropped'
        elif phase in flow:
            j = flow.index(phase)
            out[p] = 'pass' if i < j else 'current' if i == j else 'pending'
        else:
            out[p] = 'unknown'
    if phase in flow and phase not in waived:
        out[phase] = 'current'
    return out


def why(row):
    if row.get('state') == 'error':
        return '; '.join(row.get('errors') or []) or row.get('why') or ''
    return row.get('why') or ''


def live_worktree(row):
    """The row's worktree when a real worktree holds its branch (a temporary scan worktree is gone by now)."""
    w = row.get('worktree')
    return w if w and os.path.isdir(w) else None


def model(cur, rows):
    items = []
    for r in rows:
        items.append(dict(item=r.get('item'), title=r.get('title') or r.get('item'), type=r.get('type'),
                          branch=r.get('branch'), current=r.get('current'), worktree=live_worktree(r),
                          phase=r.get('phase'), state=r.get('state'), why=why(r), waived=r.get('waived') or {},
                          cells=cells(r), copies=r.get('copies') or [], specs=r.get('specs') or {},
                          lanes=r.get('lanes') or {}))
    return dict(branch=cur, items=items)


# ----------------------------------------------------------------------------- markdown
def md(v):
    return str(v if v is not None else '').replace('\\', '\\\\').replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')


def cell_text(it, p):
    k = it['cells'][p]
    return CURRENT.get(it['state'], '▶') if k == 'current' else GLYPH[k]


def used_phases(items):
    used = {p for it in items for p, k in it['cells'].items() if k is not None}
    return [p for p in st.ORDER if p in used]


def table(items):
    phases = used_phases(items)
    head = ['Item', 'Branch', *[SHORT[p] for p in phases], 'State', 'What to do']
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)]
    for it in items:
        branch = md(it['branch']) + ('' if it['current'] else ' (other branch)')
        lines.append('| ' + ' | '.join([md(it['item']), branch, *[cell_text(it, p) for p in phases],
                                        md(it['state']), md(it['why'])]) + ' |')
    return lines


def waiver_notes(items):
    return [f'- {md(it["item"])} {md(p)}: {md(r)}' for it in items for p, r in it['waived'].items()]


def render_md(m, path, one=None):
    items = m['items']
    if one:
        it = items[0]
        out = [f'## Status: {md(it["item"])} ({md(it["title"])})', '', *table(items), '', LEGEND]
        others = [c for c in it['copies'] if c.get('branch') != it['branch']]
        if others:
            out += ['', 'Other copies: ' + ', '.join(f'{md(c["branch"])} ({md(c.get("phase"))}, {md(c.get("state"))})' for c in others)]
        if it['worktree'] and not it['current']:
            out += [f'Worktree: {md(it["worktree"])}']
        out += ['', *lane_table(it)]
    else:
        out = [f'## Status ({len(items)} items, on {md(m["branch"])})', '', *table(items), '', LEGEND]
    notes = waiver_notes(items)
    if notes:
        out += ['', 'Waived:', *notes]
    out += ['', f'HTML: {path}']
    return '\n'.join(out)


def lane_rows(it):
    """[(lane, worker, deps, spec id, spec)] in lane order, then specs in no lane table row."""
    lanes, specs, rows, seen = it['lanes'], it['specs'], [], set()
    for name in sorted(lanes):
        ln = lanes[name] or {}
        for sid in ln.get('specs') or []:
            seen.add(sid)
            rows.append((name, ln.get('worker'), ', '.join(ln.get('deps') or []) or '—', sid, specs.get(sid) or {}))
    for sid in sorted(set(specs) - seen):
        rows.append((specs[sid].get('lane') or '?', '', '', sid, specs[sid]))
    return rows


def spec_note(s):
    """The Note column: why a spec is blocked or deferred, else its converge result."""
    if s.get('status') == 'blocked':
        return s.get('blocked_reason')
    if s.get('status') == 'deferred':
        return 'deferred: ' + (s.get('deferred_reason') or 'no reason')
    return s.get('converge') or ''


def lane_table(it):
    rows = lane_rows(it)
    if not rows:
        return ['No specs yet.']
    out = ['| Lane | Worker | Depends on | Spec | Title | Status | Note |', '|---|---|---|---|---|---|---|']
    for lane, worker, deps, sid, s in rows:
        note = spec_note(s)
        out.append('| ' + ' | '.join(md(x) for x in (lane, worker, deps, sid, s.get('title'), s.get('status'), note)) + ' |')
    return out


# ----------------------------------------------------------------------------- html
def e(v):
    return html.escape(str(v if v is not None else ''), quote=True)


CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mute:#6e6e73;--line:#d2d2d7;--you:#fff4d6;--youfg:#7a4b00;--pass:#e3f4e6;--passfg:#1e6b2e;
--block:#fde2e1;--blockfg:#9b1c13;--run:#e4edff;--runfg:#1b4fb3;--off:#f5f5f7}
@media (prefers-color-scheme:dark){:root{--bg:#1c1c1e;--fg:#f2f2f7;--mute:#98989d;--line:#3a3a3c;--you:#4a3a10;--youfg:#ffd479;
--pass:#183a22;--passfg:#7ee29a;--block:#4a1c1a;--blockfg:#ff9a92;--run:#1b2c4d;--runfg:#9cc2ff;--off:#2c2c2e}}
body{background:var(--bg);color:var(--fg);font:14px/1.45 -apple-system,system-ui,sans-serif;margin:24px}
h1{font-size:20px;margin:0 0 4px}h2{font-size:16px;margin:24px 0 8px}p.sub{color:var(--mute);margin:0 0 16px}
.wrap{overflow-x:auto}table{border-collapse:collapse;min-width:100%}th,td{border:1px solid var(--line);padding:4px 8px;text-align:left;vertical-align:top}
th{font-weight:600;font-size:12px;color:var(--mute)}td.c{text-align:center;white-space:nowrap}
td.off{background:var(--off)}td.pass{background:var(--pass);color:var(--passfg)}td.waived{color:var(--mute)}
td.current.waiting-on-human,tr.waiting-on-human td.state{background:var(--you);color:var(--youfg);font-weight:600}
td.current.active{background:var(--run);color:var(--runfg);font-weight:600}
td.current.blocked,td.current.error,tr.blocked td.state,tr.error td.state{background:var(--block);color:var(--blockfg);font-weight:600}
tr.waiting-on-human td.item{font-weight:600}td.dropped,tr.dropped td{color:var(--mute)}
.spec.draft{color:var(--mute)}.spec.approved,.spec.committed{background:var(--run);color:var(--runfg)}
.spec.done{background:var(--pass);color:var(--passfg)}.spec.blocked,.spec.skipped{background:var(--block);color:var(--blockfg)}
.spec.deferred{color:var(--mute);font-style:italic}
small{color:var(--mute)}.prov{opacity:.7;font-style:italic}ul{padding-left:20px}
"""


def html_cell(it, p):
    k = it['cells'][p]
    if k is None:
        return '<td class="c off"></td>'
    if k == 'waived':
        reason = it['waived'].get(p, '')
        return f'<td class="c waived" title="{e(reason)}"><s>waived</s></td>'
    if k == 'current':
        return f'<td class="c current {STATE_CLASS.get(it["state"], "")}">{e(CURRENT.get(it["state"], "▶"))}</td>'
    return f'<td class="c {CELL_CLASS[k]}">{e(GLYPH[k])}</td>'


def provisional(it):
    """One dim label for a type flows.json marks provisional (ADR-0001, ADR-0007)."""
    t = st.TYPES.get(it.get('type') or '') or {}
    return ' <small class="prov">provisional</small>' if t.get('provisional') else ''


def render_html(m, one=None):
    items = m['items']
    head = ''.join(f'<th>{e(p)}</th>' for p in st.ORDER)
    rows = []
    for it in items:
        branch = e(it['branch']) + ('' if it['current'] else ' <small>(other branch)</small>')
        rows.append(f'<tr class="{STATE_CLASS.get(it["state"], "")}"><td class="item">{e(it["item"])}<br><small>{e(it["title"])}</small></td>'
                    f'<td>{branch}<br><small>{e(it["type"])}</small>{provisional(it)}</td>'
                    + ''.join(html_cell(it, p) for p in st.ORDER)
                    + f'<td class="state">{e(it["state"])}</td><td>{e(it["why"])}</td></tr>')
    title = f'speclane status: {one}' if one else 'speclane status'
    body = [f'<h1>{e(title)}</h1>', f'<p class="sub">On branch {e(m["branch"])}. {len(items)} item(s). {e(LEGEND)}</p>',
            '<div class="wrap"><table><thead><tr><th>Item</th><th>Branch</th>' + head + '<th>State</th><th>What to do</th></tr></thead>',
            '<tbody>' + ''.join(rows) + '</tbody></table></div>']
    notes = [f'<li>{e(it["item"])} {e(p)}: {e(r)}</li>' for it in items for p, r in it['waived'].items()]
    if notes:
        body.append('<h2>Waived</h2><ul>' + ''.join(notes) + '</ul>')
    if one:
        it = items[0]
        lr = lane_rows(it)
        body.append('<h2>Lanes and specs</h2>')
        if lr:
            trs = []
            for lane, worker, deps, sid, s in lr:
                note = spec_note(s)
                cls = SPEC_CLASS.get(s.get('status'), '')
                trs.append(f'<tr><td>{e(lane)}</td><td>{e(worker)}</td><td>{e(deps)}</td><td>{e(sid)}</td><td>{e(s.get("title"))}</td>'
                           f'<td class="spec {cls}">{e(s.get("status"))}</td><td>{e(note)}</td></tr>')
            body.append('<div class="wrap"><table><thead><tr><th>Lane</th><th>Worker</th><th>Depends on</th><th>Spec</th><th>Title</th>'
                        '<th>Status</th><th>Note</th></tr></thead><tbody>' + ''.join(trs) + '</tbody></table></div>')
        else:
            body.append('<p>No specs yet.</p>')
    return ('<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{e(title)}</title><style>{CSS}</style></head><body>' + '\n'.join(body) + '</body></html>\n')


def write_html(path, text):
    """Write via a temp file in the same folder and rename it into place, so an existing file or
    symlink at `path` is replaced, never written through."""
    d = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=d, prefix='.speclane-status-', suffix='.html')
    try:
        with os.fdopen(fd, 'w') as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


# ----------------------------------------------------------------------------- CLI
def main(argv):
    as_json, path, one, rest = False, None, None, list(argv)
    while rest:
        a = rest.pop(0)
        if a == '--json':
            as_json = True
        elif a == '--html' and rest:
            path = rest.pop(0)
        elif a in ('-h', '--help') or a.startswith('-') or one:
            print(__doc__.strip(), file=sys.stderr)
            return 1
        else:
            one = os.path.basename(os.path.normpath(a))
            if one in ('', '.', '..', os.sep):
                print(__doc__.strip(), file=sys.stderr)
                return 1
    path = path or os.path.join(tempfile.gettempdir(), 'speclane-status.html')
    try:
        root = st.repo_root()
        st.load_config(root)
        cur, copies = st.scan(root, only=one)
        rows = st.pick(cur, copies)
        if one:
            rows = [r for r in rows if r.get('item') == one]
            if not rows:
                raise st.Error(f'no item {one!r} on any local branch')
        m = model(cur, rows)
        write_html(path, render_html(m, one))
        if as_json:
            print(json.dumps(dict(m, html=path), indent=1))
        else:
            print(render_md(m, path, one))
        return 0
    except (st.Error, OSError) as ex:
        print(json.dumps(dict(errors=[str(ex)]), indent=1))
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
