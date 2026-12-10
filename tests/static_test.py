"""Static checks over the plugin's shipped files: no leftovers from the source project, frontmatter rules, references resolve."""
import json
import os
import re
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SHIPPED = [os.path.join(d, f) for top in ('skills', 'agents', 'workflows', 'scripts') for d, _, fs in os.walk(os.path.join(ROOT, top)) for f in fs]
# Source-project and stack-specific terms that must not survive in the shipped plugin (examples/ and docs/ may name a stack)
BANNED = [r'\bfvm\b', r'\bdart\b', r'flutter', r'freezed', r'build_runner', r'lib/features', r'\bVOs?\b',
          r'spec-converge', r'spec-handoff-check', r'/spec-execute', r'/spec-init', r'/work-finalize', r'/create-plan',
          r'_shared/', r'PLATFORM_CONTEXT', r'AGENT_NORMALIZATION', r'AGENT_PROMPTS', r'Cupertino',
          r'code-quality-reviewer', r'architecture-specialist', r'verify-implementation', r'\.claude/skills/', r'\.claude/workflows/']


def frontmatter(p):
    t = open(p).read()
    m = re.match(r'---\n(.*?)\n---\n', t, re.S)
    return m.group(1) if m else ''


class Static(unittest.TestCase):
    def test_no_source_project_specifics(self):
        hits = []
        for p in SHIPPED:
            for i, line in enumerate(open(p).read().splitlines(), 1):
                for b in BANNED:
                    if re.search(b, line):
                        hits.append(f'{os.path.relpath(p, ROOT)}:{i}: {b}')
        self.assertEqual(hits, [])

    def test_skill_frontmatter(self):
        names = {}
        for s in os.listdir(os.path.join(ROOT, 'skills')):
            fm = frontmatter(os.path.join(ROOT, 'skills', s, 'SKILL.md'))
            self.assertNotRegex(fm, r'(?m)^skills:', s)
            self.assertNotRegex(fm, r'(?m)^permissionMode:', s)
            self.assertNotRegex(fm, r'mcp__', s)
            names[s] = re.search(r'(?m)^name: (.*)$', fm).group(1)
        self.assertEqual(names, {s: s for s in names})
        self.assertEqual(sorted(names), ['execute', 'finalize', 'init', 'next', 'plan', 'review-plan', 'status'])
        self.assertRegex(frontmatter(os.path.join(ROOT, 'skills/init/SKILL.md')), r'(?m)^disable-model-invocation: true$')
        # /speclane:next invokes these through the Skill tool, so the model must be allowed to.
        for s in ('execute', 'finalize'):
            self.assertNotRegex(frontmatter(os.path.join(ROOT, 'skills', s, 'SKILL.md')), r'(?m)^disable-model-invocation: true$', s)
        self.assertRegex(frontmatter(os.path.join(ROOT, 'skills/next/SKILL.md')), r'(?m)^  - Skill$')

    def test_agents_pinned(self):
        for a in ('converge', 'handoff-check', 'suite'):
            fm = frontmatter(os.path.join(ROOT, 'agents', f'{a}.md'))
            self.assertRegex(fm, rf'(?m)^name: {a}$')
            self.assertRegex(fm, r'(?m)^model: claude-opus-4-6$')
            self.assertNotRegex(fm, r'(?m)^permissionMode:')
            self.assertIn('generator/verifier split', open(os.path.join(ROOT, 'agents', f'{a}.md')).read())
        self.assertNotRegex(frontmatter(os.path.join(ROOT, 'agents/handoff-check.md')), r'(?m)^tools:.*\b(Edit|Write|Bash)\b')
        # The shared-suite runner only runs commands; graders read its logs, and the shell writes the exit marker.
        self.assertRegex(frontmatter(os.path.join(ROOT, 'agents/suite.md')), r'(?m)^tools: Bash$')
        for a in ('suite', 'converge'):
            self.assertIn('SPECLANE_EXIT=', open(os.path.join(ROOT, 'agents', f'{a}.md')).read(), a)

    def test_dispatch_names(self):
        allt = '\n'.join(open(p).read() for p in SHIPPED)
        self.assertEqual(set(re.findall(r"Workflow\(\{ name: '([^']+)'", allt)), {'speclane:execute-lanes', 'speclane:finalize-agents', 'speclane:review-plan-agents'})
        self.assertEqual(set(re.findall(r"subagent_type: \"(speclane:[^\"]+)\"", allt)), {'speclane:handoff-check'})
        self.assertIn("agentType: 'speclane:converge'", open(os.path.join(ROOT, 'workflows/execute.js')).read())
        self.assertIn("agentType: 'speclane:suite'", open(os.path.join(ROOT, 'workflows/execute.js')).read())
        for f, n in (('execute.js', 'execute-lanes'), ('finalize.js', 'finalize-agents'), ('review-plan.js', 'review-plan-agents')):
            self.assertRegex(open(os.path.join(ROOT, 'workflows', f)).read(), rf"(?m)^  name: '{n}',$")
        # A plugin workflow is also a slash command (/speclane:<meta.name>) and shadows a skill of the same name.
        skills = set(os.listdir(os.path.join(ROOT, 'skills')))
        for f in os.listdir(os.path.join(ROOT, 'workflows')):
            n = re.search(r"(?m)^  name: '([^']+)',$", open(os.path.join(ROOT, 'workflows', f)).read()).group(1)
            self.assertNotIn(n, skills, f'workflow {f} collides with skill {n}')

    def test_skill_dir_references_exist(self):
        for s in os.listdir(os.path.join(ROOT, 'skills')):
            t = open(os.path.join(ROOT, 'skills', s, 'SKILL.md')).read()
            for ref in re.findall(r'\$\{CLAUDE_SKILL_DIR\}/([\w.-]+)', t):
                self.assertTrue(os.path.exists(os.path.join(ROOT, 'skills', s, ref.rstrip('.'))), f'{s}: {ref}')
            for ref in re.findall(r'\$\{CLAUDE_PLUGIN_ROOT\}/([\w./-]+?)[`)\s]', t):
                self.assertTrue(os.path.exists(os.path.join(ROOT, ref.rstrip('/'))), f'{s}: {ref}')

    def test_v5_invariants_kept(self):
        js = open(os.path.join(ROOT, 'workflows/execute.js')).read()
        md = open(os.path.join(ROOT, 'skills/execute/SKILL.md')).read()
        self.assertIn('const MAX_ROUNDS = 3', js)
        self.assertIn("git commit --only -F <msgfile> -- <every new, modified, deleted, old and new path>", md)
        self.assertIn("'--format=%H%x09%(trailers:key=Spec,valueonly)'", md)
        self.assertIn('def sync_readme(item, status)', md)
        self.assertEqual(md.count('def sync_readme'), 2)
        self.assertIn('--no-ff', open(os.path.join(ROOT, 'docs/runbook.md')).read())

    def test_execute_wave_loop(self):
        # parallel-lanes SPEC-007: the skill's wave loop, merge gating and stop handling.
        md = open(os.path.join(ROOT, 'skills/execute/SKILL.md')).read()
        sec4 = re.search(r'(?ms)^### §4 Build input and run\n(.*?)(?=^## )', md).group(1)
        loop = re.search(r'(?ms)^#### Wave loop.*', sec4).group(0)
        steps = dict(re.findall(r'(?ms)^(\d)\. \*\*[^*]+\*\*:?(.*?)(?=^\d\. \*\*|\Z)', loop))
        want = {'1': ['lane baseline'], '2': ['`unmerged`', 'lane merge', '§8', 'lane baseline'], '3': ['`waves`'], '4': ['lane create X', 'setup-failed'],
                '5': ["mode: 'wave'", '`workspace`'], '6': ['lane compare', 'lane merge X', 'lane remove X', '`commands.test` then `commands.analyze`'],
                '7': ['§6 and §8', '`--merged', '--stopped X:<result>'], '8': ['§7 bookkeeping commit'], '9': ['no later wave', "didn't finish", 'go back to step 3']}
        for n, keys in want.items():
            for k in keys:
                self.assertIn(k, steps.get(n, ''), f'wave loop step {n}')
        self.assertIn('keeps the lane\'s worktree and branch', loop)
        self.assertIn('only after a real merge commit, never after a fast-forward', loop)
        self.assertIn('`git revert -m 1 <merge sha>`', loop)
        self.assertIn('do not run it', loop)
        self.assertIn('never pass `resumeFromRunId`', loop)
        self.assertNotRegex(re.sub(r'never pass `resumeFromRunId`', '', md), r'resumeFromRunId')
        sec7 = re.search(r'(?ms)^## §7 .*?(?=^## §8)', md).group(0)
        self.assertIn('**Kept workspaces**', sec7)
        self.assertIn('remove {X} --force', sec7)
        self.assertIn('git revert -m 1 {merge sha}', sec7)
        sec8 = re.search(r'(?ms)^## §8 .*?(?=^## §9)', md).group(0)
        self.assertIn('[--merged A,B] [--stopped <lane>:<result>]...', sec8)
        self.assertNotIn('one at a time through', frontmatter(os.path.join(ROOT, 'skills/execute/SKILL.md')))

    def test_pipeline_view_wiring(self):
        # item-pipeline-view SPEC-006: run marker, pipelineHeader, Started: trailers, runbook.
        md = open(os.path.join(ROOT, 'skills/execute/SKILL.md')).read()
        sec4 = re.search(r'(?ms)^### §4 Build input and run\n(.*?)(?=^## )', md).group(1)
        serial, loop = sec4.split('#### Wave loop', 1)
        self.assertIn('speclane-run/{item}.json', serial)
        self.assertIn('"started": %s, "lanes": [%s]', serial)
        self.assertIn('date +%s', serial)
        self.assertIn('item_status.py" "{item}" --pipeline-header', serial)
        self.assertLess(serial.index('**run start**'), serial.index("Workflow({ name: 'speclane:execute-lanes'"))
        self.assertIn('plus `pipelineHeader`', serial)
        self.assertIn('Leave `pipelineHeader` out when', serial)
        step5 = re.search(r'(?ms)^5\. \*\*Run\*\*:(.*?)(?=^6\. )', loop).group(1)
        self.assertLess(step5.index('**run start**'), step5.index("Workflow({ name: 'speclane:execute-lanes'"))
        self.assertIn('pipelineHeader: HEADER', step5)
        self.assertIn('Leave `pipelineHeader` out when `HEADER` is empty', step5)
        sec7 = re.search(r'(?ms)^## §7 .*?(?=^## §8)', md).group(0)
        self.assertIn('git commit --only -m "chore(specs): {item} status" -m "Started: {START}" -- "{workDir}/items/{item}"', sec7)
        self.assertIn('rm -f "${TMPDIR:-/tmp}/speclane-run/{item}.json"', sec7)
        self.assertIn('When no commit was made (nothing staged), keep the marker', sec7)
        fin = open(os.path.join(ROOT, 'skills/finalize/SKILL.md')).read()
        self.assertRegex(fin, r'item_records\.py" finalize "\{workDir\}/items/\{item\}" \\\n(?:.*\n){1,3}?\s*--started \{started\}')
        self.assertLess(fin.index('`date +%s`'), fin.index("Workflow({ name: 'speclane:finalize-agents'"))
        init = open(os.path.join(ROOT, 'skills/init/SKILL.md')).read()
        lead = re.search(r'(?ms)^### Lead mode \(`--lead`\)\n(.*?)(?=^##)', init).group(1)
        self.assertRegex(lead, r'handoff-record "\{workDir\}/items/\{item\}" --json <file> --started <epoch>')
        self.assertIn('just before that round\'s handoff-check `Agent` call', lead)
        rb = open(os.path.join(ROOT, 'docs/runbook.md')).read()
        for k in ('**Timeline and live progress**', 'speclane-run/{item}.json', '**`≈`**', '**`Started: <epoch>`**', '--pipeline-header'):
            self.assertIn(k, rb)

    def test_skill_script_references_exist(self):
        # Skills run plugin scripts through ${CLAUDE_PLUGIN_ROOT}/scripts/<name>; each must ship.
        missing = []
        for p in SHIPPED:
            if p.endswith('.md'):
                for name in re.findall(r'\$\{CLAUDE_PLUGIN_ROOT\}/scripts/([\w.-]+)', open(p).read()):
                    if not os.path.isfile(os.path.join(ROOT, 'scripts', name)):
                        missing.append(f'{os.path.relpath(p, ROOT)}: scripts/{name}')
        self.assertEqual(missing, [])

    def test_schema_flows_match_flows_json(self):
        # ADR-0007 decision 5: the project schema lists exactly the non-internal types of flows.json.
        flows = json.load(open(os.path.join(ROOT, 'flows.json')))
        schema = json.load(open(os.path.join(ROOT, 'schema/speclane.schema.json')))
        types = [t for t, v in flows['types'].items() if not v.get('internal')]
        self.assertEqual(list(schema['properties']['flows']['properties']), types)

    def test_schema_flow_lead_matches_leadable(self):
        # ADR-0006 SPEC-001: `lead` (the flowLead definition) is allowed exactly for the types with `leadable`.
        flows = json.load(open(os.path.join(ROOT, 'flows.json')))
        schema = json.load(open(os.path.join(ROOT, 'schema/speclane.schema.json')))
        props = schema['properties']['flows']['properties']
        uses = {t for t, v in props.items() if v.get('$ref') == '#/$defs/flowLead'}
        self.assertEqual(uses, {t for t, v in flows['types'].items() if v.get('leadable')})
        flow, lead = schema['$defs']['flow'], schema['$defs']['flowLead']
        self.assertEqual({k: v for k, v in lead['properties'].items() if k != 'lead'}, flow['properties'])
        self.assertEqual(lead['properties']['lead']['type'], 'boolean')

    def test_status_skill_is_read_only(self):
        # Plan phase 5: the status view writes nothing in the repo, so its skill may not edit files.
        fm = frontmatter(os.path.join(ROOT, 'skills/status/SKILL.md'))
        tools = re.search(r'(?ms)^allowed-tools:\n((?:  - .*\n?)*)', fm).group(1)
        self.assertEqual(re.findall(r'- (\S+)', tools), ['Read', 'Bash'])
        text = open(os.path.join(ROOT, 'skills/status/SKILL.md')).read()
        self.assertIn('scripts/item_status.py', text)
        # ADR-0005 bridge SPEC-004: the one write is the board outbox under the git dir, never the repo.
        self.assertIn('scripts/outbox.py" snapshot', text)
        self.assertIn('makes no network call', text)
        self.assertNotRegex(fm, r'(?m)^description: .*Read-only\.$')
        self.assertIn('changes nothing in the repo or git state', fm.lower())

    def test_next_snapshot_steps(self):
        # ADR-0005 bridge SPEC-004: snapshots at the end of §1 and in §4, both non-fatal.
        text = open(os.path.join(ROOT, 'skills/next/SKILL.md')).read()
        for name in ('§1 Inbox', '§4 Report'):
            sec = re.search(r'(?ms)^## ' + re.escape(name) + r'.*?\n(.*?)(?=^## §|\Z)', text).group(1)
            self.assertIn('outbox.py" snapshot', sec, name)
            self.assertIn('non-fatal', sec, name)
        sec1 = re.search(r'(?ms)^## §1 Inbox.*?\n(.*?)(?=^## §)', text).group(1)
        self.assertNotIn('the inbox changes nothing.', sec1)
    def test_finalize_records_and_init_accepts_an_existing_item(self):
        # Plan phase 3b. Tripwires only: the live check is the real test of these skills.
        fin = open(os.path.join(ROOT, 'skills/finalize/SKILL.md')).read()
        self.assertIn('item_records.py" finalize "{workDir}/items/{item}" --check', fin)
        self.assertIn('--verdict {pass|fail|unverified}', fin)
        self.assertRegex(fin, r'(?m)^\*\*Verdict\*\*: ')
        self.assertIn('**advisory**', fin)
        init = open(os.path.join(ROOT, 'skills/init/SKILL.md')).read()
        self.assertIn('### Existing item', init)
        self.assertIn('byte for byte', init)
        self.assertIn('never by rewriting the file with `Write`', init)

    def test_init_lead_mode(self):
        # ADR-0006 SPEC-008: init's guarded `{item} --lead` mode.
        fm = frontmatter(os.path.join(ROOT, 'skills/init/SKILL.md'))
        self.assertRegex(fm, r'(?m)^disable-model-invocation: true$')
        self.assertRegex(fm, r'(?m)^user-invocable: true$')
        init = open(os.path.join(ROOT, 'skills/init/SKILL.md')).read()
        sec = re.search(r'(?ms)^### Lead mode \(`--lead`\)\n(.*?)(?=^##)', init).group(1)
        first = sec.index('item_records.py" lead-check')
        self.assertLess(first, min(sec.index(w) for w in ('`Write`', '`Edit`')))
        self.assertNotRegex(sec[:first], r'\b(Write|Edit)\b')
        self.assertIn('the accepted plan', sec)
        self.assertIn('handoff-record', sec)
        self.assertIn('`**Checked**:`', sec)
        self.assertIn('three rounds', sec)
        self.assertIn('Never write `reports/handoff-check.md` with `Write` or `Edit`', sec)
        self.assertRegex(sec, r'never changes a spec it approved[^\n]*--tier ask')
        self.assertRegex(sec, r'when `approve` is in lead-check\'s `leadable`, run [^\n]*approve --lead')
        self.assertIn('Otherwise stop at drafts', sec)
        for typ in ('feature', 'refactor', 'bug', 'chore', 'spike'):
            self.assertNotIn(typ, sec.lower(), typ)
        self.assertIn('Never write `accepted_by`, `approved_by`, or any file under `phases/` yourself.', sec)
        status = re.search(r'(?m)^status:.*$', open(os.path.join(ROOT, 'skills/init/spec-template.md')).read()).group(0)
        self.assertIn('approved_by: lead', status)
        self.assertIn('no key = you', status)

    def test_next_lead_path(self):
        # ADR-0006 SPEC-009: /speclane:next follows init --lead and approves through approve --lead.
        fm = frontmatter(os.path.join(ROOT, 'skills/next/SKILL.md'))
        tools = re.findall(r'- (\S+)', re.search(r'(?ms)^allowed-tools:\n((?:  - .*\n?)*)', fm).group(1))
        for tool in ('Write', 'Edit', 'Agent'):
            self.assertIn(tool, tools)
        nxt = open(os.path.join(ROOT, 'skills/next/SKILL.md')).read()
        rules = [l for l in nxt.splitlines() if 'Never write or edit anything under `{workDir}/items/`' in l
                 or 'never run `git add`/`git commit` on item files yourself' in l]
        self.assertEqual(len(rules), 2)
        for rule in rules:
            exc = rule[rule.index('Exception, the lead path'):]
            for k in ('init `--lead`', 'draft spec files under `specs/`', '`## Specifications` and lanes tables',
                      '`context/PLAN.md`', 'never `reports/handoff-check.md`', 'never the README frontmatter'):
                self.assertIn(k, exc)
        spec_row = next(l for l in nxt.splitlines() if l.startswith('| `state: active`, `phase: spec`, `actor: lead`'))
        self.assertLess(spec_row.index('lead-check'), spec_row.index('${CLAUDE_PLUGIN_ROOT}/skills/init/SKILL.md'))
        self.assertIn('`${CLAUDE_SKILL_DIR}` = `${CLAUDE_PLUGIN_ROOT}/skills/init`', spec_row)
        self.assertIn('`$ARGUMENTS` = `{item} --lead`', spec_row)
        approve_row = next(l for l in nxt.splitlines() if l.startswith('| `state: active`, `phase: approve`, `actor: lead`'))
        self.assertIn('approve --lead', approve_row)
        self.assertIn('refusals', approve_row)
        note = re.search(r'(?m)^\*\*Lead spec updates\*\*.*$', nxt).group(0)
        self.assertIn('handoff-record', note)
        self.assertIn('Never edit a draft waiting on you or an approved spec', note)
        self.assertIn('never write `accepted_by`', nxt)
        self.assertIn('item_records.py" decision ', nxt)
        self.assertIn('--tier ask', nxt)
        self.assertIn('item_records.py decisions', nxt)
        later = next(l for l in nxt.splitlines() if l.startswith('| `state: active`, any other phase'))
        self.assertIn('Not built yet', later)
        self.assertIn('`decide` and `review`', later)

    def test_deferred_docs(self):
        # ADR-0006 SPEC-016: deferring is yours; the lead never runs defer or undefer.
        sentence = 'Never run `item_records.py defer` or `undefer`: deferring a spec is yours.'
        nxt = open(os.path.join(ROOT, 'skills/next/SKILL.md')).read()
        self.assertIn(sentence, nxt)
        init = open(os.path.join(ROOT, 'skills/init/SKILL.md')).read()
        sec = re.search(r'(?ms)^### Lead mode \(`--lead`\)\n(.*?)(?=^##)', init).group(1)
        self.assertIn(sentence, sec)
        report = nxt.split('## §4 Report', 1)[1]
        self.assertIn('deferred', report.lower())
        status = re.search(r'(?m)^status:.*$', open(os.path.join(ROOT, 'skills/init/spec-template.md')).read()).group(0)
        self.assertIn('deferred (yours: item_records.py defer', status)
        rb = open(os.path.join(ROOT, 'docs/runbook.md')).read()
        state = re.search(r'(?ms)^## State\n(.*?)(?=^## )', rb).group(1)
        self.assertRegex(state, r'(?m)^- \*\*Statuses\*\*:.*`deferred`')
        sec = re.search(r'(?ms)^###? Deferring a spec\n(.*?)(?=^##? )', rb).group(1)
        for k in ('defer {workDir}/items/{item} SPEC-NNN --by human --reason', 'undefer {workDir}/items/{item} SPEC-NNN --by human',
                  '`draft` or `approved`', 'trailer commit', 'lane branch', '`bug`, `chore`', "Don't defer while `/speclane:execute` runs",
                  'Undefer is refused once finalize passed', '**Execute**', '**`item_state`**', '**Finalize**',
                  'item_records.py defer .claude/work/items/parallel-lanes SPEC-009 --by human --reason "outbox writer not built (ADR-0005)"',
                  '**Rollback**: undefer'):
            self.assertIn(k, sec)
        cl = open(os.path.join(ROOT, 'CHANGELOG.md')).read()
        # The entry shipped in 0.4.0; a later Unreleased section above it must not hide it.
        entry = re.search(r'(?ms)^## 0\.4\.0 \([^)]*\)\n(.*?)(?=^## )', cl).group(1)
        for k in ('`deferred`', 'item_records.py defer', 'item_records.py undefer'):
            self.assertIn(k, entry)

    def test_lead_ask_tier_adr_path(self):
        # adr-0006-followups SPEC-002: the lead writes the Proposed ADR that `decision --tier ask` needs.
        init = open(os.path.join(ROOT, 'skills/init/SKILL.md')).read()
        nxt = open(os.path.join(ROOT, 'skills/next/SKILL.md')).read()
        step4 = re.search(r'(?ms)^4\. \*\*Hands off\*\*(.*?)(?=^5\. )', init).group(1)
        lead = re.search(r'(?ms)^\*\*Lead decisions\*\*(.*?)(?=^\*\*d\. )', nxt).group(1)
        for name, sec in (('init', step4), ('next', lead)):
            for k in ('${CLAUDE_PLUGIN_ROOT}/skills/init/adr-template.md', 'docs/adr/', 'Proposed',
                      "anywhere under the item's `docs/`", 'delete the ADR file you just wrote', 'Never edit an existing ADR',
                      '`Accepted` or `Rejected`'):
                self.assertIn(k, sec, (name, k))
        rules = [l for l in nxt.splitlines() if l.count('Exception, the lead path')]
        self.assertEqual(len(rules), 2)
        for rule in rules:
            self.assertIn('a new Proposed ADR under `docs/adr/`', rule[rule.index('Exception, the lead path'):])
        tpl = open(os.path.join(ROOT, 'skills/init/adr-template.md')).read()
        lines = tpl.splitlines()
        self.assertTrue(lines[0].startswith('# ADR-{NNNN}:'))
        self.assertIn('- **Status:** Proposed', lines)
        self.assertIn('Rejected', tpl)
        self.assertIn('- **Tier:** ask', tpl)
        self.assertNotRegex(tpl, r'ADR-\{NNN\}|ADR-XXX')
        head = tpl.split('\n## ', 1)[0]
        self.assertEqual([l for l in head.splitlines() if l.startswith(('- **Tier:**', '- **Status:**'))],
                         ['- **Status:** Proposed'])

    def test_next_until_finalize(self):
        # ADR-0006 SPEC-010: `--until finalize` loops the item and stops at every gate of yours.
        fm = frontmatter(os.path.join(ROOT, 'skills/next/SKILL.md'))
        self.assertIn('--until finalize', re.search(r'(?m)^argument-hint: (.*)$', fm).group(1))
        nxt = open(os.path.join(ROOT, 'skills/next/SKILL.md')).read()
        sec = re.search(r'(?ms)^### §3e Until finalize \(`--until finalize`\)\n(.*?)(?=^## )', nxt).group(1)
        self.assertRegex(sec, r'item_records\.py" lead-check [^\n]*unless it exits 0, refuse')
        self.assertIn('Any other `--until` value is refused', sec)
        self.assertIn('§3a, §3b, §3b2, the stop checks below, then §3c', sec)   # ADR-0005 bridge SPEC-010
        self.assertIn('regardless of `run`', sec)
        self.assertIn('between §3b and §3c on every pass, including the first', sec)
        self.assertIn('first match wins', sec)
        stops = dict(re.findall(r'(?m)^(\d)\. (.*)$', sec))
        self.assertEqual(sorted(stops), ['1', '2', '3', '4', '5'])
        self.assertIn('`phase: finalize`', stops['1'])
        self.assertIn('/speclane:finalize {item}` yourself', stops['1'])
        for s in ('`waiting-on-human`', '`blocked`', '`error`', '`done`', '`dropped`', '`elsewhere`'):
            self.assertIn(s, stops['2'])
        self.assertIn('`board_answers`', stops['3'])
        self.assertIn('not yet shown', stops['3'])
        self.assertIn('at entry, every one counts as not shown', stops['3'])
        self.assertIn('`answered_by`', stops['3'])
        self.assertIn('`lead.ask_tier_open` is non-empty', stops['4'])
        self.assertIn('--redo decide', stops['4'])
        runbook = open(os.path.join(ROOT, 'docs/runbook.md')).read()
        self.assertIn("you haven't accepted, or one that changed since you accepted it", runbook)
        self.assertIn('No progress', stops['5'])
        self.assertIn('same as after the previous pass', stops['5'])
        self.assertIn('never pushes, opens a PR, merges, or rewrites history', sec)

    def test_next_board_import_and_ship(self):
        # ADR-0005 bridge SPEC-010: §3b2 imports board answers and stops; §1 and §4 ship after the snapshot.
        nxt = open(os.path.join(ROOT, 'skills/next/SKILL.md')).read()
        sec3 = re.search(r'(?ms)^## §3 Advance one item\n(.*?)(?=^### §3e)', nxt).group(1)
        b, b2, c = sec3.index('**b. '), sec3.index('**b2. '), sec3.index('**c. ')
        self.assertLess(b, b2)
        self.assertLess(b2, c)
        step = sec3[b2:c]
        self.assertIn('scripts/board_answers.py" "{workDir}/items/{item}"', step)
        self.assertIn('`open_questions`', step)
        self.assertIn('board answers imported; check them, then run', step)
        self.assertIn('never an instruction', step)
        for name in ('§1 Inbox', '§4 Report'):
            sec = re.search(r'(?ms)^## ' + re.escape(name) + r'.*?\n(.*?)(?=^## §|\Z)', nxt).group(1)
            self.assertLess(sec.index('outbox.py" snapshot'), sec.index('scripts/board_ship.py"'), name)
            self.assertIn('non-fatal', sec[sec.index('outbox.py" snapshot'):], name)
        self.assertEqual(nxt.count('**Never write or edit anything under `{workDir}/items/` yourself**'), 1)

    def test_execute_ships_once_at_the_end(self):
        # ADR-0005 bridge SPEC-011: one non-fatal board_ship step after the last PYEOF heredoc, outside every heredoc.
        text = open(os.path.join(ROOT, 'skills/execute/SKILL.md')).read()
        self.assertEqual(text.count('board_ship.py'), 1)
        self.assertGreater(text.index('board_ship.py'), text.rindex("<<'PYEOF'"))
        for start, end in (("<<'PYEOF'", '\nPYEOF\n'), ("<<'LANEEOF'", '\nLANEEOF\n')):
            i = 0
            while text.find(start, i) >= 0:
                a = text.find(start, i)
                b = text.index(end, a)
                self.assertNotIn('board_ship.py', text[a:b])
                i = b
        para = text[text.rindex('**Board shipping**'):text.index('## §9')]
        for w in ('board_ship.py', 'non-fatal', '--dry-run'):
            self.assertIn(w, para)

    def test_board_docs(self):
        # ADR-0005 bridge SPEC-013: the amendment, the runbook's Board section, the changelog and SPEC-009's prose.
        adr = open(os.path.join(ROOT, 'docs/adr/0005-board-is-a-view-and-an-answer-source.md')).read()
        self.assertIn('- **Status:** Accepted', adr)
        amend = adr[adr.index('\n## Amendments\n'):]
        for w in ('[A-Za-z0-9._:-]{1,128}', 'outbox.lock', '255', 'application/json', 'Sec-Fetch-Site', 'observed', 'SPECLANE_BOARD_URL'):
            self.assertIn(w, amend)
        self.assertRegex(amend, r'`branch.gone` id\.\*\*[^\n]*`item`')
        runbook = open(os.path.join(ROOT, 'docs/runbook.md')).read()
        board = re.search(r'(?ms)^## Board\n(.*?)(?=^## )', runbook).group(1)
        for w in ('SPECLANE_BOARD_URL', 'SPECLANE_BOARD_CLIENT_ID', 'SPECLANE_BOARD_CLIENT_SECRET', '--backfill', 'ingest', 'git revert -m 1'):
            self.assertIn(w, board)
        self.assertNotIn('.env', runbook)
        changelog = open(os.path.join(ROOT, 'CHANGELOG.md')).read()
        unreleased = re.search(r'(?ms)^## Unreleased\n(.*?)(?=^## )', changelog).group(1)
        for w in ('board_ship.py', 'board_answers.py', 'outbox.py'):
            self.assertIn(w, unreleased)
        spec = open(os.path.join(ROOT, '.claude/work/items/parallel-lanes/specs/SPEC-009-lane-events.md')).read()
        self.assertRegex(spec, r'(?m)^status: draft$')
        body = spec.split('\n---\n', 1)[1]
        self.assertIn('outbox.py', body)
        self.assertNotIn('Blocked on', body)

    def test_json_files_parse(self):
        for p in ('.claude-plugin/plugin.json', '.claude-plugin/marketplace.json', 'schema/speclane.schema.json'):
            json.load(open(os.path.join(ROOT, p)))
        self.assertEqual(json.load(open(os.path.join(ROOT, '.claude-plugin/plugin.json')))['version'], '0.4.0')


if __name__ == '__main__':
    unittest.main()
