"""A fake agent board for offline tests (ADR-0005 bridge, plan Decision 12).

A stdlib HTTP server on 127.0.0.1 that ports the board's checks, each with its source in agent-board
5e5aae2. `FakeBoard(...).start()` returns its base URL; `stop()` shuts it down.

Options:
  tokens        {client id: secret}; any other client id is a valid Access token not mapped to a person
  granted_repos repos (or `<repo>/` prefixes) the token may ingest into; None = every repo
  answers       {"questions": [QuestionView], "answers": {question: [Answer]}}; "{origin}" is replaced
  mode          ok | redirect (302 to redirect_to) | html (200 text/html) | 500 | die_after_bytes
  die_after     with die_after_bytes: once this many request-body bytes have arrived, the next ingest is
                applied and the connection is dropped without a response, once; then mode is ok
"""
import datetime
import json
import re
import socket
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# src/speclane/ingest.ts:14-15
MAX_EVENTS, MAX_BYTES = 500, 1_000_000
# src/events.ts:43
MAX_BODY = 10_000
# src/speclane/snapshots.ts MAX_TIP_SKEW_MS
MAX_TIP_SKEW = datetime.timedelta(hours=24)
# src/speclane/ingest.ts RETRY
RETRY = {'invalid': False, 'unsupported_version': False, 'forbidden': True, 'too_large': False, 'batch_limit': True}
# src/speclane/event-v1.ts
ID_RE = re.compile(r'^[A-Za-z0-9._:-]{1,128}$')
TYPE_RE = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
ISO_TIME_RE = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:\d{2})$')
REPO_SEGMENT_RE = re.compile(r'^[a-z0-9._-]+$')
LOCAL_REPO_RE = re.compile(r'^local:[0-9a-f]{16}$')
ITEM_RE = re.compile(r'^[a-z0-9][a-z0-9-]*$')
CONTROL_RE = re.compile(r'[\x00-\x1f\x7f]')
# src/events.ts isValidChannel
CHANNEL_SEGMENT_RE = re.compile(r'^[a-z0-9._:-]+$')
MAX_CHANNEL = 256


def parse_instant(s):
    """event-v1.ts parseInstant -> aware datetime or None."""
    if not isinstance(s, str) or not ISO_TIME_RE.match(s):
        return None
    m = re.match(r'^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-]\d{2}:\d{2})$', s)
    off = '+00:00' if m.group(4) == 'Z' else m.group(4)
    try:
        return datetime.datetime.fromisoformat(f'{m.group(1)}:{m.group(2) or "00"}.{(m.group(3) or "0")[:6].ljust(6, "0")}{off}')
    except ValueError:
        return None


def has_shape(raw):
    """event-v1.ts hasShape."""
    if not isinstance(raw, dict):
        return False
    v, b = raw.get('v'), raw.get('branch')
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and isinstance(raw.get('id'), str) and bool(ID_RE.match(raw['id']))
            and parse_instant(raw.get('at')) is not None
            and isinstance(raw.get('repo'), str)
            and isinstance(b, str) and len(b) > 0 and not CONTROL_RE.search(b) and len(b.encode('utf-8')) <= 255
            and isinstance(raw.get('item'), str)
            and isinstance(raw.get('type'), str) and bool(TYPE_RE.match(raw['type']))
            and isinstance(raw.get('data'), dict))


def valid_repo(repo):
    """event-v1.ts isValidRepo."""
    if LOCAL_REPO_RE.match(repo):
        return True
    segs = repo.split('/')
    return len(segs) == 3 and all(REPO_SEGMENT_RE.match(s) and s not in ('.', '..') for s in segs)


def has_valid_form(e):
    """event-v1.ts hasValidForm (with events.ts isValidChannel)."""
    channel = f'{e["repo"]}/items/{e["item"]}'
    return (valid_repo(e['repo']) and bool(ITEM_RE.match(e['item'])) and len(channel) <= MAX_CHANNEL
            and all(CHANNEL_SEGMENT_RE.match(s) and s not in ('.', '..') for s in channel.split('/')))


def is_valid_snapshot(e, now):
    """snapshots.ts isValidSnapshot."""
    if e['type'] != 'item.state':
        return True
    t = parse_instant(e['data'].get('tip_time'))
    return t is not None and t <= now + MAX_TIP_SKEW


def render_feed_body(e):
    """ingest.ts renderFeedBody (JSON.stringify(data, null, 2) == json.dumps(indent=2, ensure_ascii=False))."""
    return f'`{e["type"]}` at {e["at"]} ({e["id"]})\n\n```json\n{json.dumps(e["data"], indent=2, ensure_ascii=False)}\n```'


def size(raw):
    return len(json.dumps(raw, separators=(',', ':'), ensure_ascii=False).encode('utf-8'))


def newer(a, b):
    """snapshots.ts newer: (tip_time, at, id)."""
    ka = (parse_instant(a['data']['tip_time']), parse_instant(a['at']), a['id'])
    kb = (parse_instant(b['data']['tip_time']), parse_instant(b['at']), b['id'])
    return ka > kb


class FakeBoard:
    def __init__(self, tokens=None, granted_repos=None, answers=None, mode='ok', redirect_to=None, die_after=0):
        self.tokens = dict(tokens if tokens is not None else {'id-test': 'secret-test'})
        self.granted_repos = granted_repos
        self.answers = answers or {'questions': [], 'answers': {}}
        self.mode, self.redirect_to, self.die_after = mode, redirect_to, die_after
        self.requests = []          # [{"method", "path", "query", "headers", "body"}]
        self.stored = {}            # (repo, id) -> event
        self.feed = []              # stored events, in order
        self.winners = {}           # (repo, item, branch) -> winning item.state
        self.gone = {}              # (repo, item, branch) -> latest branch.gone
        self.bytes_in = 0
        self.lock = threading.Lock()
        self.server = None

    # ------------------------------------------------------------------ lifecycle
    def start(self):
        board = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                board.handle(self, 'GET')

            def do_POST(self):
                board.handle(self, 'POST')

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'
        return self.url

    def stop(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    # ------------------------------------------------------------------ HTTP
    def reply(self, h, status, body, ctype='application/json', headers=()):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        h.send_response(status)
        h.send_header('content-type', ctype)
        h.send_header('content-length', str(len(data)))
        for k, v in headers:
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(data)

    def error(self, h, status, code, message):
        """board-do.ts jsonError."""
        self.reply(h, status, {'error': {'code': code, 'message': message}})

    def handle(self, h, method):
        u = urllib.parse.urlsplit(h.path)
        n = int(h.headers.get('content-length') or 0)
        body = h.rfile.read(n) if n else b''
        with self.lock:
            self.bytes_in += len(body)
            self.requests.append(dict(method=method, path=u.path, query=dict(urllib.parse.parse_qsl(u.query)),
                                      headers={k.lower(): v for k, v in h.headers.items()}, body=body))
        if self.mode == 'redirect':
            return self.reply(h, 302, b'', 'text/plain', [('location', (self.redirect_to or self.url) + h.path)])
        if self.mode == 'html':
            return self.reply(h, 200, b'<html><body>Sign in with Cloudflare Access</body></html>', 'text/html')
        if self.mode == '500':
            return self.error(h, 500, 'internal', 'boom')
        # src/guard.ts browserGuard
        origin = h.headers.get('Origin')
        if origin is not None and origin != self.url:
            return self.error(h, 403, 'cross_origin', 'cross-origin requests are not accepted')
        site = h.headers.get('Sec-Fetch-Site')
        if site is not None and site not in ('same-origin', 'none'):
            return self.error(h, 403, 'cross_origin', 'cross-site requests are not accepted')
        if method == 'POST':
            ctype = (h.headers.get('content-type') or '').split(';')[0].strip().lower()
            if ctype != 'application/json':
                return self.error(h, 415, 'unsupported_media_type', 'request bodies must be application/json')
        # src/auth.ts: Access verifies the token (401); the board maps it to a person (403 unmapped_principal)
        cid, secret = h.headers.get('CF-Access-Client-Id'), h.headers.get('CF-Access-Client-Secret')
        if not cid or not secret:
            return self.error(h, 401, 'unauthenticated', 'no Access token')
        if cid not in self.tokens:
            return self.error(h, 403, 'unmapped_principal', f'service:{cid} is not mapped to a person')
        if self.tokens[cid] != secret:
            return self.error(h, 401, 'unauthenticated', 'bad Access token')
        if method == 'POST' and u.path == '/v1/ingest':
            return self.ingest(h, body)
        if method == 'GET' and u.path == '/v1/questions':
            return self.questions(h, dict(urllib.parse.parse_qsl(u.query)))
        if method == 'GET' and u.path == '/v1/answers':
            return self.get_answers(h, dict(urllib.parse.parse_qsl(u.query)))
        return self.error(h, 404, 'not_found', f'no route for {u.path}')

    # ------------------------------------------------------------------ /v1/ingest (src/speclane/ingest.ts)
    def ingest(self, h, body):
        try:
            env = json.loads(body.decode('utf-8'))
        except ValueError:
            return self.error(h, 400, 'invalid_json', 'body is not JSON')
        if not isinstance(env, dict) or not isinstance(env.get('events'), list):
            return self.error(h, 400, 'invalid_envelope', 'body must be { events: [...] }')
        die = self.mode == 'die_after_bytes' and self.bytes_in >= self.die_after
        accepted, rejected = [], []
        total, limited = 0, False
        now = datetime.datetime.now(datetime.timezone.utc)
        with self.lock:
            for index, raw in enumerate(env['events']):
                rid = raw.get('id') if isinstance(raw, dict) and isinstance(raw.get('id'), str) else None

                def reject(reason):
                    r = dict(index=index, reason=reason, retry=RETRY[reason])
                    if rid is not None:
                        r['id'] = rid
                    rejected.append(r)
                s = size(raw)
                if s > MAX_BYTES:
                    reject('too_large')
                    continue
                if not limited:
                    total += s
                    if index >= MAX_EVENTS or total > MAX_BYTES:
                        limited = True
                if limited:
                    reject('batch_limit')
                    continue
                reason = self.check_and_apply(raw, now)
                if reason:
                    reject(reason)
                else:
                    accepted.append(raw['id'])
        if die:
            self.mode = 'ok'
            h.close_connection = True
            try:
                h.connection.shutdown(socket.SHUT_RDWR)   # applied, then gone: the client never sees a reply
            except OSError:
                pass
            return None
        return self.reply(h, 200, dict(accepted=accepted, rejected=rejected))

    def granted(self, repo):
        if self.granted_repos is None:
            return True
        return any(repo == g or (g.endswith('/') and (repo + '/').startswith(g)) for g in self.granted_repos)

    def check_and_apply(self, raw, now):
        if not has_shape(raw):
            return 'invalid'
        if raw['v'] != 1:
            return 'unsupported_version'
        if not has_valid_form(raw) or not is_valid_snapshot(raw, now):
            return 'invalid'
        if not self.granted(raw['repo']):
            return 'forbidden'
        if len(render_feed_body(raw)) > MAX_BODY:
            return 'too_large'
        key = (raw['repo'], raw['id'])
        if key in self.stored:                      # dedupe by (repo, id): accepted, stored once
            return None
        self.stored[key] = raw
        self.feed.append(raw)
        card = (raw['repo'], raw['item'], raw['branch'])
        if raw['type'] == 'item.state':
            cur = self.winners.get(card)
            if cur is None or newer(raw, cur):
                self.winners[card] = raw
        elif raw['type'] == 'branch.gone':
            self.gone[card] = raw
        return None

    # ------------------------------------------------------------------ reads (src/speclane/answers.ts)
    def fill(self, v):
        if isinstance(v, str):
            return v.replace('{origin}', self.url)
        if isinstance(v, list):
            return [self.fill(x) for x in v]
        if isinstance(v, dict):
            return {k: self.fill(x) for k, x in v.items()}
        return v

    def questions(self, h, q):
        state = q.get('state') or 'open'
        if state not in ('open', 'all'):
            return self.error(h, 400, 'invalid_state', 'state must be open or all')
        out = [x for x in self.answers.get('questions', [])
               if (not q.get('repo') or x['repo'] == q['repo']) and (not q.get('item') or x['item'] == q['item'])
               and (state == 'all' or x.get('closed_at') is None)]
        return self.reply(h, 200, {'questions': self.fill(out)})

    def get_answers(self, h, q):
        for k in ('repo', 'item', 'question'):
            if not q.get(k):
                return self.error(h, 400, 'missing_parameter', f'{k} is required')
        qs = [x for x in self.answers.get('questions', []) if (x['repo'], x['item'], x['question']) == (q['repo'], q['item'], q['question'])]
        if not qs:
            return self.reply(h, 200, {'answers': []})
        return self.reply(h, 200, {'answers': self.fill(self.answers.get('answers', {}).get(q['question'], []))})
