#!/usr/bin/env python3
"""speclane board HTTP (ADR-0005): credentials, a no-redirect opener and request().

Shared by scripts/board_ship.py and scripts/board_answers.py; nothing else talks to the board.

- Credentials come only from the environment, never from a file: SPECLANE_BOARD_CLIENT_ID and
  SPECLANE_BOARD_CLIENT_SECRET, sent as the Cloudflare Access service-token headers, and only when
  SPECLANE_BOARD_URL (normalised like board.url) equals the configured board origin. A branch's committed
  config therefore can't send your token to another host.
- Redirects are never followed: urllib's default handler copies every header, Access secret included,
  onto the redirect target. Any 3xx is an `auth` error.
- No header value is ever printed, logged, written or put in an error message.
"""
import http.client
import json
import os
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import outbox  # noqa: E402

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_URL, ENV_ID, ENV_SECRET = 'SPECLANE_BOARD_URL', 'SPECLANE_BOARD_CLIENT_ID', 'SPECLANE_BOARD_CLIENT_SECRET'
TIMEOUT = 15


class BoardError(Exception):
    """kind: 'network' (connection, timeout, 5xx, 429), 'auth' (401, 403, any 3xx, a 2xx that isn't a JSON
    object) or 'client' (any other 4xx). status: the HTTP status, if any. code: the board's error.code."""

    def __init__(self, kind, message, status=None, code=None):
        super().__init__(message)
        self.kind, self.status, self.code = kind, status, code

    def __repr__(self):
        return f'BoardError({self.kind!r}, {str(self)!r}, status={self.status!r}, code={self.code!r})'


def version():
    try:
        with open(os.path.join(PLUGIN_ROOT, '.claude-plugin', 'plugin.json')) as f:
            return str(json.load(f).get('version') or 'unknown')
    except (OSError, ValueError):
        return 'unknown'


def credentials(cfg):
    """(client id, client secret) from the environment, or None unless SPECLANE_BOARD_URL matches cfg['url']."""
    if not cfg:
        return None
    trusted = outbox.normalise_origin(os.environ.get(ENV_URL) or '')
    cid, secret = os.environ.get(ENV_ID) or '', os.environ.get(ENV_SECRET) or ''
    if not trusted or trusted != cfg.get('url') or not cid or not secret:
        return None
    return cid, secret


def missing_credentials(cfg):
    return f'no board credentials for {cfg["url"]}: set {ENV_URL}/CLIENT_ID/CLIENT_SECRET'


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                                   # urllib then raises HTTPError for the 3xx


_opener = urllib.request.build_opener(_NoRedirect)


def _code(raw):
    try:
        body = json.loads(raw.decode('utf-8', 'replace'))
        err = body.get('error') if isinstance(body, dict) else None
        code = err.get('code') if isinstance(err, dict) else None
        return code if isinstance(code, str) and len(code) <= 64 else None
    except ValueError:
        return None


def _status_error(method, path, status, raw):
    code = _code(raw) if 300 > status or status >= 400 else None
    what = f'{method} {path}: HTTP {status}' + (f' ({code})' if code else '')
    if 300 <= status < 400:
        return BoardError('auth', f'{what}: a redirect, not followed (an Access login page?)', status)
    if status in (401, 403):
        return BoardError('auth', what, status, code)
    if status == 429 or status >= 500:
        return BoardError('network', what, status, code)
    return BoardError('client', what, status, code)


def request(cfg, creds, method, path, body=None, query=None, timeout=TIMEOUT):
    """One request to the board; -> the JSON object it returned. Raises BoardError."""
    url = cfg['url'] + path + ('?' + urllib.parse.urlencode(query) if query else '')
    headers = {'accept': 'application/json', 'user-agent': f'speclane/{version()}',
               'CF-Access-Client-Id': creds[0], 'CF-Access-Client-Secret': creds[1]}
    data = None
    if body is not None:
        data = json.dumps(body, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        headers['content-type'] = 'application/json'
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    err = None
    try:
        with _opener.open(req, timeout=timeout) as resp:
            status, raw = resp.status, resp.read()
    except urllib.error.HTTPError as e:
        try:
            raw = e.read()
        except Exception:                             # noqa: BLE001
            raw = b''
        err = _status_error(method, path, e.code, raw)
    except (urllib.error.URLError, socket.timeout, http.client.HTTPException, OSError) as e:
        reason = getattr(e, 'reason', None) or type(e).__name__
        err = BoardError('network', f'{method} {path}: {type(reason).__name__ if not isinstance(reason, str) else reason}')
    if err is not None:
        raise err
    if not 200 <= status < 300:
        raise _status_error(method, path, status, raw)
    try:
        out = json.loads(raw.decode('utf-8'))
    except ValueError:
        out = None
    if not isinstance(out, dict):
        raise BoardError('auth', f'{method} {path}: HTTP {status} without a JSON object (an Access login page?)', status)
    return out
