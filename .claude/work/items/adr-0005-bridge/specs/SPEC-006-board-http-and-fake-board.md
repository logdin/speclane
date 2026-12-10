---
id: SPEC-006
title: board_http.py, fake board and golden event fixtures
priority: P0
lane: A
depends_on: [SPEC-002]
status: done
commits: [809daa93a3e6c56bb6834b423095aac69ae1d5a3]
converge: pass
rounds: 0
blocked_reason: null
agents:
  review: general-purpose
---

## Context

The shipper and the importer share one HTTP layer (plan Decisions 1, 7.5 and 12).

**Credentials** come only from `os.environ`:
- `SPECLANE_BOARD_CLIENT_ID` and `SPECLANE_BOARD_CLIENT_SECRET`;
- `SPECLANE_BOARD_URL`, which must equal the origin of `board_config(root)['url']` after normalisation (needs-decision 5).

**Redirects are never followed.** urllib's default redirect handler copies the Access headers onto the redirect target (review critical 3).

**Tests** run against `tests/scripts/fake_board.py`, a stdlib server that ports agent-board's ingest checks and serves `/v1/questions` and `/v1/answers` from a fixture. Every ported rule cites its source (agent-board 5e5aae2: `src/guard.ts`, `src/speclane/event-v1.ts`, `ingest.ts`, `snapshots.ts:isValidSnapshot`, `answers.ts`). Golden events freeze a few envelopes for the contract check.

**Related**: SPEC-002 `outbox.board_config`, `outbox.event`; `tests/scripts/test_scripts.py` (shared helpers)

## Files

| Action | Path | Purpose |
|--------|------|---------|
| CREATE | `scripts/board_http.py` | Credentials, no-redirect opener, `request()` |
| CREATE | `tests/scripts/fake_board.py` | Fake board (importable; `FakeBoard().start()` returns base URL) |
| CREATE | `tests/scripts/fixtures/board_answers.json` | `/v1/questions` + `/v1/answers` responses in the board's shapes |
| CREATE | `tests/scripts/fixtures/board_events.json` | Golden events: envelope, id, rendered body length (one non-ASCII) |
| CREATE | `tests/scripts/test_board_http.py` | Cases below |

## Interfaces

```python
class BoardError(Exception):
    kind: str        # 'network' | 'auth' | 'client'
    status: int | None
    code: str | None # board error.code when present
def credentials(cfg) -> tuple[str, str] | None
def request(cfg, creds, method, path, body=None, query=None, timeout=15) -> dict
```

**Headers.** `content-type: application/json` (when there is a body), `accept: application/json`, `CF-Access-Client-Id`, `CF-Access-Client-Secret`, and `user-agent: speclane/<plugin version from .claude-plugin/plugin.json>`. No `Origin` and no `Sec-Fetch-*`.

**Error kinds:**
- **`network`:** a connection error, a timeout, a 5xx or a 429.
- **`auth`:** a 401 or 403, any 3xx (not followed), or a 2xx whose body isn't a JSON object.
- **`client`:** any other 4xx.

**Messages never carry secrets.** No message, `repr` or exception text contains a header value.

**FakeBoard** (constructor options: `tokens`, `granted_repos`, `answers`, `mode` = `ok|redirect|html|500|die_after_bytes`) implements:
- **the guard:** 415 for a non-JSON body, 403 for an `Origin` other than its own;
- **auth:** 401 without valid headers; 403 `unmapped_principal` for an unknown client id;
- **`POST /v1/ingest`:** returns `{accepted, rejected}`. It checks `hasShape`, `v`, `hasValidForm`, `isValidSnapshot` with a 24 h skew, the grant (`forbidden`), the feed body ≤ 10,000 and per-event `too_large` above 1,000,000 bytes, applies the same `limited` walk at 500 events / 1,000,000 bytes, and dedupes on (repo, id). It also tracks snapshot winners and gone marks;
- **`GET /v1/questions` and `GET /v1/answers`:** served from the fixture;
- **`requests`:** a log of every request (method, path, headers) for assertions.

## Acceptance

### Functional
- [ ] **Given** `SPECLANE_BOARD_URL` unset, or set to another origin, **Then** `credentials()` returns `None`. **Given** it equals the config URL apart from a trailing `/`, **Then** it returns the pair.
- [ ] **Given** the fake board in `redirect` mode (a 302 to a second FakeBoard), **Then** `request` raises `kind == 'auth'`, and the second board logged no request. In `html` mode it is `auth`; in `500` mode it is `network`; a 415 is `client` with `code == 'unsupported_media_type'`.
- [ ] A POST through `request` reaches the fake board with `content-type: application/json` and no `Origin` or `Sec-Fetch-Site` header. The fake board returns 415 for a body sent as `text/plain`.
- [ ] **Given** secrets `id-SECRET1` and `sec-SECRET2`, **When** every error path above runs, **Then** neither string appears in any exception's `str()` or in captured stdout or stderr.
- [ ] Each golden event in `fixtures/board_events.json` passes `outbox.event()` re-validation, the fake board's checks, and the recorded id and body length.

### Tests
- [ ] `tests/run.sh` exits 0

### Quality
- [ ] `claude plugin validate .` exits 0

### Converge Checklist
<!-- converge 2026-12-09, round 0 -->
- [x] PASS: credentials() returns None when SPECLANE_BOARD_URL is unset or set to another origin; returns the (id, secret) pair when it equals the config URL apart from a trailing / (board_http.py:51-59 (normalise_origin strips trailing /); test_board_http.py:51-62 covers all branches)
- [x] PASS: In redirect mode request raises kind=='auth' and the second board logged no request; html mode is auth; 500 mode is network; a 415 is client with code=='unsupported_media_type' (board_http.py:66-68 (_NoRedirect), :87-93 (_status_error); test_board_http.py:100-128 covers all four modes)
- [x] PASS: A POST through request reaches the fake board with content-type: application/json and no Origin or Sec-Fetch-Site header; the fake board returns 415 for a body sent as text/plain (board_http.py:99-104 (headers built without Origin/Sec-Fetch); test_board_http.py:88-98 (post_headers), :113-119 (415 for text/plain))
- [x] PASS: Given secrets id-SECRET1 and sec-SECRET2, neither string appears in any exception's str() or in captured stdout or stderr across all error paths (test_board_http.py:22 (CID/SECRET constants), :74-78 (tearDown asserts no leaks in str/repr/stdout/stderr); board_http.py never includes header values in messages)
- [x] PASS: Each golden event in fixtures/board_events.json passes outbox.event() re-validation, the fake board's checks, and the recorded id and body length (test_board_http.py:146-157 (test_golden_events): validates event_id, outbox.validate, body_length for both outbox and fake_board, posts all events accepted; line 148 confirms non-ASCII presence)
- [x] PASS: tests/run.sh exits 0 (tests/run.sh exited with code 0: ALL PASS (22 static, 50 workflow, 311 embedded, 4 examples))
- [x] PASS: claude plugin validate . exits 0 (claude plugin validate . output: 'Validation passed with warnings' (only ICON_MISSING warning, not an error))
