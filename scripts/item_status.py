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
  python3 -I scripts/item_status.py <item> --pipeline-header
                                                   one line (at most 80 characters) with the item's pipeline, for
                                                   the top of an execute run in /workflows; an empty line when the
                                                   timeline can't be worked out. Writes no HTML.
  options: --json (print JSON instead of markdown), --html PATH (write the HTML there)
One item also gets a timeline (item_state.timeline(), read from the winning copy's branch): a "### Timeline"
block in the markdown and a pipeline strip in the HTML. Its lanes table gets a Progress column (committed, in
progress, left) from `Spec:` trailer commits on that branch and its speclane/<item>/* lane branches, and a run
line while execute's run marker ${TMPDIR}/speclane-run/<item>.json exists (read only; it never affects state).
Exit 0 when it rendered (whatever the states), 1 on a usage, config or unknown-item error.
"""
import html
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import item_state as st  # noqa: E402

SHORT = {'intake': 'intake', 'diagnose': 'diag', 'investigate': 'invest', 'decide': 'decide', 'review': 'review',
         'spec': 'spec', 'approve': 'approve', 'execute': 'execute', 'finalize': 'final', 'deploy': 'deploy',
         'verify-deployed': 'verify', 'report': 'report', 'plan': 'plan'}
CURRENT = {'waiting-on-human': '▶ you', 'active': '▶ run', 'blocked': '✗ blocked', 'error': '! error'}
GLYPH = {None: '', 'pass': '✓', 'waived': '~', 'pending': '·', 'dropped': '-', 'unknown': '?'}
LEGEND = ('Legend: ✓ passed, ~ waived, ▶ you = waiting on you, ▶ run = ready to run, ✗ blocked, ! error, '
          '· pending, - dropped, ? unknown (error), ≈ estimate or unknown')
# Timeline glyphs and classes, by the phase states item_state.timeline() returns (fixed names only).
TL_GLYPH = {'done': '✓', 'current': '▶', 'pending': '·', 'waived': '~', 'dropped': '-'}
TIMELINE_CLASS = {s: 'tl-' + s for s in ('done', 'current', 'pending', 'waived', 'dropped', 'unavailable')}
HEADER_MAX = 80
MARKER_STALE = 6 * 3600     # past this age a run marker only says a run may still be active
NO_PROGRESS = ('done', 'deferred', 'skipped', 'blocked')   # the Status column already says it
STRIP_MIN = 6           # the smallest strip cell, in percent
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
        for k in ('timeline', 'progress', 'run_line'):
            if k in r:
                items[-1][k] = r[k]
    return dict(branch=cur, items=items)


# ----------------------------------------------------------------------------- live lane progress (SPEC-004)
def run_marker(item):
    """Execute's run marker for the item, {"started": int, "lanes": [str]}, or None (missing or not valid)."""
    try:
        with open(os.path.join(tempfile.gettempdir(), 'speclane-run', f'{item}.json')) as f:
            m = json.load(f)
        if (not isinstance(m, dict) or not isinstance(m.get('started'), int) or isinstance(m.get('started'), bool)
                or not isinstance(m.get('lanes'), list) or not all(isinstance(x, str) for x in m['lanes'])):
            return None
        return m
    except (OSError, ValueError):
        return None


def trailer_times(root, row):
    """{spec id: author time of its newest `Spec: <item>/<id>` commit} on the row's branch and the item's lane branches."""
    item, b = row.get('item'), row.get('branch')
    ref = f'refs/heads/{b}' if b and b != '(detached)' else 'HEAD'
    code, out = st.git(root, 'log', ref, f'--glob=refs/heads/speclane/{item}/*', '-F', f'--grep=Spec: {item}/',
                       '--format=%at%x09%(trailers:key=Spec,valueonly,separator=%x2C)')
    res = {}
    for line in out.splitlines() if code == 0 else []:
        t, _, vals = line.partition('\t')
        for v in vals.split(','):
            v = v.strip()
            if v.startswith(f'{item}/') and t.isdigit():
                sid = v[len(item) + 1:]
                res[sid] = max(res.get(sid, 0), int(t))
    return res


def lane_progress(root, row, now):
    """({spec id: progress text}, run line or None). Read-only: git log and the marker file, nothing else."""
    specs, lanes = row.get('specs') or {}, row.get('lanes') or {}
    times = trailer_times(root, row)
    marker = run_marker(row.get("item"))
    prog = {}
    for sid, s in specs.items():
        if s.get('status') in NO_PROGRESS:
            prog[sid] = ''
        elif sid in times:
            prog[sid] = f'committed {time.strftime("%H:%M", time.localtime(times[sid]))} ({dur(now - times[sid])} ago)'
        else:
            prog[sid] = 'left'
    if not marker:
        return prog, None
    parts = []
    for name in marker['lanes']:
        ids = (lanes.get(name) or {}).get('specs') or []
        if not ids:
            continue
        has = [k for k in ids if k in times or (specs.get(k) or {}).get('status') in ('done', 'deferred')]
        nxt = next((k for k in ids if k not in times and (specs.get(k) or {}).get('status') not in NO_PROGRESS), None)
        if nxt:
            prog[nxt] = 'in progress'
        parts.append(f'lane {name} {len(has)}/{len(ids)}' + (f' · next {nxt}' if nxt else ''))
    age = now - marker['started']
    if age > MARKER_STALE:
        return prog, f'a run may still be active (marker {age // 3600}h old)'
    return prog, ' · '.join([f'execute running {dur(age)}'] + parts)


# ----------------------------------------------------------------------------- timeline (data from item_state.timeline)
def item_timeline(root, row, now):
    """item_state.timeline() for the winning copy, read from its branch (never through a temporary worktree)."""
    try:
        b = row.get('branch')
        ref = f'refs/heads/{b}' if b and b != '(detached)' else 'HEAD'
        item_rel = row.get('path') or os.path.join(st.load_config(root)['workDir'], 'items', row['item'])
        return st.timeline(root, ref, item_rel, row, now)
    except Exception as ex:                     # the view never fails on its timeline
        return {'error': str(ex).splitlines()[0] if str(ex) else type(ex).__name__}


def dur(s):
    """Seconds -> "25m" (< 1 h), "1h15m" (< 24 h), else "2d3h"."""
    s = max(0, int(s))
    if s < 3600:
        return f'{s // 60}m'
    if s < 86400:
        return f'{s // 3600}h{s % 3600 // 60:02d}m'
    return f'{s // 86400}d{s % 86400 // 3600}h'


def dur_or_est(v, estimate=False):
    return '≈' if v is None else ('≈' if estimate else '') + dur(v)


def clock(t, ref=None):
    """Local time: "12-09 14:05", or just "14:05" on the same day as `ref`."""
    lt = time.localtime(t)
    if ref is not None and time.localtime(ref)[:3] == lt[:3]:
        return time.strftime('%H:%M', lt)
    return time.strftime('%m-%d %H:%M', lt)


def timeline_lines(tl):
    """The markdown "### Timeline" block."""
    out = ['### Timeline', '']
    if not isinstance(tl, dict) or 'error' in tl or not isinstance(tl.get('phases'), list):
        reason = tl.get('error') if isinstance(tl, dict) else None
        return out + [f'timeline unavailable: {md(reason or "no data")}']
    for p in tl['phases']:
        line = f'- {TL_GLYPH.get(p.get("state"), "?")} {md(p.get("phase"))}'
        if p.get('state') in ('done', 'current'):
            if p.get('start') is not None:
                end = clock(p['end'], p['start']) if p.get('end') is not None else '…'
                line += f' · {clock(p["start"])} → {end}'
            line += f' · {dur_or_est(p.get("duration"), p.get("estimate"))}'
            line += f' · you: {dur_or_est(p.get("wait"), p.get("estimate"))}'
            if p.get('actor') in ('agent', 'lead') and p.get('agent') is not None:
                line += f' · agent: {dur(p["agent"])}' + (f' ({p["runs"]} run{"s" if p["runs"] != 1 else ""})' if p.get('runs') else '')
        elif p.get('state') == 'waived':
            line += ' · waived'
        out.append(line)
    tot = tl.get('total')
    if tot:
        out += ['', f'Total: {dur_or_est(tot.get("duration"))} · you: {dur_or_est(tot.get("wait"))} · agent: {dur_or_est(tot.get("agent"))}']
    return out


def strip_widths(phases):
    """Integer percentages, one per phase: STRIP_MIN for a zero or null duration, the rest by duration. Sum <= 100."""
    n = len(phases)
    if not n:
        return []
    lo = min(STRIP_MIN, 100 // n)
    durs = [p.get('duration') or 0 for p in phases]
    total, spare = sum(durs), 100 - lo * n
    return [lo + (spare * d // total if total else 0) for d in durs]


def strip_html(tl):
    """The pipeline strip: one cell per phase, classes only from TIMELINE_CLASS, every text escaped."""
    if not isinstance(tl, dict) or 'error' in tl or not isinstance(tl.get('phases'), list):
        reason = tl.get('error') if isinstance(tl, dict) else None
        return (f'<div class="strip"><div class="tl {TIMELINE_CLASS["unavailable"]}" style="width:100%">'
                f'timeline unavailable: {e(reason or "no data")}</div></div>')
    cells = []
    for p, w in zip(tl['phases'], strip_widths(tl['phases'])):
        cls = TIMELINE_CLASS.get(p.get('state'), TIMELINE_CLASS['pending'])
        text = f'{TL_GLYPH.get(p.get("state"), "?")} {p.get("phase")}'
        if p.get('state') in ('done', 'current'):
            text += f' {dur_or_est(p.get("duration"), p.get("estimate"))}'
        tip = ''
        if p.get('start') is not None:
            tip = f'{clock(p["start"])} → {clock(p["end"], p["start"]) if p.get("end") is not None else "…"}; '
        if p.get('state') in ('done', 'current'):
            tip += f'you: {dur_or_est(p.get("wait"), p.get("estimate"))}'
        cells.append(f'<div class="tl {cls}" style="width:{int(w)}%" title="{e(tip)}">{e(text)}</div>')
    return '<div class="strip">' + ''.join(cells) + '</div>'


def header_line(tl):
    """One line, at most HEADER_MAX characters, fixed glyphs and phase short names only (no repo text).
    Durations go first when it is too long, then the line is cut to HEADER_MAX - 1 characters plus "…"."""
    if not isinstance(tl, dict) or 'error' in tl or not isinstance(tl.get('phases'), list):
        return ''

    def part(p, with_dur):
        s = f'{TL_GLYPH.get(p.get("state"), "?")} {SHORT.get(p.get("phase"), "?")}'
        if with_dur and p.get('state') == 'done' and p.get('duration') is not None:
            s += ' ' + dur_or_est(p['duration'], p.get('estimate'))
            if p.get('actor') == 'human':
                s += ' (you)'
        return s

    for with_dur in (True, False):
        line = ' · '.join(part(p, with_dur) for p in tl['phases'])
        if len(line) <= HEADER_MAX:
            return line
    return line[:HEADER_MAX - 1] + '…'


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
        if it.get('run_line'):
            out += ['', md(it['run_line'])]
        out += ['', *lane_table(it)]
        if 'timeline' in it:
            out += ['', *timeline_lines(it['timeline'])]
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
    if 'progress' in it:
        out = ['| Lane | Worker | Depends on | Spec | Title | Status | Note | Progress |', '|---|---|---|---|---|---|---|---|']
    else:
        out = ['| Lane | Worker | Depends on | Spec | Title | Status | Note |', '|---|---|---|---|---|---|---|']
    for lane, worker, deps, sid, s in rows:
        note = spec_note(s)
        prog = (it['progress'].get(sid, ''),) if 'progress' in it else ()
        out.append('| ' + ' | '.join(md(x) for x in (lane, worker, deps, sid, s.get('title'), s.get('status'), note, *prog)) + ' |')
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
.strip{display:flex;gap:2px;margin:8px 0}.tl{box-sizing:border-box;padding:4px 6px;font-size:12px;white-space:nowrap;overflow:hidden;
text-overflow:ellipsis;border:1px solid var(--line)}.tl-done{background:var(--pass);color:var(--passfg)}
.tl-current{background:var(--run);color:var(--runfg);font-weight:600}.tl-pending,.tl-dropped{color:var(--mute)}
.tl-waived{color:var(--mute);text-decoration:line-through}.tl-unavailable{color:var(--mute);font-style:italic}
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
        if it.get('run_line'):
            body.append(f'<p class="run">{e(it["run_line"])}</p>')
        if lr:
            trs, has_prog = [], 'progress' in it
            for lane, worker, deps, sid, s in lr:
                note = spec_note(s)
                cls = SPEC_CLASS.get(s.get('status'), '')
                prog = f'<td>{e(it["progress"].get(sid, ""))}</td>' if has_prog else ''
                trs.append(f'<tr><td>{e(lane)}</td><td>{e(worker)}</td><td>{e(deps)}</td><td>{e(sid)}</td><td>{e(s.get("title"))}</td>'
                           f'<td class="spec {cls}">{e(s.get("status"))}</td><td>{e(note)}</td>{prog}</tr>')
            body.append('<div class="wrap"><table><thead><tr><th>Lane</th><th>Worker</th><th>Depends on</th><th>Spec</th><th>Title</th>'
                        '<th>Status</th><th>Note</th>' + ('<th>Progress</th>' if has_prog else '') + '</tr></thead><tbody>'
                        + ''.join(trs) + '</tbody></table></div>')
        else:
            body.append('<p>No specs yet.</p>')
        if 'timeline' in it:
            body.append('<h2>Timeline</h2>' + strip_html(it['timeline']))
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
    as_json, path, one, header, rest = False, None, None, False, list(argv)
    while rest:
        a = rest.pop(0)
        if a == '--json':
            as_json = True
        elif a == '--pipeline-header':
            header = True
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
    if header and not one:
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
            now = int(time.time())
            rows = [dict(rows[0], timeline=item_timeline(root, rows[0], now))]
            if header:
                print(header_line(rows[0]['timeline']))
                return 0
            prog, run_line = lane_progress(root, rows[0], now)
            rows[0].update(progress=prog)
            if run_line:
                rows[0]['run_line'] = run_line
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
