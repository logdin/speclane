#!/usr/bin/env python3
"""speclane item records: the only writer of a work item's `phases/<phase>.md` records.

Every change is committed at once with `git commit --only -- <its own files>`, so nothing else in
the tree or index is touched, and records stay what ADR-0003 says they are: committed, written once,
never re-checked by item_state.py. Writes go through this script (not the Write/Edit tools), so a
workDir under .claude/ asks for no approval (design N6).

Usage (from the repo root, or any directory inside it):
  python3 -I scripts/item_records.py write <item-dir> <phase> [--fail] [--by WHO] [--why TEXT] [--started N] [key=value ...]
      record a recorded phase's result. `attempt` counts up after a `fail` record.
  python3 -I scripts/item_records.py human <item-dir>
      if the item's current phase is a recorded human phase you have already done, record it.
      Today that is `intake` (done when the README sets `type`) and an `unverified` finalize whose
      question you answered `→ accept` (recorded as exit: pass, manual: "true").
  python3 -I scripts/item_records.py finalize <item-dir> --check
  python3 -I scripts/item_records.py finalize <item-dir> --verdict pass|fail|unverified --report PATH [--with PATH ...] [--why TEXT] [--advisory TEXT] [--started N]
      /speclane:finalize's record, committed together with its reports (PATHs relative to the item folder).
      --check only says whether a record can be written. Legacy items, and types whose flow has no finalize,
      get no record (`recorded: null`). `unverified` (no gate commands ran) burns no attempt and asks a
      question in questions.md; answering it `→ accept` lets `human` record a manual pass.
  python3 -I scripts/item_records.py redo <item-dir> <phase>
      delete that phase's record and every later record of the item's flow, in one commit.
      Refused for derived phases (spec, approve, execute): they keep no record.
  python3 -I scripts/item_records.py lead-check <item-dir>
      print item_state.lead_status() (ADR-0006 lead mode). Exit 0 when lead mode is on, 1 (same why) when off.
  python3 -I scripts/item_records.py approve --lead <item-dir> <SPEC-NNN>...
      the lead's approval: each named draft becomes `status: approved` plus an approved_by line naming the
      lead, all or nothing, in one commit. Refused unless lead mode is on, approve is leadable for the type,
      the item is at approve (active), and every named spec is an approvable draft. You approve by hand.
  python3 -I scripts/item_records.py handoff-record <item-dir> --json FILE [--started N]
      lead mode's writer of reports/handoff-check.md: init's step 5 report from the handoff-check agent's
      JSON in FILE, plus `**Round**` and a `**Checked**` hash (git hash-object --no-filters) of every
      draft, committed with the drafts. Unparsable JSON goes under `## Unparsed output`.
  python3 -I scripts/item_records.py decision <item-dir> --tier fits|extends|ask --adr ADR-NNNN|none --text TEXT
      log a lead decision in decisions.md (ADR-0006 decision 6), committed alone. `extends` or `--adr none`
      marks it [review]. `ask` needs a Proposed ADR, marks it [yours], and opens a question in questions.md,
      committed with decisions.md and the ADR, so the item waits on you.
  python3 -I scripts/item_records.py decisions <item-dir>
      print the log as a `### Decisions made` list for a PR body (`- none` when empty). Prints text, not JSON.
  python3 -I scripts/item_records.py defer <item-dir> <SPEC-NNN> --by human --reason TEXT
      yours only (plan Decision 18): park a draft or approved spec. status: deferred, a one-line
      deferred_reason after it, any approved_by line removed, the README Specifications row updated;
      both files committed as `chore(items): <slug> defer SPEC-NNN` (execute's pre-flight checks that
      subject). Refused for a spec whose code landed (a `Spec:` trailer on any branch), while a lane branch
      of the item exists, when the item got further on another branch, and for types with a fixed spec shape.
  python3 -I scripts/item_records.py undefer <item-dir> <SPEC-NNN> --by human
      back to status: draft (approve it again), deferred_reason removed, README row updated, committed as
      `chore(items): <slug> undefer SPEC-NNN`. Refused once finalize passed.
--started N (write, finalize, handoff-record): the epoch second the agent run this commit closes began. It adds a
`Started: N` trailer to the commit message, for the timeline's agent/waiting split; nothing derives state from it.
N must be a positive integer, at most 300 seconds after now.
Flags may come before or after the item. Prints JSON. Exit 0 on success (including "nothing to do"), 1 on an error.
"""
import datetime
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import item_state as st  # noqa: E402


def git(root, *a):
    r = subprocess.run(['git', *a], cwd=root, capture_output=True, text=True)
    if r.returncode:
        why = (r.stderr.strip() or r.stdout.strip() or 'no output (a hook may have rejected it)')[:300]
        raise st.Error(f'git {a[0]} failed (exit {r.returncode}): {why}')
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


def commit_writes(root, writes, extra, msg):
    """Write {path: text}, then commit them with `extra` (files already on disk) in one commit.
    If anything fails, the written files get their old contents back and are unstaged, so a failed
    commit never leaves a record on disk that item_state.py would count."""
    old = {p: st.read(p) for p in writes}
    rel = [os.path.relpath(p, root) for p in [*writes, *extra]]
    staged_before = set(git(root, 'diff', '--cached', '--name-only', '--', *rel).split('\n')) if rel else set()
    try:
        for p, text in writes.items():
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, 'w') as f:
                f.write(text)
        git(root, 'add', '--', *rel)
        git(root, 'commit', '-q', '--only', '-m', msg, '--', *rel)
    except BaseException:
        for p, text in old.items():
            if text is None:
                if os.path.exists(p):
                    os.remove(p)
            else:
                with open(p, 'w') as f:
                    f.write(text)
        undo = [f for f in rel if f not in staged_before]    # what this call staged; files you had staged stay staged
        if undo:
            subprocess.run(['git', 'reset', '-q', '--', *undo], cwd=root, capture_output=True)
        raise
    return git(root, 'rev-parse', '--short', 'HEAD').strip()


EXITS = ('pass', 'fail', 'unverified')
STARTED_SKEW = 300          # seconds a --started value may lie after now (clock skew between machines)


def check_started(v):
    """--started's value -> int, or an error naming the flag. None stays None (no flag given)."""
    if v is None:
        return None
    if not re.fullmatch(r'[0-9]+', str(v)) or int(v) <= 0:
        raise st.Error(f'--started must be a positive integer (epoch seconds), got {v!r}')
    if int(v) > time.time() + STARTED_SKEW:
        raise st.Error(f'--started {v} is more than {STARTED_SKEW} seconds after the current time')
    return int(v)


def with_started(msg, started):
    """The commit message, plus a `Started: N` trailer paragraph when a run start was given."""
    return msg if started is None else f'{msg}\n\nStarted: {started}'


def fails_so_far(prev):
    """Failed attempts recorded before this one. A fail record's `attempt` is its fail count; an
    `unverified` record carries the count forward unchanged (it is not a failed attempt)."""
    n = str(prev.get('attempt') or '')
    if prev.get('exit') == 'fail':
        return int(n) if n.isdigit() else 1
    if prev.get('exit') == 'unverified':
        return int(n) if n.isdigit() else 0
    return 0


ACCEPT_KEYS = ('accepted_by', 'accepted_files')


def check_acceptance(root, item_abs, phase, exit_, by, outputs):
    """ADR-0006 decision 1: `accepted_by: human` and `accepted_files` on a decide record. Both optional,
    validated when present; `files` and `accepted_files` entries must resolve (st.resolve_entries)."""
    given = [k for k in ACCEPT_KEYS if k in outputs]
    if given and phase != 'decide':
        raise st.Error(f'{", ".join(given)}: only a decide record takes acceptance keys, not {phase}')
    if phase != 'decide':
        return
    if given and exit_ == 'fail':
        raise st.Error(f'{", ".join(given)}: a fail record accepts nothing')
    if 'accepted_by' in outputs:
        if outputs['accepted_by'] != 'human':
            raise st.Error(f'accepted_by: must be human, got {outputs["accepted_by"]!r}')
        if by != 'human':
            raise st.Error('accepted_by=human needs --by human: you write the acceptance yourself')
    if ('accepted_by' in outputs) != bool(str(outputs.get('accepted_files') or '').strip()):
        raise st.Error('accepted_by and a non-empty accepted_files go together: give both or neither')
    for k in ('files', 'accepted_files'):
        if k not in outputs:
            continue
        resolved, unresolved = st.resolve_entries(root, item_abs, outputs[k])
        if unresolved:
            raise st.Error(f'{k}: unresolved entries: {", ".join(unresolved)} (paths are files inside the item folder; '
                           f'ADR-NNNN is a file in the item\'s docs/ or the repo\'s docs/adr/)')
        if k == 'accepted_files':
            for e in resolved:
                status = st.adr_status(e['path']) if st.is_adr(e) else 'Accepted'
                if status != 'Accepted':
                    raise st.Error(f'accepted_files: {e["entry"]} has Status {status or "(none)"}, not Accepted: '
                                   'accept the ADR before accepting it here')


def write(root, item_abs, phase, exit_='pass', by='agent', why=None, outputs=None, extra=(), also=None, started=None):
    """Write and commit one record. `extra`: files (on disk) committed with it. `also`: {path: text}
    written and committed with it, e.g. questions.md. `started`: the run's start (a Started: trailer)."""
    outputs = outputs or {}
    if exit_ not in EXITS:
        raise st.Error(f'exit must be one of {", ".join(EXITS)}')
    typ = item_type(item_abs)
    if phase not in st.PHASES:
        raise st.Error(f'unknown phase {phase!r}')
    if st.PHASES[phase]['kind'] != 'record':
        raise st.Error(f'{phase} keeps no record: it is worked out from the spec files')
    if phase not in st.FLOWS[typ]:
        raise st.Error(f'{phase} is not a phase of the {typ} flow')
    missing = [k for k in st.PHASES[phase]['keys'] if k not in outputs]
    if exit_ != 'fail' and missing:
        raise st.Error(f'{phase}: a {exit_} record needs {", ".join(missing)}')
    check_acceptance(root, item_abs, phase, exit_, by, outputs)
    path = os.path.join(item_abs, 'phases', f'{phase}.md')
    prev = st.parse_fm(st.read(path)) if os.path.isfile(path) else {}
    if prev.get('exit') == 'pass':
        raise st.Error(f'{phase} already passed: records are written once (use redo to run it again)')
    n = fails_so_far(prev)
    attempt = n if exit_ == 'unverified' else n + 1
    head = git(root, 'rev-parse', '--short', 'HEAD').strip()
    lines = ['---', f'phase: {phase}', f'exit: {exit_}', f'at: {head}',
             f'checked_by: {quote(by)}', f'attempt: {attempt}']
    if why:
        lines.append(f'why: {quote(why)}')
    lines += [f'{k}: {quote(v)}' for k, v in outputs.items() if re.match(r'^[a-z_]+$', k)]
    for k in (k for k in outputs if not re.match(r'^[a-z_]+$', k)):
        print(f'warning: output key {k!r} dropped: keys are lower_snake_case', file=sys.stderr)
    sha = commit_writes(root, {path: '\n'.join(lines + ['---', '']), **(also or {})}, extra,
                        with_started(f'chore(items): {os.path.basename(item_abs)} {phase} {exit_}', started))
    phase_event(root, item_abs, phase, exit_, attempt, by)
    return dict(recorded=phase, exit=exit_, attempt=attempt, commit=sha)


def phase_event(root, item_abs, phase, exit_, attempt, by):
    """ADR-0005: append item.phase.recorded for the record just committed (HEAD). Only with a board, never on
    a speclane/* branch or a detached HEAD. Best effort: the record, its commit and the output never change."""
    try:
        import outbox
        if outbox.board_config(root) is None:
            return
        branch = st.current_branch(root)
        if branch == '(detached)' or branch.startswith('speclane/'):
            return
        full = git(root, 'rev-parse', 'HEAD').strip()      # the full sha, so the id equals backfill's
        e = outbox.event(root, branch, os.path.basename(item_abs), 'item.phase.recorded',
                         dict(phase=phase, exit=exit_, attempt=attempt, commit=full, checked_by=by), {'commit': full})
        outbox.append(root, [e])
    except Exception as e:                      # noqa: BLE001 - best effort (ADR-0005 bridge, plan Decision 3)
        try:
            import outbox
            outbox.warn(e)
        except Exception:                       # noqa: BLE001
            print(f'speclane: board outbox: {e}', file=sys.stderr)


# ----------------------------------------------------------------------------- finalize
UNVERIFIED_Q = ('finalize ran no gate commands. Answer `→ accept` to record it as a manual pass, '
                'or configure commands (gate, or analyze/test) and run /speclane:finalize again, or waive finalize')


def finalize_q(text):
    """The latest finalize question in questions.md: (id, open, answer) or None."""
    last = None
    for m in re.finditer(r'^\s*- \[( |x|X)\] (Q\d+):.*\(finalize, [^)]*\)[ \t]*(?:(?:→|->)[ \t]*(.*))?$', text or '', re.M):
        last = (m.group(2), m.group(1) == ' ', (m.group(3) or '').strip())
    return last


def finalize_target(root, item_abs):
    """Why no finalize record can be written now (an error), None when legacy-style (no record), or
    the reconciled state when a record can be written."""
    typ = item_type(item_abs)
    if typ == 'legacy' or 'finalize' not in st.FLOWS.get(typ, []):
        return None
    prev = st.parse_fm(st.read(os.path.join(item_abs, 'phases', 'finalize.md')))
    if prev.get('exit') == 'pass':
        raise st.Error(f'finalize already passed: records are written once '
                       f'(/speclane:next {os.path.basename(item_abs)} --redo finalize to run it again)')
    s = st.reconcile(root, item_abs, st.load_config(root))
    if s.get('phase') != 'finalize':
        raise st.Error(f'{s["item"]} is at {s.get("phase") or s.get("state")}, not finalize: '
                       f'no finalize record now ({s.get("why") or "run /speclane:next " + s["item"]})')
    if s.get('state') == 'blocked':
        raise st.Error(f'{s["item"]} is blocked ({s.get("why")}): fix the cause, then '
                       f'/speclane:next {s["item"]} --redo finalize, and finalize again')
    far = st.elsewhere(root, s, item_abs)
    if far:
        where = f'its worktree {far["worktree"]}' if far.get('worktree') else f'branch {far["branch"]} (switch to it)'
        raise st.Error(f'{s["item"]} has got further on branch {far["branch"]}: finalize it in {where}')
    return s


def item_file(item_abs, rel):
    p = os.path.realpath(os.path.join(item_abs, rel))
    base = os.path.realpath(item_abs)
    if not p.startswith(base + os.sep) or not os.path.isfile(p):
        raise st.Error(f'{rel}: not a file inside the item folder')
    return os.path.join(item_abs, os.path.relpath(p, base))


def gate_commands(root):
    """The configured gate commands (commands.gate, else analyze and test), as finalize's gate runs them."""
    raw = st.read(os.path.join(root, '.claude', 'speclane.json'))
    try:
        cmds = (json.loads(raw) if raw else {}).get('commands') or {}
    except (ValueError, AttributeError):
        raise st.Error('.claude/speclane.json is not valid JSON')
    gate = cmds.get('gate')
    listed = gate if isinstance(gate, list) else [cmds.get('analyze'), cmds.get('test')]
    return [c for c in listed if c not in (None, '', {})]


def finalize(root, item_abs, verdict=None, report=None, with_=(), why=None, advisory=None, check=False, started=None):
    typ = item_type(item_abs)
    if not check:
        if verdict not in EXITS:
            raise st.Error(f'--verdict must be one of {", ".join(EXITS)}')
        if not report:
            raise st.Error('--report is required')
        files = [item_file(item_abs, f) for f in (report, *with_)]
    s = finalize_target(root, item_abs)
    if s is None:
        return dict(recorded=None, why=f'{typ} item: no finalize record; its reports stay as finalize leaves them')
    if check:
        return dict(ok=True, item=s['item'], type=typ)
    # The verdict rule (design §3.2) is enforced here, not only in the skill's prose.
    gated = bool(gate_commands(root))
    if verdict == 'unverified' and gated:
        raise st.Error('verdict unverified means no gate commands ran, but .claude/speclane.json configures some: '
                       'run them, then record pass or fail')
    if verdict in ('pass', 'fail') and not gated:
        raise st.Error(f'verdict {verdict} needs gate commands, and .claude/speclane.json configures none: '
                       'record unverified')
    outputs = dict(verdict=verdict, report=report)
    if advisory:
        outputs['advisory'] = advisory
    also = {}
    qp = os.path.join(item_abs, 'questions.md')
    text = st.read(qp) or ''
    q = finalize_q(text)
    if verdict != 'unverified' and q and q[1]:
        # The open "no gate commands" question no longer applies: close it in the same commit.
        also[qp] = re.sub(rf'^(\s*)- \[ \] {q[0]}:(.*)$', rf'\1- [x] {q[0]}:\2 → superseded by finalize {verdict}',
                          text, count=1, flags=re.M)
    if verdict == 'unverified':
        if not (q and q[1]):                    # one open finalize question at a time
            n = max([int(x) for x in re.findall(r'^\s*- \[[ xX]\] Q(\d+):', text, re.M)] or [0]) + 1
            today = datetime.date.today().isoformat()
            also[qp] = (text if not text or text.endswith('\n') else text + '\n') + f'- [ ] Q{n}: {UNVERIFIED_Q} (finalize, {today})\n'
    return write(root, item_abs, 'finalize', verdict, by='agent:finalize', why=why, outputs=outputs, extra=files, also=also,
                 started=started)


def accept_unverified(root, item_abs, s):
    """An unverified finalize whose question you answered `→ accept`: record a manual pass."""
    prev = st.parse_fm(st.read(os.path.join(item_abs, 'phases', 'finalize.md')))
    text = st.read(os.path.join(item_abs, 'questions.md'))
    q = finalize_q(text)
    if prev.get('exit') != 'unverified' or not q or q[1] or not re.match(r'(?i)accept\b', q[2]):
        return None
    if q[0] in st.board_answers(text or ''):    # ADR-0005: a board answer never settles a human gate
        return None
    if st.elsewhere(root, s, item_abs):
        return None
    return write(root, item_abs, 'finalize', 'pass', by='human', outputs=dict(
        verdict='unverified', report=prev.get('report') or '', manual='true', question=q[0]),
        extra=[os.path.join(item_abs, 'questions.md')])   # your answer goes in with the record


def human(root, item_abs):
    cfg = st.load_config(root)
    s = st.reconcile(root, item_abs, cfg)
    if s.get('phase') == 'finalize' and item_type(item_abs) != 'legacy':
        rec = accept_unverified(root, item_abs, s)
        return rec or dict(recorded=None, phase='finalize', state=s.get('state'))
    if s.get('state') != 'waiting-on-human' or s.get('phase') != 'intake':
        return dict(recorded=None, phase=s.get('phase'), state=s.get('state'))
    far = st.elsewhere(root, s, item_abs)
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


# ----------------------------------------------------------------------------- lead mode (ADR-0006)
class Refused(st.Error):
    """A refusal with one error per reason."""
    def __init__(self, errors):
        super().__init__('; '.join(errors))
        self.errors = list(errors)


def lead_of(root, item_abs, cfg=None):
    cfg = cfg or st.load_config(root)
    typ = st.parse_fm(st.read(os.path.join(item_abs, 'README.md'))).get('type') or st.INTERNAL
    if typ not in st.FLOWS:
        raise st.Error(f'unknown type {typ!r}')
    return typ, st.lead_status(root, item_abs, cfg, typ, st.load_item(root, item_abs)['records'])


def lead_check(root, item_abs):
    _, lead = lead_of(root, item_abs)
    return lead, 0 if lead['on'] else 1


def on_lane_branch(root):
    return st.current_branch(root).startswith('speclane/')


def approve_lead(root, item_abs, ids):
    """approve --lead: guarded and all-or-nothing (plan Decision 10)."""
    cfg = st.load_config(root)
    slug = os.path.basename(item_abs)
    typ, lead = lead_of(root, item_abs, cfg)
    if 'approve' not in lead['leadable']:
        raise st.Error(f"approve isn't leadable for {typ}: approvals stay yours")
    if not lead['on']:
        raise st.Error(f'lead mode is off: {lead["why"]}')
    if on_lane_branch(root):
        raise st.Error(f'on lane branch {st.current_branch(root)}: run this from the session worktree')
    if not ids:
        raise st.Error('name the specs to approve: approve --lead <item> SPEC-NNN...')
    files = st.spec_files(item_abs)
    errors = []
    for sid in ids:
        if sid not in files:
            errors.append(f'{sid}: no such spec in {slug}')
            continue
        status = st.parse_fm(st.read(files[sid])).get('status')
        if status != 'draft':
            errors.append(f'{sid} is not a draft (status: {status})')
    if errors:
        raise Refused(errors)
    s = st.reconcile(root, item_abs, cfg)
    if s.get('state') == 'error':
        raise st.Error(f'{slug} is in error ({s.get("why")}: {"; ".join(s.get("errors") or [])}), not approve (active)')
    reasons = st.lead_approvable(root, item_abs, lead, s.get('specs') or {})
    errors = [f'{sid}: {reasons.get(sid) or "not a draft"}' for sid in ids if sid not in reasons or reasons[sid]]
    if errors:
        raise Refused(errors)
    if (s.get('phase'), s.get('state')) != ('approve', 'active'):
        raise st.Error(f'{slug} is at {s.get("phase")} ({s.get("state")}: {s.get("why")}), not approve (active)')
    far = st.elsewhere(root, s, item_abs)
    if far:
        raise st.Error(f'{slug} has got further on branch {far["branch"]}: approve it there')
    writes = {}
    for sid in ids:
        text = st.read(files[sid])
        m = re.match(r'^\ufeff?---[ \t]*\n(.*?\n)---[ \t]*(\n|$)', text, re.S)
        fm_end = m.end(1) if m else 0
        head = re.sub(r'^approved_by:[^\n]*\n', '', text[:fm_end], flags=re.M)  # a stale line left from an earlier approval
        new, n = re.subn(r'^(status:[ \t]*)draft([^\n]*\n)', r'\1approved\2approved_by: lead\n', head, count=1, flags=re.M)
        if n != 1:
            raise st.Error(f'{sid}: no `status: draft` line in its frontmatter')
        writes[files[sid]] = new + text[fm_end:]
    extra = []
    for rel in ('README.md', os.path.join('context', 'PLAN.md'), st.HANDOFF):
        p = os.path.join(item_abs, rel)
        if os.path.isfile(p) and git(root, 'status', '--porcelain', '--', os.path.relpath(p, root)).strip():
            extra.append(p)
    sha = commit_writes(root, writes, extra, f'chore(items): {slug} approve (lead) {", ".join(ids)}')
    return dict(approved=list(ids), by='lead', commit=sha)


COMMANDS = ('write', 'human', 'redo', 'finalize', 'lead-check', 'approve', 'handoff-record', 'decision', 'decisions',
            'defer', 'undefer')
VALUE_FLAGS = {'write': ('--by', '--why', '--started'),
               'finalize': ('--verdict', '--report', '--with', '--why', '--advisory', '--started'),
               'handoff-record': ('--json', '--started'), 'decision': ('--tier', '--adr', '--text'),
               'defer': ('--by', '--reason'), 'undefer': ('--by',)}
BOOL_FLAGS = {'write': ('--fail',), 'finalize': ('--check',), 'approve': ('--lead',)}


def parse(cmd, args):
    """-> (positionals, {flag: value or True}, [--with values]). Flags may come before or after the item."""
    pos, flags, with_, rest = [], {}, [], list(args)
    while rest:
        a = rest.pop(0)
        if a in VALUE_FLAGS.get(cmd, ()):
            if not rest:
                raise st.Error(f'{a} needs a value')
            v = rest.pop(0)
            if a == '--with':
                with_.append(v)
            else:
                flags[a] = v
        elif a in BOOL_FLAGS.get(cmd, ()):
            flags[a] = True
        elif a.startswith('--'):
            raise st.Error(f'unexpected argument {a!r}')
        else:
            pos.append(a)
    return pos, flags, with_


def cell(v):
    """One table cell: one line, no column breaks."""
    return re.sub(r'[\r\n\x85\u2028\u2029]+', ' ', str(v if v is not None else '')).replace('|', '\\|').strip()


def parse_handoff_json(text):
    """The agent's {summary, findings[], clean[]}: the whole file, else its last fenced json block. None if neither."""
    cands = [text] + list(reversed(re.findall(r'```json[ \t]*\n(.*?)\n```', text or '', re.S)))
    for c in cands:
        try:
            data = json.loads(c)
        except (ValueError, TypeError):
            continue
        if (isinstance(data, dict) and isinstance(data.get('findings', []), list) and isinstance(data.get('clean', []), list)
                and all(isinstance(f, dict) for f in data.get('findings', []))):
            return data
    return None


def handoff_round(root, item_abs):
    """handoff-record commits since the item's last approve --lead commit (or since the first), plus one."""
    slug = os.path.basename(item_abs)
    subjects = git(root, 'log', '--format=%s', '--', os.path.relpath(item_abs, root)).splitlines()
    n = 0
    for s in subjects:
        if s.startswith(f'chore(items): {slug} approve (lead) '):
            break
        if re.match(rf'^chore\(items\): {re.escape(slug)} handoff-check round \d+$', s):
            n += 1
    return n + 1


def handoff_record(root, item_abs, json_file, started=None):
    """Write and commit reports/handoff-check.md with every draft (plan Decision 9)."""
    slug = os.path.basename(item_abs)
    cfg = st.load_config(root)
    _, lead = lead_of(root, item_abs, cfg)
    if not lead['on']:
        raise st.Error(f'lead mode is off: {lead["why"]} (in lead mode only; otherwise init writes the report)')
    if on_lane_branch(root):
        raise st.Error(f'on lane branch {st.current_branch(root)}: run this from the session worktree')
    far = st.elsewhere(root, st.reconcile(root, item_abs, cfg), item_abs)
    if far:
        raise st.Error(f'{slug} has got further on branch {far["branch"]}: run this there')
    raw = st.read(json_file)
    if raw is None:
        raise st.Error(f'--json {json_file}: cannot read it')
    drafts = {sid: p for sid, p in st.spec_files(item_abs).items() if st.parse_fm(st.read(p)).get('status') == 'draft'}
    checked = ', '.join(f'{sid}={git(root, "hash-object", "--no-filters", p).strip()}' for sid, p in sorted(drafts.items()))
    n = handoff_round(root, item_abs)
    data = parse_handoff_json(raw)
    today = datetime.date.today().isoformat()
    lines = [f'# Hand-off check: {slug}', '', f'**Date**: {today} · **Agent**: speclane:handoff-check',
             f'**Round**: {n}', f'**Checked**: {checked}']
    if data is None:
        lines += ['**Summary**: the agent returned no parsable JSON block; its raw output is below. No spec is approvable.',
                  '', '## Unparsed output', '']
        lines += ['    ' + l for l in raw.splitlines()]
    else:
        lines += [f'**Summary**: {cell(data.get("summary"))}']
        for name, sev in (('Blockers', 'blocker'), ('Warnings', 'warning'), ('Notes', 'note')):
            rows = [f for f in data.get('findings') or [] if str(f.get('severity', '')).lower() == sev]
            if rows:
                lines += ['', f'## {name}', '| Spec | Check | Detail | Ref |', '|------|-------|--------|-----|']
                lines += [f'| {cell(f.get("spec"))} | {cell(f.get("check"))} | {cell(f.get("detail"))} | {cell(f.get("ref"))} |'
                          for f in rows]
        clean = [cell(c) for c in data.get('clean') or []]
        lines += ['', f'**Clean**: {", ".join(clean)}']
    report = os.path.join(item_abs, st.HANDOFF)
    sha = commit_writes(root, {report: '\n'.join(lines) + '\n'}, list(drafts.values()),
                        with_started(f'chore(items): {slug} handoff-check round {n}', started))
    return dict(report=os.path.relpath(report, root), round=n, parsed=data is not None,
                checked=sorted(drafts), commit=sha)


TIERS = ('fits', 'extends', 'ask')
DECISIONS = 'decisions.md'


def one_line(text):
    """ADR-0005 decision 5's sanitising: line breaks become spaces; a leading `- [` can't start a checkbox."""
    text = re.sub(r'[\n\r\x85\u2028\u2029]', ' ', str(text or '')).strip()
    return '\\' + text if text.startswith('- [') else text


def decision(root, item_abs, tier, adr, text):
    slug = os.path.basename(item_abs)
    if tier not in TIERS:
        raise st.Error(f'--tier must be one of {", ".join(TIERS)}')
    if not adr or not (adr == 'none' or st.ADR_ID.match(adr)):
        raise st.Error('--adr must be ADR-NNNN or none')
    text = one_line(text)
    if not text:
        raise st.Error('--text is required')
    if on_lane_branch(root):
        raise st.Error(f'on lane branch {st.current_branch(root)}: run this from the session worktree')
    adr_path = None
    if adr != 'none':
        res, bad = st.resolve_entries(root, item_abs, adr)
        if bad or not res:
            raise st.Error(f'--adr {adr}: no such ADR in the item\'s docs/ or the repo\'s docs/adr/')
        adr_path = res[0]['path']
    if tier == 'ask':
        status = st.adr_status(adr_path) if adr_path else None
        if adr_path and status is None:
            raise st.Error(f'--tier ask needs a Proposed ADR for you to accept or reject; {adr} has no '
                           f'`- **Status:**` header line')
        if status != 'Proposed':
            raise st.Error(f'--tier ask needs a Proposed ADR for you to accept or reject; {adr} is {status or "none"}')
    far = st.elsewhere(root, st.reconcile(root, item_abs, st.load_config(root)), item_abs)
    if far:
        raise st.Error(f'{slug} has got further on branch {far["branch"]}: log the decision there')
    today = datetime.date.today().isoformat()
    mark = '[yours] ' if tier == 'ask' else '[review] ' if tier == 'extends' or adr == 'none' else ''
    entry = f'- {today} · {tier} · {adr} · {mark}{text}'
    dp = os.path.join(item_abs, DECISIONS)
    old = st.read(dp)
    old = '# Decisions\n\n' if not old else old if old.endswith('\n') else old + '\n'
    writes, extra = {dp: old + entry + '\n'}, []
    if tier == 'ask':
        qp = os.path.join(item_abs, 'questions.md')
        q = st.read(qp) or ''
        n = max([int(x) for x in re.findall(r'^\s*- \[[ xX]\] Q(\d+):', q, re.M)] or [0]) + 1
        q = q if not q or q.endswith('\n') else q + '\n'
        writes[qp] = q + f'- [ ] Q{n}: accept or reject Proposed {adr} ({text}) (decision, {today})\n'
        extra.append(adr_path)
    sha = commit_writes(root, writes, extra, f'chore(items): {slug} decision {tier} {adr}')
    return dict(logged=entry, tier=tier, commit=sha)


# ----------------------------------------------------------------------------- defer / undefer (plan Decision 18)
DEFERRABLE = ('draft', 'approved')


def readme_status(item_abs, sid, status):
    """The README `## Specifications` row of one spec with its Status cell set. -> new README text, or None."""
    p = os.path.join(item_abs, 'README.md')
    t = st.read(p) or ''
    sec = re.search(r'^## Specifications[ \t]*\n(.*?)(?=^## |\Z)', t, re.M | re.S)
    if not sec:
        return None

    def row(m):
        cells = m.group(0).split('|')
        ids = re.findall(r'SPEC-\d+', cells[1]) if len(cells) > 1 else []
        if len(cells) < 4 or not ids or ids[0] != sid:
            return m.group(0)
        cells[-2] = f' {status} '
        return '|'.join(cells)
    body = re.sub(r'^\|.*\|[ \t]*$', row, sec.group(1), flags=re.M)
    return None if body == sec.group(1) else t[:sec.start(1)] + body + t[sec.end(1):]


def _spec_fm(text, sid):
    m = re.match(r'^\ufeff?---[ \t]*\n(.*?\n)---[ \t]*(\n|$)', text, re.S)
    if not m:
        raise st.Error(f'{sid}: no frontmatter')
    return m.end(1)


def _defer_common(root, item_abs, sid, by):
    if by != 'human':
        raise st.Error('only you defer or undefer a spec: pass --by human (the lead never runs this)')
    if not sid or not re.match(r'^SPEC-\d+$', sid):
        raise st.Error('name one spec: SPEC-NNN')
    files = st.spec_files(item_abs)
    if sid not in files:
        raise st.Error(f'{sid}: no such spec in {os.path.basename(item_abs)}')
    return files[sid]


def defer(root, item_abs, sid, by, reason):
    slug = os.path.basename(item_abs)
    reason = re.sub(r'[\n\r\x85\u2028\u2029]+', ' ', str(reason or '')).strip()
    if not reason:
        raise st.Error('--reason is required: say why the spec is parked')
    path = _defer_common(root, item_abs, sid, by)
    text = st.read(path)
    status = st.parse_fm(text).get('status')
    if status not in DEFERRABLE:
        raise st.Error(f'{sid} is {status}: only a draft or approved spec can be deferred')
    typ = item_type(item_abs)
    if typ in st.TYPES and st.TYPES[typ].get('specShape'):
        raise st.Error(f'{typ} items have a fixed spec shape: a spec of one can\'t be deferred')
    want = f'{slug}/{sid}'
    log = git(root, 'log', 'HEAD', '--branches', '--remotes', '--format=%H%x09%(trailers:key=Spec,valueonly)')
    if any(line.split('\t')[-1].strip() == want for line in log.splitlines()):
        raise st.Error(f'{sid} has a `Spec: {want}` trailer commit: its code landed, so it can\'t be deferred')
    lanes = git(root, 'for-each-ref', '--format=%(refname:short)', f'refs/heads/speclane/{slug}/').split()
    if lanes:
        raise st.Error(f'lane branch {", ".join(lanes)} exists: merge or prune it before deferring a spec')
    far = st.elsewhere(root, st.reconcile(root, item_abs, st.load_config(root)), item_abs)
    if far:
        raise st.Error(f'{slug} has got further on branch {far["branch"]}: defer it there')
    end = _spec_fm(text, sid)
    head = re.sub(r'^approved_by:[^\n]*\n', '', text[:end], flags=re.M)
    head, n = re.subn(r'^(status:[ \t]*)[^\s#]+([^\n]*\n)', lambda m: f'{m.group(1)}deferred{m.group(2)}deferred_reason: {quote(reason)}\n',
                      head, count=1, flags=re.M)
    if n != 1:
        raise st.Error(f'{sid}: no status: line in its frontmatter')
    writes = {path: head + text[end:]}
    rd = readme_status(item_abs, sid, 'deferred')
    if rd is not None:
        writes[os.path.join(item_abs, 'README.md')] = rd
    sha = commit_writes(root, writes, [], f'chore(items): {slug} defer {sid}')
    return dict(deferred=sid, reason=reason, commit=sha)


def undefer(root, item_abs, sid, by):
    slug = os.path.basename(item_abs)
    path = _defer_common(root, item_abs, sid, by)
    text = st.read(path)
    status = st.parse_fm(text).get('status')
    if status != 'deferred':
        raise st.Error(f'{sid} is {status}, not deferred')
    it = st.load_item(root, item_abs)
    typ = st.parse_fm(st.read(os.path.join(item_abs, 'README.md'))).get('type') or st.INTERNAL
    rules = (st.TYPES.get(typ) or {}).get('rules', [])          # legacy items: today's validation report counts as the pass
    if (it['records'].get('finalize') or {}).get('exit') == 'pass' or any(st.TYPE_RULES[r]('finalize', it) for r in rules):
        raise st.Error(f'{slug} has passed finalize: {sid} can\'t be undeferred; put the work in a new spec or item')
    end = _spec_fm(text, sid)
    head = re.sub(r'^deferred_reason:[^\n]*\n', '', text[:end], flags=re.M)
    head, n = re.subn(r'^(status:[ \t]*)deferred([^\n]*\n)', r'\1draft\2', head, count=1, flags=re.M)
    if n != 1:
        raise st.Error(f'{sid}: no `status: deferred` line in its frontmatter')
    writes = {path: head + text[end:]}
    rd = readme_status(item_abs, sid, 'draft')
    if rd is not None:
        writes[os.path.join(item_abs, 'README.md')] = rd
    sha = commit_writes(root, writes, [], f'chore(items): {slug} undefer {sid}')
    return dict(undeferred=sid, status='draft', commit=sha)


def decisions(item_abs):
    text = st.read(os.path.join(item_abs, DECISIONS)) or ''
    entries = [l for l in text.splitlines() if l.startswith('- ')]
    return '\n'.join(['### Decisions made', ''] + (entries or ['- none']))


def main(argv):
    if not argv or argv[0] not in COMMANDS or argv[0] in ('-h', '--help'):
        print(__doc__.strip(), file=sys.stderr)
        return 1
    cmd = argv[0]
    code = 0
    try:
        pos, flags, with_ = parse(cmd, argv[1:])
        if '--started' in flags:                # checked before anything is read, written or committed
            flags['--started'] = check_started(flags['--started'])
        if not pos:
            raise st.Error(f'usage: {cmd} <item-dir> ... (see --help)')
        root = st.repo_root()
        item_abs = resolve(root, pos[0])
        if cmd == 'human':
            res = human(root, item_abs)
        elif cmd == 'finalize':
            if len(pos) != 1:
                raise st.Error(f'unexpected argument {pos[1]!r}')
            kw = {k[2:]: v for k, v in flags.items()}
            res = finalize(root, item_abs, with_=with_, **kw)
        elif cmd == 'redo':
            if len(pos) != 2:
                raise st.Error('usage: redo <item-dir> <phase>')
            res = redo(root, item_abs, pos[1])
        elif cmd == 'lead-check':
            if len(pos) != 1:
                raise st.Error('usage: lead-check <item-dir>')
            res, code = lead_check(root, item_abs)
        elif cmd == 'decision':
            if len(pos) != 1:
                raise st.Error('usage: decision <item-dir> --tier fits|extends|ask --adr ADR-NNNN|none --text TEXT')
            res = decision(root, item_abs, flags.get('--tier'), flags.get('--adr'), flags.get('--text'))
        elif cmd == 'decisions':
            if len(pos) != 1:
                raise st.Error('usage: decisions <item-dir>')
            print(decisions(item_abs))
            return 0
        elif cmd == 'handoff-record':
            if len(pos) != 1 or '--json' not in flags:
                raise st.Error('usage: handoff-record <item-dir> --json FILE [--started N]')
            res = handoff_record(root, item_abs, flags['--json'], flags.get('--started'))
        elif cmd in ('defer', 'undefer'):
            if len(pos) != 2:
                raise st.Error(f'usage: {cmd} <item-dir> <SPEC-NNN> --by human' + (' --reason TEXT' if cmd == 'defer' else ''))
            if cmd == 'defer':
                res = defer(root, item_abs, pos[1], flags.get('--by'), flags.get('--reason'))
            else:
                res = undefer(root, item_abs, pos[1], flags.get('--by'))
        elif cmd == 'approve':
            if not flags.get('--lead'):
                raise st.Error('you approve by hand: set status: approved in each spec you accept '
                               '(approve --lead is the lead\'s command)')
            res = approve_lead(root, item_abs, pos[1:])
        else:
            if len(pos) < 2:
                raise st.Error('usage: write <item-dir> <phase> [--fail] [--by WHO] [--why TEXT] [--started N] [key=value ...]')
            outputs = {}
            for a in pos[2:]:
                if '=' not in a:
                    raise st.Error(f'unexpected argument {a!r}')
                k, v = a.split('=', 1)
                outputs[k] = v
            res = write(root, item_abs, pos[1], 'fail' if flags.get('--fail') else 'pass',
                        flags.get('--by', 'agent'), flags.get('--why'), outputs, started=flags.get('--started'))
        print(json.dumps(res, indent=1))
        return code
    except Refused as e:
        print(json.dumps(dict(errors=e.errors), indent=1))
        return 1
    except st.Error as e:
        print(json.dumps(dict(errors=[str(e)]), indent=1))
        return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
