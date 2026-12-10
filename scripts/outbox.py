#!/usr/bin/env python3
"""speclane board outbox (ADR-0005): the only reader and writer of the outbox files.

With `board` set in .claude/speclane.json, speclane appends v1 events to
`<git common dir>/speclane/outbox.jsonl`; scripts/board_ship.py sends them. This module owns that file,
`outbox.rejected.jsonl`, `outbox.state` and the lock `outbox.lock`; no other script opens them.

- Every read or write holds fcntl.flock(LOCK_EX) on `outbox.lock` (a sibling file, because compaction
  replaces outbox.jsonl by rename), polled for at most 5 s.
- Writing is best effort: an append that fails prints one line, `speclane: board outbox: <why>`, on
  stderr per process and never changes the caller's exit status.
- Events are checked against the board's own rules before they are queued, so nothing is written that
  the board would reject for good.
- Without `board`, nothing is written and no directory is created.

Usage (from the repo root, or any directory inside it). Always exits 0; prints JSON:
  python3 -I scripts/outbox.py snapshot [<item>]
      one item.state per copy of each item (or one item) on every local branch, from the inbox scan.
      Changes nothing in the repo or git state. -> {"appended": N, "unchanged": M} or {"appended": 0, "skipped": "<why>"}
  python3 -I scripts/outbox.py lane started|merged|conflict --item I --lane L --lane-branch B --sha S [--result ff|merge]
      one lane event for the current branch (parallel-lanes SPEC-009 calls it).
      -> {"appended": N} or {"appended": 0, "skipped": "<why>"}
"""
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import item_state as st  # noqa: E402

LOCK_WAIT = 5.0                      # seconds (plan Decision 3)
MAX_BODY = 10_000                    # agent-board src/events.ts MAX_BODY (code points)
MAX_TIP_SKEW = datetime.timedelta(hours=24)   # agent-board snapshots.ts MAX_TIP_SKEW_MS
MAX_BRANCH_BYTES = 255               # agent-board event-v1.ts
MAX_CHANNEL = 256                    # agent-board events.ts MAX_CHANNEL

ID_RE = re.compile(r'^[0-9a-f]{64}$')                   # stricter than the board's [A-Za-z0-9._:-]{1,128}
AT_RE = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,9})?)?(Z|[+-]\d{2}:\d{2})$')
ITEM_RE = re.compile(r'^[a-z0-9][a-z0-9-]*$')
TYPE_RE = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
REPO_SEGMENT_RE = re.compile(r'^[a-z0-9._-]+$')
LOCAL_REPO_RE = re.compile(r'^local:[0-9a-f]{16}$')
QUESTION_ID_RE = re.compile(r'^[A-Za-z0-9._:-]{1,128}$')   # plan Decision 9 (ADR-0005 amendment)
CHANNEL_SEGMENT_RE = re.compile(r'^[a-z0-9._:-]+$')
CONTROL_RE = re.compile(r'[\x00-\x1f\x7f]')
LOCAL_HOSTS = ('localhost', '127.0.0.1')

OUTBOX, REJECTED, STATE, LOCK = 'outbox.jsonl', 'outbox.rejected.jsonl', 'outbox.state', 'outbox.lock'


class Invalid(Exception):
    """An event the board would reject for good."""


class Busy(Exception):
    """The outbox lock stayed held for LOCK_WAIT seconds."""


_warned = False


def warn(why):
    """The one warning line per process."""
    global _warned
    if not _warned:
        _warned = True
        print(f'speclane: board outbox: {one_line(str(why))[:300]}', file=sys.stderr)


def one_line(s):
    return ' '.join(str(s).splitlines())


def git(cwd, *a):
    r = subprocess.run(['git', *a], cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout


# ----------------------------------------------------------------------------- config (plan Decision 1)
def normalise_origin(url):
    """`scheme://host[:port]` for an https URL, or http on localhost/127.0.0.1; None for anything else
    (user info, a query, a fragment, a path other than `/`, another scheme)."""
    if not isinstance(url, str) or not url or CONTROL_RE.search(url) or any(c.isspace() for c in url):
        return None
    try:
        u = urllib.parse.urlsplit(url)
        port = u.port
    except ValueError:
        return None
    if u.scheme not in ('https', 'http') or '@' in u.netloc or u.query or u.fragment or '?' in url or '#' in url:
        return None
    if u.path not in ('', '/'):
        return None
    host = (u.hostname or '').lower()
    if not host or not re.match(r'^[a-z0-9.-]+$', host):
        return None
    if u.scheme == 'http' and host not in LOCAL_HOSTS:
        return None
    return f'{u.scheme}://{host}' + (f':{port}' if port is not None else '')


def board_config(root):
    """The board config of this worktree, checked: {"url", "redactAnswers"}; None when unset or invalid
    (invalid: one warning). The only strict reader of `board`."""
    try:
        board = st.load_config(root).get('board')
    except st.Error as e:
        if str(e).startswith('board:'):
            warn(f'{e}; the board is off')
        return None
    if board is None:
        return None
    unknown = sorted(k for k in board if k not in ('url', 'redactAnswers'))
    url = normalise_origin(board.get('url'))
    redact = board.get('redactAnswers', False)
    if unknown:
        warn(f'board: unknown key {unknown[0]}; the board is off')
    elif url is None:
        warn('board.url: must be https://host[:port] (or http://localhost or 127.0.0.1) with no user info, '
             'path, query or fragment; the board is off')
    elif not isinstance(redact, bool):
        warn('board.redactAnswers: must be true or false; the board is off')
    else:
        return dict(url=url, redactAnswers=redact)
    return None


# ----------------------------------------------------------------------------- repo, ids, envelope (plan Decision 4)
def outbox_dir(root):
    code, out = git(root, 'rev-parse', '--git-common-dir')
    if code or not out.strip():
        raise st.Error('not inside a git repository')
    return os.path.join(os.path.abspath(os.path.join(root, out.strip())), 'speclane')


def normalise_remote(url):
    """ADR-0005 decision 3: no scheme, no user info, no port, no trailing `/` or `.git`, lowercased;
    the scp form `user@host:path` becomes `host/path`."""
    u = url.strip()
    if '://' in u:
        rest = u.split('://', 1)[1]
        hostpart, _, path = rest.partition('/')
        host = hostpart.rsplit('@', 1)[-1]
        if host.startswith('['):
            host = host.split(']', 1)[0] + ']'
        else:
            host = host.split(':', 1)[0]
    else:
        head, slash, tail = u.partition('/')
        if ':' in head:                       # scp form: [user@]host:path
            hostpart, _, first = head.rpartition(':')
            host = hostpart.rsplit('@', 1)[-1]
            path = first + slash + tail
        else:                                 # a local path: nothing to strip but the user info
            host, path = '', u
    path = path.strip('/')
    if path.endswith('.git'):
        path = path[:-4]
    path = path.strip('/')
    return '/'.join(p for p in (host, path) if p).lower()


_repo_ids = {}


def is_local_remote(url):
    """A path or file:// origin names no shared repo (and may hold a local user name): use the local: id."""
    u = url.strip()
    if '://' in u:
        return u.lower().startswith('file://')
    return ':' not in u.partition('/')[0]


def repo_id(root):
    key = os.path.realpath(root)
    if key not in _repo_ids:
        code, url = git(root, 'config', '--get', 'remote.origin.url')
        if code == 0 and url.strip() and not is_local_remote(url):
            _repo_ids[key] = normalise_remote(url)
        else:
            _, wl = git(root, 'worktree', 'list', '--porcelain')
            main = next((l[len('worktree '):] for l in wl.splitlines() if l.startswith('worktree ')), None)
            main = main or os.path.abspath(root)
            _repo_ids[key] = 'local:' + hashlib.sha256(main.encode()).hexdigest()[:16]
    return _repo_ids[key]


def now():
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime('%Y-%m-%dT%H:%M:%S.') + f'{t.microsecond // 1000:03d}Z'


def parse_time(s):
    """An RFC 3339 time with Z or an offset -> aware datetime, or None (Python 3.9 has no Z in fromisoformat)."""
    if not isinstance(s, str):
        return None
    m = AT_RE.match(s)
    if not m:
        return None
    base = s[:16] + (s[16:19] if m.group(1) else ':00')
    frac = (m.group(2) or '.0')[1:][:6].ljust(6, '0')
    off = m.group(3)
    off = '+00:00' if off == 'Z' else off
    try:
        return datetime.datetime.fromisoformat(f'{base}.{frac}{off}')
    except ValueError:
        return None


def event_id(repo, branch, item, type, content):
    raw = json.dumps([repo, branch, item, type, content], sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def feed_body(type, at, id, data):
    """The board's feed reply body (agent-board ingest.ts renderFeedBody)."""
    return f'`{type}` at {at} ({id})\n\n```json\n{json.dumps(data, indent=2, ensure_ascii=False)}\n```'


def valid_repo(repo):
    if LOCAL_REPO_RE.match(repo or ''):
        return True
    segs = (repo or '').split('/')
    return len(segs) == 3 and all(REPO_SEGMENT_RE.match(s) and s not in ('.', '..') for s in segs)


def validate(e):
    """Raise Invalid unless the board would accept the envelope (agent-board 5e5aae2 event-v1.ts, ingest.ts)."""
    if not ID_RE.match(e['id']):
        raise Invalid('id: not 64 hex')
    if parse_time(e['at']) is None:
        raise Invalid(f'at: not an RFC 3339 time with an offset: {e["at"]!r}')
    b = e['branch']
    if not isinstance(b, str) or not b or CONTROL_RE.search(b) or len(b.encode('utf-8')) > MAX_BRANCH_BYTES:
        raise Invalid('branch: empty, a control character, or over 255 bytes')
    if not isinstance(e['item'], str) or not ITEM_RE.match(e['item']):
        raise Invalid(f'item: {e["item"]!r} is not an item name')
    if not isinstance(e['type'], str) or not TYPE_RE.match(e['type']):
        raise Invalid(f'type: {e["type"]!r}')
    if not valid_repo(e['repo']):
        raise Invalid(f'repo: {e["repo"]!r} is not host/owner/name or local:<16 hex>')
    channel = f'{e["repo"]}/items/{e["item"]}'
    if len(channel) > MAX_CHANNEL or not all(CHANNEL_SEGMENT_RE.match(s) and s not in ('.', '..') for s in channel.split('/')):
        raise Invalid('channel: too long or not a valid path')
    data = e['data']
    if not isinstance(data, dict):
        raise Invalid('data: not an object')
    qs = data.get('open_questions') or []
    for q in qs if isinstance(qs, list) else []:
        qid = q.get('id') if isinstance(q, dict) else q
        if not isinstance(qid, str) or not QUESTION_ID_RE.match(qid):
            raise Invalid(f'open_questions: id {qid!r} is not allowed')
    if 'question' in data and not (isinstance(data['question'], str) and QUESTION_ID_RE.match(data['question'])):
        raise Invalid(f'question: id {data["question"]!r} is not allowed')
    if e['type'] == 'item.state':
        t = parse_time(data.get('tip_time'))
        if t is None:
            raise Invalid('tip_time: missing or not an RFC 3339 time')
        if t > datetime.datetime.now(datetime.timezone.utc) + MAX_TIP_SKEW:
            raise Invalid('tip_time: more than 24 h ahead')
    if len(feed_body(e['type'], e['at'], e['id'], data)) > MAX_BODY:
        raise Invalid('the rendered event is over 10,000 characters')


def event(root, branch, item, type, data, content, at=None):
    """A v1 envelope, validated (raises Invalid)."""
    repo = repo_id(root)
    e = dict(v=1, id=event_id(repo, branch, item, type, content), at=at or now(), repo=repo, branch=branch,
             item=item, type=type, data=data)
    validate(e)
    return e


# ----------------------------------------------------------------------------- files and lock (plan Decisions 2, 3)
class _Lock:
    def __init__(self, d):
        self.d = d

    def __enter__(self):
        import fcntl                                  # missing on Windows: caught at the boundary
        os.makedirs(self.d, exist_ok=True)
        self.fd = os.open(os.path.join(self.d, LOCK), os.O_RDWR | os.O_CREAT, 0o600)
        deadline = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return self.d
            except (BlockingIOError, PermissionError):
                if time.monotonic() >= deadline:
                    os.close(self.fd)
                    raise Busy(f'the outbox lock was busy for {LOCK_WAIT:g} s; events dropped')
                time.sleep(0.02)

    def __exit__(self, *exc):
        import fcntl
        try:
            fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
        return False


def locked(root):
    return _Lock(outbox_dir(root))


def line(e):
    return json.dumps(e, separators=(',', ':'), ensure_ascii=False)


def _append_lines(path, text):
    data = text.encode('utf-8')
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        written = os.write(fd, data)                  # one write of whole lines
        while written < len(data):                    # a short write on a regular file is rare; finish it
            written += os.write(fd, data[written:])
        os.fsync(fd)
    finally:
        os.close(fd)


def _replace(path, text):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def empty_state():
    return {'v': 1, 'shipped': {}, 'last_snapshot': {}, 'last_ship': {}}


def _read_state(d):
    path = os.path.join(d, STATE)
    if not os.path.exists(path):
        return empty_state()
    try:
        with open(path, encoding='utf-8') as f:
            s = json.load(f)
        if not isinstance(s, dict) or s.get('v') != 1:
            raise ValueError('unknown version')
        for k in ('shipped', 'last_snapshot', 'last_ship'):
            if not isinstance(s.get(k), dict):
                s[k] = {}
        return s
    except (OSError, ValueError) as e:
        try:
            os.replace(path, path + '.bad')
        except OSError:
            pass
        warn(f'outbox.state unreadable ({e}); moved to outbox.state.bad, starting empty')
        return empty_state()


def _write_state(d, s):
    _replace(os.path.join(d, STATE), json.dumps(s, indent=1, sort_keys=True, ensure_ascii=False) + '\n')


def _read_lines(d):
    try:
        with open(os.path.join(d, OUTBOX), encoding='utf-8', errors='replace') as f:
            return [l.rstrip('\n') for l in f if l.strip()]
    except FileNotFoundError:
        return []


def _parse(l):
    try:
        e = json.loads(l)
    except ValueError:
        return None
    return e if isinstance(e, dict) and isinstance(e.get('id'), str) else None


def _append(root, events, snapshot_keys=None):
    """append() without the safety net: raises on any failure."""
    events = list(events)
    if not events or board_config(root) is None:
        return 0
    with locked(root) as d:
        state = None
        if snapshot_keys:
            state = _read_state(d)
            last = state['last_snapshot']
            events = [e for e in events
                      if not (e['id'] in snapshot_keys
                              and (last.get(snapshot_keys[e['id']][0]) or {}).get('digest') == snapshot_keys[e['id']][1])]
        if not events:
            return 0
        _append_lines(os.path.join(d, OUTBOX), ''.join(line(e) + '\n' for e in events))
        if state is not None:
            for e in events:
                if e['id'] in snapshot_keys:
                    key, digest = snapshot_keys[e['id']]
                    state['last_snapshot'][key] = {'id': e['id'], 'digest': digest}
            _write_state(d, state)
    return len(events)


def append(root, events, snapshot_keys=None):
    """Append events; -> how many were written. Best effort: never raises.

    snapshot_keys: {event id: (key, digest)}. An event whose key's last appended digest is the same is not
    appended again; the dedupe, the append and the last_snapshot update share one locked section."""
    try:
        return _append(root, events, snapshot_keys)
    except Exception as e:                            # noqa: BLE001 - best effort (plan Decision 3)
        warn(e)
        return 0


def read_pending(root):
    """-> (events, unparseable lines), read under the lock."""
    d = outbox_dir(root)
    if not os.path.isdir(d):
        return [], []
    events, bad = [], []
    with locked(root):
        for l in _read_lines(d):
            e = _parse(l)
            if e is None:
                bad.append(l)
            else:
                events.append(e)
    return events, bad


def remove(root, ids, rejected=()):
    """Drop events by id, and move `rejected` [(event or raw line, reason)] to outbox.rejected.jsonl.
    Compacts under the lock and re-reads first, so lines appended since read_pending are kept. Best effort."""
    try:
        d = outbox_dir(root)
        if not os.path.isdir(d):
            return None
        drop_ids, drop_lines, rej = set(ids or ()), set(), []
        at = now()
        for thing, reason in rejected or ():
            if isinstance(thing, dict):
                drop_ids.add(thing.get('id'))
                rej.append({'reason': reason, 'event': thing, 'at': at})
            else:
                drop_lines.add(thing)
                rej.append({'reason': reason, 'line': thing, 'at': at})
        with locked(root):
            if rej:
                _append_lines(os.path.join(d, REJECTED), ''.join(line(r) + '\n' for r in rej))
            path = os.path.join(d, OUTBOX)
            if not os.path.exists(path):
                return None
            keep = []
            for l in _read_lines(d):
                e = _parse(l)
                if (e is None and l in drop_lines) or (e is not None and e['id'] in drop_ids):
                    continue
                keep.append(l)
            _replace(path, ''.join(l + '\n' for l in keep))
    except Exception as e:                            # noqa: BLE001
        warn(e)
    return None


def update_state(root, fn):
    """Read-modify-write of outbox.state under the lock. fn(state) -> state (or None: changed in place)."""
    try:
        with locked(root) as d:
            s = _read_state(d)
            s2 = fn(s)
            s = s if s2 is None else s2
            _write_state(d, s)
            return s
    except Exception as e:                            # noqa: BLE001
        warn(e)
        return empty_state()


def read_state(root):
    """outbox.state, read under the lock (empty when there is none)."""
    d = outbox_dir(root)
    if not os.path.isdir(d):
        return empty_state()
    with locked(root):
        return _read_state(d)


# ----------------------------------------------------------------------------- item.state snapshots (plan Decision 5)
WHY_MAX, QUESTION_MAX, SIZE_TARGET = 500, 300, 9_000
TIMELINE_TARGET = 8_000     # the rendered body with the timeline; over it, the snapshot ships without one (plan Decision 6)


def _cut(s, n):
    return one_line(s or '').strip()[:n]


def _data(c, tip, tip_time, dirty):
    errors = c.get('errors') or []
    why = errors[0] if c.get('state') == 'error' and errors else c.get('why')
    data = dict(title=c.get('title') or c['item'], type=c.get('type'), phase=c.get('phase'), state=c.get('state'),
                why=_cut(why, WHY_MAX))
    if c.get('actor'):
        data['actor'] = c['actor']
    counts = {}
    for sp in (c.get('specs') or {}).values():
        counts[sp.get('status')] = counts.get(sp.get('status'), 0) + 1
    data.update(waived=sorted(c.get('waived') or {}),
                open_questions=[dict(id=q['id'], text=_cut(q.get('text'), QUESTION_MAX)) for q in c.get('open_questions') or []],
                specs=dict(sorted(counts.items())), board_answers=list(c.get('board_answers') or []),
                tip=tip, tip_time=tip_time, dirty=dirty)
    return data


def _timeline(root, branch, c):
    """The compact timeline for one copy, or None (an error, or anything unexpected: the key is then left out).

    One entry per phase: phase, state and actor; done phases add start and end, and agent and wait when known;
    the current phase adds start only; execute adds lane and spec counts; estimate only when true. Nothing
    depends on the current time (now=None), so the snapshot's digest changes only when git does."""
    try:
        tl = st.timeline(root, f'refs/heads/{branch}', _item_path(c), c, None)
        if not isinstance(tl, dict) or 'error' in tl:
            return None
        out = []
        for p in tl['phases']:
            d = dict(phase=p['phase'], state=p['state'], actor=p['actor'])
            if p['state'] == 'done':
                d.update({k: p[k] for k in ('start', 'end', 'agent', 'wait') if p.get(k) is not None})
            elif p['state'] == 'current' and p.get('start') is not None:
                d['start'] = p['start']
            ex = p.get('execute')
            if ex:
                lanes = list((ex.get('lanes') or {}).values())
                d['lanes'] = dict(done=sum(1 for l in lanes if l['total'] and l['done'] == l['total']), total=len(lanes))
                d['specs'] = dict(done=ex['specs']['done'], total=ex['specs']['total'])
            if p.get('estimate') is True:
                d['estimate'] = True
            out.append(d)
        return out
    except Exception:                                 # noqa: BLE001 - the timeline is optional: never an error
        return None


def _with_timeline(data, tl):
    """data plus `timeline`, when the rendered body with it stays within TIMELINE_TARGET; else data unchanged."""
    if tl is None:
        return data
    with_tl = dict(data, timeline=tl)
    if len(feed_body('item.state', '0000-00-00T00:00:00.000Z', '0' * 64, with_tl)) > TIMELINE_TARGET:
        return data
    return with_tl


def _fit(data):
    """Keep the rendered body under SIZE_TARGET code points: drop question texts, then cut why to 200."""
    probe = lambda d: len(feed_body('item.state', '0000-00-00T00:00:00.000Z', '0' * 64, d))
    if probe(data) > SIZE_TARGET:
        data['open_questions'] = [dict(id=q['id']) for q in data['open_questions']]
    if probe(data) > SIZE_TARGET:
        data['why'] = data['why'][:200]
    return data


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')).hexdigest()


def _item_path(c):
    if c.get('path'):
        return c['path']
    try:
        return os.path.join(st.load_config(c['worktree'])['workDir'], 'items', c['item'])
    except st.Error:
        return os.path.join('.claude', 'work', 'items', c['item'])


def snapshot_events(root, item=None):
    """[(event, "<item>\t<branch>", digest)]: one item.state per copy of each item on a local branch.
    Tips are read before the scan; error rows of whole branches, detached HEADs and speclane/* branches
    are skipped silently. An event that fails validation is dropped with the one warning."""
    _, refs = git(root, 'for-each-ref', '--format=%(refname) %(objectname)', 'refs/heads')
    tips = {}
    for l in refs.splitlines():
        ref, _, sha = l.partition(' ')
        tips[ref[len('refs/heads/'):]] = sha
    _, copies = st.scan(root, only=item)
    times, out = {}, []
    for c in copies:
        b = c.get('branch')
        if not ITEM_RE.match(c.get('item') or '') or b not in tips or b.startswith('speclane/'):
            continue
        tip = tips[b]
        if tip not in times:
            times[tip] = git(root, 'log', '-1', '--format=%cI', tip)[1].strip()
        dirty = False
        if c.get('worktree'):                        # a live worktree; temporary checkouts are committed state
            dirty = bool(git(c['worktree'], 'status', '--porcelain', '--', _item_path(c))[1].strip())
        data = _fit(_with_timeline(_data(c, tip, times[tip], dirty), _timeline(root, b, c)))
        at = now()
        content = dict(data, observed=at) if dirty else data
        try:
            e = event(root, b, c['item'], 'item.state', data, content, at=at)
        except Invalid as x:
            warn(f'{c["item"]} on {b}: {x}; snapshot dropped')
            continue
        out.append((e, f'{c["item"]}\t{b}', digest(data)))
    return out


def snapshot_cli(args):
    if len(args) > 1:
        return dict(appended=0, skipped='usage: snapshot [<item>]')
    root = st.repo_root()
    if board_config(root) is None:
        return dict(appended=0, skipped='no board')
    snaps = snapshot_events(root, args[0] if args else None)
    n = _append(root, [e for e, _, _ in snaps], {e['id']: (k, dg) for e, k, dg in snaps})
    return dict(appended=n, unchanged=len(snaps) - n)


# ----------------------------------------------------------------------------- CLI
def current_branch(root):
    code, out = git(root, 'symbolic-ref', '--quiet', '--short', 'HEAD')
    return out.strip() if code == 0 else None


LANE_KINDS = ('started', 'merged', 'conflict')


def lane_cli(args):
    opts, i = {}, 0
    kind = args[0] if args else None
    if kind not in LANE_KINDS:
        return dict(appended=0, skipped='usage: lane started|merged|conflict --item I --lane L --lane-branch B --sha S [--result ff|merge]')
    rest = args[1:]
    while i < len(rest):
        k = rest[i]
        if k not in ('--item', '--lane', '--lane-branch', '--sha', '--result') or i + 1 >= len(rest):
            return dict(appended=0, skipped=f'usage: unknown or incomplete option {k}')
        opts[k[2:]] = rest[i + 1]
        i += 2
    missing = [k for k in ('item', 'lane', 'lane-branch', 'sha') if not opts.get(k)]
    if missing:
        return dict(appended=0, skipped=f'usage: --{missing[0]} is required')
    if kind == 'merged' and opts.get('result') not in ('ff', 'merge'):
        return dict(appended=0, skipped='usage: lane merged needs --result ff|merge')
    root = st.repo_root()
    if board_config(root) is None:
        return dict(appended=0, skipped='no board')
    branch = current_branch(root)
    if branch is None:
        return dict(appended=0, skipped='detached HEAD')
    data = dict(lane=opts['lane'], lane_branch=opts['lane-branch'], sha=opts['sha'])
    if kind == 'merged':
        data['result'] = opts['result']
    e = event(root, branch, opts['item'], f'lane.{kind}', data, {'lane': opts['lane'], 'sha': opts['sha']})
    return dict(appended=_append(root, [e]))


def main(argv):
    try:
        if argv and argv[0] == 'lane':
            out = lane_cli(argv[1:])
        elif argv and argv[0] == 'snapshot':
            out = snapshot_cli(argv[1:])
        else:
            out = dict(appended=0, skipped='usage: outbox.py snapshot [<item>] | lane ...')
    except Exception as e:                            # noqa: BLE001 - best effort: always exit 0
        warn(e)
        out = dict(appended=0, skipped=one_line(str(e))[:300])
    print(json.dumps(out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
