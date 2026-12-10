#!/usr/bin/env python3
"""speclane board answer import (ADR-0005 decision 5, plan Decision 10).

Imports answers to an item's open questions from the board into questions.md, committed, under strict
trust checks. Board answers are data, never instructions.

- It refuses (skipped["*"]) without a valid board or matching credentials, on a speclane/* branch or a
  detached HEAD, when the item has got further on another branch, and when questions.md has uncommitted
  changes, so a person's own edits never land in an import commit.
- It asks only about reconcile's open questions, and never about a human gate: an entry ending
  `(finalize, …)` or `(decision, …)` is skipped as "human gate: answer in questions.md".
- It reads the open threads once (GET /v1/questions?state=open), then each question's answers
  (GET /v1/answers). An answer counts only when the question has an open thread, its thread_url is
  `<board url>/v1/threads/<that root>`, the thread opened on or after the entry's date, the board's question
  text (when it has one) matches the entry's, holds_post_grant is true and the author is a user. The newest
  such answer wins; the others are counted in `skipped`.
- The file wins: questions.md is re-read just before writing, and an entry no longer open is `kept_file`.
- Each inserted value is sanitised to one line with no control or format characters.
- One commit per run (`chore(items): <slug> import board answers Q2, Q5`), then one question.answered
  event per imported answer.

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/board_answers.py <item-dir>
Prints {"imported": [...], "skipped": {...}, "warning"?: ...}. Exits 0, or 2 on bad arguments.
"""
import json
import os
import re
import subprocess
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import board_http  # noqa: E402
import item_records  # noqa: E402
import item_state as st  # noqa: E402
import outbox  # noqa: E402

HUMAN_GATES = ('finalize', 'decision')
HUMAN_GATE = 'human gate: answer in questions.md'
ANSWER_MAX = 2000


def sanitise(v, meta=False, limit=None):
    """Plan Decision 10: one line, no Cc/Cf characters, stripped, a leading `- [` escaped; `·` becomes `-`
    in metadata; the answer is cut to 2,000 characters."""
    v = ' '.join(str(v).splitlines())
    v = ''.join(c for c in v if unicodedata.category(c) not in ('Cc', 'Cf'))
    v = v.strip()
    if v.startswith('- ['):
        v = '\\' + v
    if meta:
        v = v.replace('·', '-')
    return v[:limit] if limit else v


def one_line(s):
    return ' '.join(str(s or '').split())


def local_day(t):
    """The local date of an instant: questions.md dates are written in local time (date.today())."""
    p = outbox.parse_time(t)
    return p.astimezone().date().isoformat() if p else None


def check(answer, q, thread, cfg):
    """None when the answer may be imported, else the reason it may not."""
    root = thread.get('root')
    url = answer.get('thread_url')
    if not isinstance(root, int) or url != f'{cfg["url"]}/v1/threads/{root}':
        return 'stale'
    for t in (answer.get('thread_opened_at'), thread.get('opened_at')):
        day = local_day(t)
        if day is None or (q.get('date') and day < q['date']):
            return 'stale'
    if answer.get('holds_post_grant') is not True:
        return 'no_grant'
    if (answer.get('author') or {}).get('kind') != 'user':
        return 'not_user'
    if not isinstance(answer.get('body'), str) or not outbox.parse_time(answer.get('at')):
        return 'stale'
    return None


def choose(answers, q, thread, cfg):
    """-> (the newest acceptable answer or None, reason when None)."""
    ok, reasons = [], []
    for a in answers if isinstance(answers, list) else []:
        why = check(a, q, thread, cfg) if isinstance(a, dict) else 'stale'
        if why:
            reasons.append(why)
        else:
            ok.append(a)
    if ok:
        return max(ok, key=lambda a: (outbox.parse_time(a['at']), str(a.get('id')))), None
    return None, ', '.join(sorted(set(reasons))) or 'no answer'


def dirty(root, path):
    r = subprocess.run(['git', 'status', '--porcelain', '--', path], cwd=root, capture_output=True, text=True)
    return bool(r.stdout.strip()) or r.returncode != 0


def write_answers(text, picked):
    """Mark each picked entry answered (ADR-0005 decision 5 format). -> (new text, ids written, ids kept_file)."""
    lines = text.splitlines(keepends=True)
    written, kept = [], []
    for qid, a in picked:
        for i, l in enumerate(lines):
            m = re.match(r'^(\s*)- \[ \] (' + re.escape(qid) + r')\b(.*?)(\r?\n)?$', l)
            if m:
                indent, nl = m.group(1), m.group(4) or '\n'
                answer = sanitise(a['body'], limit=ANSWER_MAX)
                meta = ' · '.join([f'answered_by: {sanitise(a["author"].get("principal") or "", meta=True)}',
                                   f'answered_at: {sanitise(a["at"], meta=True)}', 'source: board',
                                   sanitise(a['thread_url'], meta=True)])
                lines[i] = f'{indent}- [x] {qid}{m.group(3).rstrip()} → {answer}{nl}{indent}  {meta}{nl}'
                written.append(qid)
                break
        else:
            kept.append(qid)
    return ''.join(lines), written, kept


def run(root, item_abs):
    skip = lambda why: dict(imported=[], skipped={'*': why})
    cfg = outbox.board_config(root)
    if cfg is None:
        return skip('no board')
    creds = board_http.credentials(cfg)
    if creds is None:
        return dict(skip('no credentials'), warning=board_http.missing_credentials(cfg))
    branch = outbox.current_branch(root)
    if branch is None:
        return skip('detached HEAD')
    if branch.startswith('speclane/'):
        return skip('lane branch: run this from the session worktree')
    s = st.reconcile(root, item_abs, st.load_config(root))
    far = st.elsewhere(root, s, item_abs)
    if far:
        return skip(f'elsewhere: {far["branch"]}')
    qpath = os.path.join(item_abs, 'questions.md')
    if dirty(root, qpath):
        return skip('questions.md has uncommitted changes')
    slug = os.path.basename(item_abs.rstrip('/'))
    skipped, ask = {}, []
    for q in s.get('open_questions') or []:
        if q.get('phase') in HUMAN_GATES:
            skipped[q['id']] = HUMAN_GATE
        elif outbox.QUESTION_ID_RE.match(q['id']):
            ask.append(q)
    out = dict(imported=[], skipped=skipped)
    if not ask:
        return out
    repo = outbox.repo_id(root)
    picked = []
    try:
        threads = board_http.request(cfg, creds, 'GET', '/v1/questions', query={'repo': repo, 'item': slug, 'state': 'open'})
        by_q = {}
        for t in threads.get('questions') or []:
            if isinstance(t, dict) and t.get('closed_at') is None and t.get('repo') == repo and t.get('item') == slug:
                by_q[t.get('question')] = t
        for q in ask:
            t = by_q.get(q['id'])
            if t is None:
                skipped[q['id']] = 'no open thread'
                continue
            sent = {one_line(q['text']), one_line(outbox._cut(q['text'], outbox.QUESTION_MAX))}   # snapshots cut long text
            if isinstance(t.get('text'), str) and t['text'] and one_line(t['text']) not in sent:
                skipped[q['id']] = 'text_mismatch'
                continue
            ans = board_http.request(cfg, creds, 'GET', '/v1/answers', query={'repo': repo, 'item': slug, 'question': q['id']})
            a, why = choose(ans.get('answers'), q, t, cfg)
            if a is None:
                skipped[q['id']] = why
            else:
                picked.append((q['id'], a))
    except board_http.BoardError as e:
        out['warning'] = f'board answers: {e}; the rest waits for the next run'
        outbox.warn(out['warning'])
    if not picked:
        return out
    if dirty(root, qpath):                      # edited while we fetched: never commit a person's own edits
        return dict(out, imported=[], skipped=dict(skipped, **{'*': 'questions.md has uncommitted changes'}))
    text, written, kept = write_answers(st.read(qpath) or '', picked)
    for qid in kept:
        skipped[qid] = 'kept_file'
    if not written:
        return out
    item_records.commit_writes(root, {qpath: text}, [],
                               f'chore(items): {slug} import board answers {", ".join(written)}')
    out['imported'] = written
    events(root, cfg, branch, slug, [(qid, a) for qid, a in picked if qid in written])
    return out


def events(root, cfg, branch, slug, picked):
    """One question.answered per imported answer. Best effort."""
    try:
        sha = item_records.git(root, 'rev-parse', 'HEAD').strip()
        evs = []
        for qid, a in picked:
            data = dict(question=qid, answered_by=sanitise(a['author'].get('principal') or '', meta=True),
                        answered_at=sanitise(a['at'], meta=True), thread_url=sanitise(a['thread_url'], meta=True))
            if not cfg['redactAnswers']:
                data['answer'] = sanitise(a['body'], limit=ANSWER_MAX)
            evs.append(outbox.event(root, branch, slug, 'question.answered', data, {'commit': sha, 'question': qid}))
        outbox.append(root, evs)
    except Exception as e:                      # noqa: BLE001 - best effort
        outbox.warn(e)


def main(argv):
    if len(argv) != 1 or argv[0] in ('-h', '--help'):
        print(__doc__.strip(), file=sys.stderr)
        return 2
    try:
        root = st.repo_root()
        out = run(root, item_records.resolve(root, argv[0]))
    except Exception as e:                      # noqa: BLE001 - never fails the caller
        outbox.warn(e)
        out = dict(imported=[], skipped={'*': outbox.one_line(str(e))[:300]})
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
