// Stub-harness tests for workflows/execute.js.
// Ports the v5 checks: SPEC-004 (serial scheduler), SPEC-006 (converge + fix rounds),
// the post-merge follow-up (untestable is not a pass, ITEMS_RULE), plus speclane's settings plumbing.
import { execFileSync } from 'node:child_process'
import { load, run as runNow, scenario, assert, summary, crit, pass, failG, worker, fixOk, spec, lane } from './harness.mjs'

const { body, metaSrc } = load('execute.js')

// Before/after check (item-pipeline-view SPEC-005): sections changed, nothing else did. Every run of
// `body` below is recorded: its args, the replies its agents actually got (by label and call count, so
// stateful reply functions are not called again) and its dispatch list and return. The last scenario
// replays each one against execute.js as it was before sections (BASELINE) and compares.
const BASELINE = '1b538c822c124269fbf19f4ed4de88fd1092b61c'
const recorded = []
const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)))
const dispatch = (calls) => calls.map((c) => JSON.stringify([c.label, c.prompt, c.opts.agentType, c.opts.model, c.opts.effort, c.opts.schema]))
const run = async (b, args, replies = {}, opts = {}) => {
  if (b !== body) return runNow(b, args, replies, opts)
  const given = {}
  const spy = new Proxy({}, {
    get: (_, k) => (n, prompt, o) => {
      const r = replies[k]
      const v = typeof r === 'function' ? r(n, prompt, o) : r
      ;(given[k] ||= [])[n - 1] = clone(v)
      return v
    },
  })
  const argsAtStart = clone(args)
  const res = await runNow(b, args, spy, opts)
  recorded.push({ args: argsAtStart, given, opts, out: JSON.stringify(res.out), calls: dispatch(res.calls) })
  return res
}
const all = (ids) => Object.fromEntries(ids.map((id) => [`converge:${id}`, pass(id)]))

// ---------------------------------------------------------------- meta
await scenario('meta: name is execute-lanes (must not collide with the execute skill); no static phases (grouped per lane)', async () => {
  assert(/name: 'execute-lanes'/.test(metaSrc), 'meta.name')
  assert(!/phases:/.test(metaSrc), 'meta.phases would list agent kinds that no agent uses any more')
})

// ---------------------------------------------------------------- progress display: one group per lane
await scenario('display: every agent (worker, converge, fix) is grouped under its own lane', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')], ['A'])]
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A1'), 'lane:B': worker('B', ['B1']), ...all(['B1']) }
  const { calls } = await run(body, { workItem: 'w', lanes }, replies)
  const group = Object.fromEntries(calls.map((c) => [c.label, c.opts.phase]))
  assert(group['lane:A'] === 'Lane A · implement' && group['converge:A1'] === 'Lane A · converge' && group['fix:A1:1'] === 'Lane A · converge', JSON.stringify(group))
  assert(group['lane:B'] === 'Lane B · implement' && group['converge:B1'] === 'Lane B · converge', JSON.stringify(group))
})

await scenario('display: the lane group names its specs by title, letter first', async () => {
  const titled = (id, title) => ({ ...spec(id), title })
  const lanes = [lane('A', [titled('A1', 'Config keys'), titled('A2', ' Lane helper ')]), lane('B', [titled('B1', '')], ['A'])]
  const replies = { 'lane:A': worker('A', ['A1', 'A2']), 'lane:B': worker('B', ['B1']), ...all(['A1', 'A2', 'B1']) }
  const { calls } = await run(body, { workItem: 'w', lanes }, replies)
  const group = Object.fromEntries(calls.map((c) => [c.label, c.opts.phase]))
  assert(group['lane:A'] === 'Lane A · implement · Config keys → Lane helper' && group['converge:A2'] === 'Lane A · converge', JSON.stringify(group))
  assert(group['lane:B'] === 'Lane B · implement', 'empty titles fall back to the bare letter: ' + JSON.stringify(group))
})

await scenario('display: a long lane label is cut to 60 characters with an ellipsis', async () => {
  const lanes = [lane('A', ['A1', 'A2', 'A3'].map((id) => ({ ...spec(id), title: `A rather long spec title for ${id}` })))]
  const { calls } = await run(body, { workItem: 'w', lanes }, { 'lane:A': worker('A', ['A1', 'A2', 'A3']), ...all(['A1', 'A2', 'A3']) })
  const ph = calls.find((c) => c.label === 'lane:A').opts.phase
  assert(Array.from(ph).length <= 60 && ph.startsWith('Lane A · implement · A rather long') && ph.endsWith('…'), ph)
  const emoji = [lane('A', [{ ...spec('A1'), title: 'x'.repeat(30) + '🚀'.repeat(10) }])]
  const r2 = await run(body, { workItem: 'w', lanes: emoji }, { 'lane:A': worker('A', ['A1']), ...all(['A1']) })
  const ph2 = r2.calls.find((c) => c.label === 'lane:A').opts.phase
  assert(!/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/.test(ph2) && ph2.endsWith('🚀…'), 'emoji split: ' + JSON.stringify(ph2))
})

await scenario('display: log lines for committed, converge fail, fix, converge pass (never "done")', async () => {
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A1') }
  const { logs } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, replies)
  const want = ['A1 committed (lane A)', 'A1 converge fail: A1 round 1/3', 'A1 fix committed (round 1, lane A)', 'A1 converge pass']
  let at = -1
  for (const w of want) {
    const i = logs.findIndex((l, k) => k > at && l === w)
    assert(i > at, `missing or out of order: "${w}" in ${JSON.stringify(logs)}`)
    at = i
  }
  assert(!logs.some((l) => /\bdone\b/.test(l)), 'a log line claims done: the skill decides that')
})

await scenario('display: blocked and worker-stopped lanes are logged', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')])]
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': failG('A1'), 'fix:A1:1': fixOk('A1'), 'fix:A1:2': fixOk('A1'), 'lane:B': worker('B', [], { failedAt: 'B1', failure: 'tests red' }) }
  const { logs } = await run(body, { workItem: 'w', lanes }, replies)
  assert(logs.some((l) => l.startsWith('A1 blocked: converge failed 3 rounds')), JSON.stringify(logs))
  assert(logs.includes('Lane B stopped at B1: tests red'), JSON.stringify(logs))
})

// ---------------------------------------------------------------- SPEC-004 serial scheduler
await scenario('SPEC-004/1: topological order T->A->B->C, max concurrency 1', async () => {
  const lanes = [lane('C', [spec('S-C')], ['B']), lane('B', [spec('S-B')], ['A']), lane('A', [spec('S-A')], ['T']), lane('T', [spec('S-T')])]
  const replies = { ...all(['S-A', 'S-B', 'S-C', 'S-T']) }
  for (const n of ['A', 'B', 'C', 'T']) replies[`lane:${n}`] = worker(n, [`S-${n}`])
  const { out, labels, maxActive } = await run(body, { workItem: 'w', lanes }, replies)
  const order = labels.filter((l) => l.startsWith('lane:')).join()
  assert(order === 'lane:T,lane:A,lane:B,lane:C', 'order ' + order)
  assert(maxActive === 1, 'concurrency ' + maxActive)
  assert(out.lanes.every((l) => l.finished), 'not all finished')
})

await scenario('SPEC-004/2: B fails -> C and D skipped, A and E run', async () => {
  const lanes = [lane('A', [spec('S-A')]), lane('B', [spec('S-B')], ['A']), lane('C', [spec('S-C')], ['B']), lane('D', [spec('S-D')], ['C']), lane('E', [spec('S-E')])]
  const replies = {
    ...all(['S-A', 'S-E']),
    'lane:A': worker('A', ['S-A']), 'lane:E': worker('E', ['S-E']),
    'lane:B': { lane: 'B', completed: [], commits: {}, failedAt: 'S-B', failure: 'tests failed', deviations: [] },
  }
  const { out, labels } = await run(body, { workItem: 'w', lanes }, replies)
  assert(!labels.includes('lane:C') && !labels.includes('lane:D'), 'C/D ran')
  assert(labels.includes('lane:A') && labels.includes('lane:E'), 'A/E did not run')
  assert(out.skipped.map((s) => s.lane).sort().join() === 'C,D', 'skipped ' + JSON.stringify(out.skipped))
  const B = out.lanes.find((l) => l.lane === 'B')
  assert(B.failedAt === 'S-B' && !B.finished, 'B state')
})

await scenario('SPEC-004/3: a cycle runs nothing and names the cycle', async () => {
  const lanes = [lane('A', [spec('S-A')], ['B']), lane('B', [spec('S-B')], ['A']), lane('C', [spec('S-C')])]
  const { out, calls } = await run(body, { workItem: 'w', lanes }, {})
  assert(calls.length === 0, 'agents ran')
  assert(out.skipped.length === 3 && out.skipped.every((s) => /lane cycle: A -> B -> A/.test(s.reason)), JSON.stringify(out.skipped))
})

await scenario('SPEC-004/4: absent dependency lane skips only that lane and its dependents', async () => {
  const lanes = [lane('A', [spec('S-A')], ['Z']), lane('B', [spec('S-B')], ['A']), lane('C', [spec('S-C')])]
  const { out, labels } = await run(body, { workItem: 'w', lanes }, { ...all(['S-C']), 'lane:C': worker('C', ['S-C']) })
  assert(labels.join() === 'lane:C,converge:S-C', 'calls ' + labels)
  assert(out.skipped.find((s) => s.lane === 'A').reason.includes('not runnable: Z'), 'A reason')
  assert(out.skipped.find((s) => s.lane === 'B').reason.includes('A did not finish'), 'B reason')
})

await scenario('SPEC-004/5: sonnet lane passes model sonnet to worker and fix; default lane passes none', async () => {
  const lanes = [lane('A', [spec('S-A')], [], 'sonnet'), lane('B', [spec('S-B')])]
  const replies = {
    'lane:A': worker('A', ['S-A']), 'lane:B': worker('B', ['S-B']),
    'converge:S-A': (n) => (n === 1 ? failG('S-A') : pass('S-A')), 'fix:S-A:1': fixOk('S-A'), ...all(['S-B']),
  }
  const { calls } = await run(body, { workItem: 'w', lanes }, replies)
  const by = (l) => calls.find((c) => c.label === l).opts
  assert(by('lane:A').model === 'sonnet' && by('fix:S-A:1').model === 'sonnet', 'sonnet lane model')
  assert(!('model' in by('lane:B')), 'default lane model')
})

await scenario('SPEC-004/6: worker prompt rules (skip committed, exact trailer, stop at first failure, contract)', async () => {
  const { calls } = await run(body, { workItem: 'demo', lanes: [lane('A', [spec('S-1')])] }, { 'lane:A': worker('A', ['S-1']), ...all(['S-1']) })
  const p = calls.find((c) => c.label === 'lane:A').prompt
  for (const w of ['SKIP it if it already has a commit', 'exactly "demo/<specId>"', 'STOP at the first spec you cannot make pass', 'Worker contract', 'never discard or stash work'])
    assert(p.includes(w), 'missing: ' + w)
})

// ---------------------------------------------------------------- SPEC-006 converge
await scenario('SPEC-006/1: all pass -> lane finished, dependent lane runs', async () => {
  const lanes = [lane('A', [spec('A1'), spec('A2')]), lane('B', [spec('B1')], ['A'])]
  const { out, labels } = await run(body, { workItem: 'w', lanes }, { 'lane:A': worker('A', ['A1', 'A2']), 'lane:B': worker('B', ['B1']), ...all(['A1', 'A2', 'B1']) })
  assert(out.lanes[0].finished && labels.includes('lane:B'), 'B did not run')
})

await scenario('SPEC-006/2: A1 fails once -> fix:A1, commits +1, A1 and A2 re-converged, rounds 1', async () => {
  const replies = { 'lane:A': worker('A', ['A1', 'A2']), 'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'converge:A2': pass('A2'), 'fix:A1:1': fixOk('A1', 'fix3') }
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1'), spec('A2')])] }, replies)
  assert(labels.join() === 'lane:A,converge:A1,fix:A1:1,converge:A1,converge:A2', labels.join())
  const A = out.lanes[0]
  assert(A.commits.A1.join() === 'shaA1,fix3' && A.converge.A1.rounds === 1 && A.finished, JSON.stringify(A.converge))
})

await scenario('SPEC-006/3: introducedBy A2 -> fix goes to A2, round counts on A2', async () => {
  const replies = { 'lane:A': worker('A', ['A1', 'A2']), 'converge:A1': (n) => (n === 1 ? failG('A1', 'A2') : pass('A1')), 'converge:A2': pass('A2'), 'fix:A2:1': fixOk('A2') }
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1'), spec('A2')])] }, replies)
  assert(labels.includes('fix:A2:1') && !labels.some((l) => l.startsWith('fix:A1')), labels.join())
  assert(out.lanes[0].converge.A1.rounds === 0 && out.lanes[0].converge.A2.rounds === 1, JSON.stringify(out.lanes[0].converge))
})

await scenario('SPEC-006/4: always failing -> 3 converges, 2 fixes, blocked; A2 ungraded; C skipped; B runs', async () => {
  const lanes = [lane('A', [spec('A1'), spec('A2')]), lane('B', [spec('B1')]), lane('C', [spec('C1')], ['A'])]
  const replies = { 'lane:A': worker('A', ['A1', 'A2']), 'converge:A1': failG('A1'), 'fix:A1:1': fixOk('A1'), 'fix:A1:2': fixOk('A1'), 'lane:B': worker('B', ['B1']), ...all(['B1']) }
  const { out, labels } = await run(body, { workItem: 'w', lanes }, replies)
  assert(labels.filter((l) => l === 'converge:A1').length === 3 && labels.filter((l) => l.startsWith('fix:A1')).length === 2, labels.join())
  const A = out.lanes.find((l) => l.lane === 'A')
  assert(A.blocked[0].specId === 'A1' && A.blocked[0].reason.startsWith('converge failed 3 rounds'), JSON.stringify(A.blocked))
  assert(!labels.includes('converge:A2'), 'A2 graded')
  assert(out.skipped.some((s) => s.lane === 'C') && labels.includes('lane:B'), 'C/B')
})

await scenario('SPEC-006/5: committed A1 is converged before the worker; worker prompt omits A1', async () => {
  const replies = { 'lane:A': worker('A', ['A2']), ...all(['A1', 'A2']) }
  const { labels, calls } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1', 'committed', ['c1']), spec('A2')])] }, replies)
  assert(labels.join() === 'converge:A1,lane:A,converge:A2', labels.join())
  assert(!calls.find((c) => c.label === 'lane:A').prompt.includes('A1:'), 'prompt lists A1')
})

await scenario('SPEC-006/6: cap hit before the worker -> worker never called, A2 notRun', async () => {
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1', 'committed', ['c1'], 2), spec('A2')])] }, { 'converge:A1': failG('A1') })
  assert(!labels.includes('lane:A'), 'worker ran')
  assert(out.lanes[0].notRun.join() === 'A2' && out.lanes[0].blocked[0].specId === 'A1', JSON.stringify(out.lanes[0]))
})

await scenario('SPEC-006/7: an out-of-scope path fails the spec and triggers a fix', async () => {
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': (n) => ({ specId: 'A1', criteria: [crit('pass')], outOfScope: n === 1 ? ['x.ts'] : [] }), 'fix:A1:1': fixOk('A1') }
  const { out, labels, calls } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, replies)
  assert(labels.includes('fix:A1:1') && out.lanes[0].finished, labels.join())
  assert(calls.find((c) => c.label === 'fix:A1:1').prompt.includes('OUT OF SCOPE: x.ts'), 'fix prompt')
})

await scenario('SPEC-006/8: dispatch shape (converge speclane:converge / no model / high; workers general-purpose / medium)', async () => {
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A1') }
  const { calls } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')], [], 'sonnet')] }, replies)
  const c = calls.find((x) => x.label === 'converge:A1').opts
  assert(c.agentType === 'speclane:converge' && !('model' in c) && c.effort === 'high' && c.phase === 'Lane A · converge', JSON.stringify(c))
  for (const l of ['lane:A', 'fix:A1:1']) {
    const o = calls.find((x) => x.label === l).opts
    assert(o.agentType === 'general-purpose' && o.effort === 'medium' && o.model === 'sonnet', l + ' ' + JSON.stringify(o))
  }
})

await scenario('SPEC-006/9: worker failure mid-lane -> committed specs still converged, lane unfinished', async () => {
  const replies = { 'lane:A': { ...worker('A', ['A1']), failedAt: 'A2', failure: 'analyze errors' }, ...all(['A1']) }
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1'), spec('A2'), spec('A3')])] }, replies)
  assert(labels.includes('converge:A1') && !out.lanes[0].finished && out.lanes[0].failedAt === 'A2', labels.join())
})

await scenario('dead worker: failure says re-run /speclane:execute', async () => {
  const { out } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, {})
  assert(out.lanes[0].failure.startsWith('worker returned no result') && out.lanes[0].failure.includes('/speclane:execute'), out.lanes[0].failure)
})

await scenario('no lanes -> nothing dispatched', async () => {
  const { out, calls } = await run(body, { workItem: 'w', lanes: [] }, {})
  assert(calls.length === 0 && out.lanes.length === 0, 'ran')
})

// ---------------------------------------------------------------- post-merge follow-up (untestable is not a pass, ITEMS_RULE)
await scenario('follow-up/1: untestable-only: no fix round, lane not finished, dependents skipped', async () => {
  const lanes = [lane('A', [spec('SPEC-001', 'committed', ['s1']), spec('SPEC-002')]), lane('B', [spec('SPEC-003')], ['A']), lane('C', [spec('SPEC-004')])]
  const replies = {
    'converge:SPEC-001': { specId: 'SPEC-001', criteria: [crit('pass'), crit('untestable'), crit('pass')], outOfScope: [] },
    'lane:A': worker('A', ['SPEC-002']), 'lane:C': worker('C', ['SPEC-004']), ...all(['SPEC-002', 'SPEC-004']),
  }
  const { out, labels } = await run(body, { workItem: 'w', lanes }, replies)
  const A = out.lanes.find((l) => l.lane === 'A')
  assert(A.converge['SPEC-001'].result === 'untestable (1/3)' && A.converge['SPEC-001'].rounds === 0, A.converge['SPEC-001'].result)
  assert(!labels.some((c) => c.startsWith('fix:')), 'fix round dispatched')
  assert(labels.includes('lane:A') && A.converge['SPEC-002'].result === 'pass', 'lane did not carry on')
  assert(JSON.stringify(A.untestable) === '["SPEC-001"]' && A.finished === false, 'state')
  assert(out.skipped.some((s) => s.lane === 'B' && s.reason.includes('A did not finish')), 'B not skipped')
  assert(out.lanes.find((l) => l.lane === 'C').finished === true, 'independent lane C')
})

await scenario('follow-up/2: fail+untestable: fix round, then untestable', async () => {
  const replies = {
    'lane:A': worker('A', ['SPEC-001']),
    'converge:SPEC-001': (n) => ({ specId: 'SPEC-001', criteria: [n === 1 ? crit('fail') : crit('pass'), crit('untestable')], outOfScope: [] }),
    'fix:SPEC-001:1': fixOk('SPEC-001', 'fix1'),
  }
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('SPEC-001')])] }, replies)
  const A = out.lanes[0]
  assert(labels.includes('fix:SPEC-001:1') && A.converge['SPEC-001'].result === 'untestable (1/2)' && A.converge['SPEC-001'].rounds === 1, A.converge['SPEC-001'].result)
  assert(A.untestable.includes('SPEC-001') && !A.finished, 'state')
})

await scenario('follow-up/3: untestable survives a later mate fix round', async () => {
  const replies = {
    'lane:A': worker('A', ['SPEC-001', 'SPEC-002']),
    'converge:SPEC-001': (n) => ({ specId: 'SPEC-001', criteria: [n === 1 ? crit('untestable') : crit('pass')], outOfScope: [] }),
    'converge:SPEC-002': (n) => ({ specId: 'SPEC-002', criteria: [n === 1 ? crit('fail') : crit('pass')], outOfScope: [] }),
    'fix:SPEC-002:1': fixOk('SPEC-002', 'fix2'),
  }
  const { out } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('SPEC-001'), spec('SPEC-002')])] }, replies)
  assert(out.lanes[0].converge['SPEC-002'].result === 'pass' && out.lanes[0].untestable.join() === 'SPEC-001', out.lanes[0].untestable.join())
})

await scenario('follow-up/4: untestable+outOfScope: fix round', async () => {
  const replies = {
    'lane:A': worker('A', ['SPEC-001']),
    'converge:SPEC-001': (n) => ({ specId: 'SPEC-001', criteria: [crit('untestable')], outOfScope: n === 1 ? ['x.ts'] : [] }),
    'fix:SPEC-001:1': fixOk('SPEC-001', 'fix1'),
  }
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('SPEC-001')])] }, replies)
  assert(labels.includes('fix:SPEC-001:1') && out.lanes[0].converge['SPEC-001'].result === 'untestable (1/1)', 'result')
})

await scenario('follow-up/5: skip reasons chain through untestable', async () => {
  const lanes = [lane('A', [spec('SPEC-001')]), lane('B', [spec('SPEC-002')], ['A']), lane('D', [spec('SPEC-003')], ['B'])]
  const replies = { 'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': { specId: 'SPEC-001', criteria: [crit('untestable')], outOfScope: [] } }
  const { out } = await run(body, { workItem: 'w', lanes }, replies)
  assert(out.skipped.map((s) => s.lane).join() === 'B,D', JSON.stringify(out.skipped))
})

await scenario('follow-up/6: worker + fix prompts carry ITEMS_RULE with the running item (default workDir)', async () => {
  const replies = { 'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': (n) => (n === 1 ? failG('SPEC-001') : pass('SPEC-001')), 'fix:SPEC-001:1': fixOk('SPEC-001') }
  const { calls } = await run(body, { workItem: 'demo-item', lanes: [lane('A', [spec('SPEC-001')])] }, replies)
  const want = ["except a path that the spec's ## Files lists explicitly", 'README.md or reports/ of .claude/work/items/demo-item/', 'Never edit anything under .claude/work/items/']
  for (const l of ['lane:A', 'fix:SPEC-001:1']) for (const w of want) assert(calls.find((c) => c.label === l).prompt.includes(w), `${l}: ${w}`)
})

// ---------------------------------------------------------------- speclane settings plumbing
const SETTINGS = {
  workDir: 'docs/work/',
  contractFile: '/plug/skills/execute/SKILL.md',
  commands: {
    test: 'pnpm vitest run {files}', analyze: 'pnpm tsc --noEmit', fix: 'pnpm eslint --fix {files}', format: null,
    codegen: { run: 'pnpm gen', when: 'a spec touches schema.graphql' },
  },
  derivedFiles: ['src/gen/**'],
  contextFiles: ['AGENTS.md', 'docs/rules.md'],
  mcpTools: ['mcp__x__analyze'],
}
await scenario('settings: worker prompt carries commands, codegen condition, derived files, context, MCP tools, contract path, workDir', async () => {
  const replies = { 'lane:A': worker('A', ['S1']), 'converge:S1': (n) => (n === 1 ? failG('S1') : pass('S1')), 'fix:S1:1': fixOk('S1') }
  const { calls } = await run(body, { workItem: 'it', settings: SETTINGS, lanes: [lane('A', [spec('S1')])] }, replies)
  const w = calls.find((c) => c.label === 'lane:A').prompt
  for (const s of ['`pnpm eslint --fix {files}`', 'analyze: `pnpm tsc --noEmit`', '`pnpm vitest run {files}`', '`pnpm gen` (only when a spec touches schema.graphql)',
    'src/gen/**', 'test files for the changed code', 'Read these project files first: AGENTS.md, docs/rules.md', 'mcp__x__analyze',
    '/plug/skills/execute/SKILL.md', 'Never edit anything under docs/work/items/', 'reports/ of docs/work/items/it/'])
    assert(w.includes(s), 'worker prompt missing: ' + s)
  assert(!w.includes('format:'), 'null format command rendered')
  const f = calls.find((c) => c.label === 'fix:S1:1').prompt
  assert(f.includes('/plug/skills/execute/SKILL.md') && f.includes('docs/work/items/it/'), 'fix prompt')
  const c = calls.find((x) => x.label === 'converge:S1').prompt
  for (const s of ['src/gen/**', 'test `pnpm vitest run {files}`', 'analyze `pnpm tsc --noEmit`', 'Never run: `pnpm eslint --fix {files}`, `pnpm gen`', 'AGENTS.md'])
    assert(c.includes(s), 'converge prompt missing: ' + s)
})

await scenario('graderModel: converge gets model when set, none when unset (frontmatter pin)', async () => {
  const replies = { 'lane:A': worker('A', ['S1']), ...all(['S1']) }
  const set = await run(body, { workItem: 'it', settings: { graderModel: 'claude-opus-5-5' }, lanes: [lane('A', [spec('S1')])] }, replies)
  assert(set.calls.find((c) => c.label === 'converge:S1').opts.model === 'claude-opus-5-5', 'model not passed')
  assert(!('model' in set.calls.find((c) => c.label === 'lane:A').opts), 'worker got grader model')
  const unset = await run(body, { workItem: 'it', settings: { graderModel: null }, lanes: [lane('A', [spec('S1')])] }, replies)
  assert(!('model' in unset.calls.find((c) => c.label === 'converge:S1').opts), 'model passed when unset')
})

await scenario('settings absent: no project-specific text, neutral fallbacks', async () => {
  const { calls } = await run(body, { workItem: 'it', lanes: [lane('A', [spec('S1')])] }, { 'lane:A': worker('A', ['S1']), ...all(['S1']) })
  const w = calls.find((c) => c.label === 'lane:A').prompt + calls.find((c) => c.label === 'converge:S1').prompt
  for (const bad of ['fvm', 'dart', 'build_runner', 'flutter', '.freezed', 'undefined', '[object Object]'])
    assert(!w.includes(bad), 'leaked: ' + bad)
  assert(w.includes("if it has any") && w.includes('(none configured)'), 'fallback text')
})

// ---------------------------------------------------------------- parallel-lanes SPEC-005: workspace-aware prompts
await scenario('workspace/1: no workspace -> worker prompt has no cd and no gc flags', async () => {
  const replies = { 'lane:A': worker('A', ['S1']), 'converge:S1': (n) => (n === 1 ? failG('S1') : pass('S1')), 'fix:S1:1': fixOk('S1') }
  const { calls } = await run(body, { workItem: 'it', lanes: [lane('A', [spec('S1')])] }, replies)
  for (const l of ['lane:A', 'converge:S1', 'fix:S1:1']) {
    const p = calls.find((c) => c.label === l).prompt
    assert(!p.includes('cd ') && !p.includes('gc.auto') && !p.includes('Workspace:'), l + ' has workspace text')
  }
})

await scenario('workspace/2: workspace -> worker, converge, fix prompts carry it, the spec path and cd; worker + fix carry gc flags and one lock retry', async () => {
  const sp = '/m/.claude/work/items/x/specs/SPEC-001-a.md'
  const l = { ...lane('A', [{ ...spec('SPEC-001'), specPath: sp }]), workspace: '/w/A' }
  const replies = { 'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': (n) => (n === 1 ? failG('SPEC-001') : pass('SPEC-001')), 'fix:SPEC-001:1': fixOk('SPEC-001') }
  const { calls } = await run(body, { workItem: 'x', lanes: [l] }, replies)
  const P = (lbl) => calls.find((c) => c.label === lbl).prompt
  for (const lbl of ['lane:A', 'converge:SPEC-001', 'fix:SPEC-001:1'])
    for (const w of ['/w/A', sp, 'cd /w/A &&', 'absolute paths in Read/Edit/Write/Glob/Grep']) assert(P(lbl).includes(w), `${lbl} missing ${w}`)
  for (const lbl of ['lane:A', 'fix:SPEC-001:1'])
    for (const w of ['gc.auto=0', 'maintenance.auto=false', 'index.lock', 'retry it once']) assert(P(lbl).includes(w), `${lbl} missing ${w}`)
  assert(P('converge:SPEC-001').includes("Grade at the workspace's HEAD") && P('converge:SPEC-001').includes('git -C /w/A'), 'converge HEAD rule')
})

// ---------------------------------------------------------------- parallel-lanes SPEC-006: wave mode + identity checks
await scenario('wave/1: lanes A and B run concurrently (B starts before A ends), maxActive counts both', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')])]
  const replies = { 'lane:A': worker('A', ['A1']), 'lane:B': worker('B', ['B1']), ...all(['A1', 'B1']) }
  const { out, calls, maxActive, logs } = await run(body, { workItem: 'w', mode: 'wave', settings: { maxParallelLanes: 2 }, lanes }, replies, { delays: { 'lane:A': 30 } })
  const A = calls.find((c) => c.label === 'lane:A')
  const B = calls.find((c) => c.label === 'lane:B')
  assert(B.start < A.end, `B started ${B.start}, A ended ${A.end}`)
  assert(maxActive >= 2, 'maxActive ' + maxActive)
  assert(out.lanes.map((l) => l.lane).join() === 'A,B' && out.lanes.every((l) => l.finished), JSON.stringify(out.lanes.map((l) => [l.lane, l.finished])))
  assert(logs.some((l) => l.includes('(wave, at most 2 at a time)')) && !logs.some((l) => l.includes('(serial)')), JSON.stringify(logs))
})

await scenario('wave/2: three lanes, maxParallelLanes 2 -> never more than two workers active; results in input order', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')]), lane('C', [spec('C1')])]
  const replies = { 'lane:A': worker('A', ['A1']), 'lane:B': worker('B', ['B1']), 'lane:C': worker('C', ['C1']), ...all(['A1', 'B1', 'C1']) }
  const { out, calls } = await run(body, { workItem: 'w', mode: 'wave', settings: { maxParallelLanes: 2 }, lanes }, replies, { delays: { 'lane:A': 20, 'lane:B': 5, 'lane:C': 5 } })
  const ws = calls.filter((c) => c.label.startsWith('lane:'))
  const peak = Math.max(...ws.map((w) => ws.filter((x) => x.start <= w.start && w.start < x.end).length))
  assert(ws.length === 3 && peak <= 2, 'peak workers ' + peak)
  assert(out.lanes.map((l) => l.lane).join() === 'A,B,C', out.lanes.map((l) => l.lane).join())
})

await scenario('wave/3: a lane with dependsOn is skipped (wave lanes must be independent); the others run', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')], ['A'])]
  const { out, labels } = await run(body, { workItem: 'w', mode: 'wave', settings: { maxParallelLanes: 2 }, lanes }, { 'lane:A': worker('A', ['A1']), ...all(['A1']) })
  assert(!labels.includes('lane:B') && out.skipped.length === 1 && out.skipped[0].lane === 'B' && out.skipped[0].reason === 'wave lanes must be independent', JSON.stringify(out.skipped))
  assert(out.lanes.map((l) => l.lane).join() === 'A' && out.lanes[0].finished, 'A')
})

await scenario('identity/1: a WORKER reply for lane B to lane A -> A not finished, failure names the mismatch, no B commits recorded', async () => {
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, { 'lane:A': worker('B', ['A1', 'B1']), ...all(['A1']) })
  const A = out.lanes[0]
  assert(!A.finished && A.failedAt === 'A1' && /lane mismatch/.test(A.failure) && A.failure.includes('lane B'), A.failure)
  assert(Object.keys(A.commits).length === 0 && A.completed.length === 0, JSON.stringify(A.commits))
  assert(!labels.some((l) => l.startsWith('converge:')), 'converged a mismatched result')
})

await scenario('identity/2: a converge reply for another specId -> that spec is not graded pass', async () => {
  const { out } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, { 'lane:A': worker('A', ['A1']), 'converge:A1': pass('A9') })
  const A = out.lanes[0]
  assert(A.converge.A1?.result !== 'pass' && !A.finished, JSON.stringify(A.converge))
  assert(A.blocked[0]?.specId === 'A1' && A.blocked[0].reason.includes('A9'), JSON.stringify(A.blocked))
})

await scenario('identity/3: a FIX reply for another specId -> treated as no result (blocked)', async () => {
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A9') }
  const { out, labels } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, replies)
  const A = out.lanes[0]
  assert(labels.filter((l) => l === 'converge:A1').length === 1 && !A.finished, labels.join())
  assert(A.blocked[0]?.specId === 'A1' && A.blocked[0].reason.includes('A9') && !A.commits.A1.includes('fix'), JSON.stringify(A))
})

await scenario('serial: no mode -> log still says (serial)', async () => {
  const { logs } = await run(body, { workItem: 'w', lanes: [lane('A', [spec('A1')])] }, { 'lane:A': worker('A', ['A1']), ...all(['A1']) })
  assert(logs.some((l) => l === 'Lanes for w: A (serial)'), JSON.stringify(logs))
})

// ---------------------------------------------------------------- converge rounds: shared suite + parallel graders
const HEAD = 'a'.repeat(40)
const SHARED = { commands: { test: 'tests/run.sh', analyze: 'lint .' } }
const run1 = (kind, exitCode = 0, extra = {}) => ({ kind, command: kind === 'test' ? 'tests/run.sh' : 'lint .', log: `/repo/.git/speclane/suite/w/A/${HEAD.slice(0, 12)}-${kind}.log`, exitCode, skipped: false, ...extra })
const suiteOk = (extra = {}) => ({ head: HEAD, dirty: false, runs: [run1('test'), run1('analyze')], ...extra })
const committedLane = (n, name = 'A') => lane(name, Array.from({ length: n }, (_, i) => spec(`${name}${i + 1}`, 'committed', [`sha${name}${i + 1}`])))
const ids = (n, name = 'A') => Array.from({ length: n }, (_, i) => `${name}${i + 1}`)
const graders = (calls) => calls.filter((c) => c.label.startsWith('converge:'))
const slow = (n, name = 'A') => Object.fromEntries(ids(n, name).map((id) => [`converge:${id}`, 10]))

await scenario('legacy/1: maxParallelGraders 1 -> no suite agent, one grader at a time, prompts carry no shared block', async () => {
  const settings = { ...SHARED, maxParallelGraders: 1 }
  const { out, labels, calls, maxActive } = await run(body, { workItem: 'w', settings, lanes: [committedLane(3)] }, all(ids(3)), { delays: slow(3) })
  assert(labels.join() === 'converge:A1,converge:A2,converge:A3', labels.join())
  assert(maxActive === 1, 'maxActive ' + maxActive)
  assert(calls.every((c) => !c.prompt.includes('Shared suite')), 'shared block in a legacy prompt')
  assert(out.lanes[0].finished, 'not finished')
})

await scenario('legacy/2: no test/analyze command, or only {files} ones -> no suite call, serial', async () => {
  for (const settings of [{}, { commands: { test: 'pytest {files}', analyze: { run: 'ruff {files}' } } }]) {
    const { labels, maxActive } = await run(body, { workItem: 'w', settings, lanes: [committedLane(3)] }, all(ids(3)), { delays: slow(3) })
    assert(!labels.some((l) => l.startsWith('suite:')) && maxActive === 1, JSON.stringify([settings, labels, maxActive]))
  }
})

await scenario('shared/1: green suite -> graders overlap, 4 at a time by default, 2 with maxParallelGraders 2', async () => {
  for (const [cap, want] of [[undefined, 4], [2, 2]]) {
    const settings = { ...SHARED, ...(cap ? { maxParallelGraders: cap } : {}) }
    const { out, calls, maxActive } = await run(body, { workItem: 'w', settings, lanes: [committedLane(6)] }, { 'suite:A:1': suiteOk(), ...all(ids(6)) }, { delays: slow(6) })
    assert(maxActive === want, `cap ${cap}: maxActive ${maxActive}`)
    assert(graders(calls).length === 6 && out.lanes[0].finished, JSON.stringify(out.lanes[0].converge))
    assert(Object.keys(out.lanes[0].converge).join() === ids(6).join(), 'converge keys in lane order')
  }
})

await scenario('shared/2: one suite call per round, and it ends before any grader of the round starts', async () => {
  const { calls, labels } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(5)] }, { 'suite:A:1': suiteOk(), ...all(ids(5)) }, { delays: { 'suite:A:1': 10 } })
  assert(labels.filter((l) => l.startsWith('suite:')).join() === 'suite:A:1', labels.join())
  const s = calls.find((c) => c.label === 'suite:A:1')
  assert(graders(calls).every((g) => g.start > s.end), 'a grader started before the suite ended')
  assert(s.opts.agentType === 'speclane:suite' && s.opts.effort === 'low' && !('model' in s.opts), JSON.stringify(s.opts))
  assert(s.opts.phase === calls.find((c) => c.label === 'converge:A1').opts.phase, 'suite not in the lane group')
})

await scenario('shared/3: grader prompts carry head, every log path and the never-run rule; suite prompt carries self-contained lines', async () => {
  const { calls } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(2)] }, { 'suite:A:1': suiteOk(), ...all(ids(2)) })
  for (const g of graders(calls)) {
    assert(g.prompt.includes(`Shared suite (round: shared)`) && g.prompt.includes(HEAD), g.prompt)
    assert(g.prompt.includes(run1('test').log) && g.prompt.includes(run1('analyze').log), 'log paths')
    assert(g.prompt.includes('never run these commands yourself'), 'never-run rule')
  }
  const sp = calls.find((c) => c.label === 'suite:A:1').prompt
  const line = 'L="$(git rev-parse --path-format=absolute --git-common-dir)/speclane/suite/w/A/$(git rev-parse HEAD | cut -c1-12)-test.log" && mkdir -p "${L%/*}" && ' +
    '{ echo "SPECLANE_HEAD=$(git rev-parse HEAD)"; ( tests/run.sh ); } > "$L" 2>&1; echo "SPECLANE_EXIT=$?" >> "$L"; echo "SPECLANE_LOG=$L"'
  assert(sp.includes('- test (`tests/run.sh`): `' + line + '`'), sp)
  assert(sp.includes('( lint . ); }') && sp.includes('-analyze.log'), sp)
  assert(!/\$d\b/.test(sp), 'a shell variable carried between Bash calls')
})

await scenario('shared/3b: wave workspace -> suite lines cd into it first; HEAD read with git -C', async () => {
  const ws = '/abs/wt/w/A'
  const l = { ...committedLane(2), workspace: ws }
  const { calls } = await run(body, { workItem: 'w', mode: 'wave', settings: SHARED, lanes: [l] }, { 'suite:A:1': suiteOk(), ...all(ids(2)) })
  const sp = calls.find((c) => c.label === 'suite:A:1').prompt
  assert(sp.includes('- test (`tests/run.sh`): `cd ' + ws + ' && L="$(git rev-parse --path-format=absolute --git-common-dir)/speclane/suite/w/A/'), sp)
  assert(sp.includes(`git -C ${ws} rev-parse HEAD`) && sp.includes(`Workspace: ${ws}`), sp)
})

await scenario('shared/3c: a {files} command is not shared; a when-condition is passed on; a skipped command means one at a time', async () => {
  const fileCmd = { commands: { test: 'tests/run.sh', analyze: 'lint {files}' } }
  const r1 = await run(body, { workItem: 'w', settings: fileCmd, lanes: [committedLane(1)] }, { 'suite:A:1': suiteOk({ runs: [run1('test')] }), ...all(ids(1)) })
  const sp1 = r1.calls.find((c) => c.label === 'suite:A:1').prompt
  assert(sp1.includes('( tests/run.sh )') && !sp1.includes('lint'), sp1)
  const settings = { commands: { test: { run: 'tests/run.sh', when: 'tests/ changed' }, analyze: 'lint .' } }
  const st = { head: HEAD, dirty: false, runs: [run1('test', null, { skipped: true, log: null }), run1('analyze')] }
  const { calls, logs, maxActive } = await run(body, { workItem: 'w', settings, lanes: [committedLane(3)] }, { 'suite:A:1': st, ...all(ids(3)) }, { delays: slow(3) })
  const sp = calls.find((c) => c.label === 'suite:A:1').prompt
  assert(sp.includes('(only when tests/ changed; otherwise report it skipped)'), sp)
  assert(maxActive === 1 && logs.includes('Lane A: shared suite unavailable (test skipped by its condition); grading one at a time'), JSON.stringify([maxActive, logs]))
})

await scenario('shared/4: A2 and A4 fail in one chunk -> one fix, for A2; A3/A4 results dropped and logged; new suite, re-grade from A2', async () => {
  const replies = {
    'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), ...all(['A1', 'A3']),
    'converge:A2': (n) => (n === 1 ? failG('A2') : pass('A2')),
    'converge:A4': (n) => (n === 1 ? failG('A4') : pass('A4')),
    'fix:A2:1': fixOk('A2'),
  }
  const { out, labels, logs } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(4)] }, replies)
  assert(labels.filter((l) => l.startsWith('fix:')).join() === 'fix:A2:1', labels.join())
  const afterFix = labels.slice(labels.indexOf('fix:A2:1') + 1)
  assert(afterFix.join() === 'suite:A:2,converge:A2,converge:A3,converge:A4', afterFix.join())
  assert(logs.includes('A3 converge result dropped: graded before the A2 fix') && logs.includes('A4 converge result dropped: graded before the A2 fix'), JSON.stringify(logs))
  const A = out.lanes[0]
  assert(A.finished && A.converge.A2.rounds === 1 && A.converge.A4.rounds === 0 && A.converge.A4.result === 'pass', JSON.stringify(A.converge))
})

await scenario('shared/5: A1 failure introduced by A3 in the same chunk -> fix goes to A3, round on A3, re-grade from A1', async () => {
  const replies = {
    'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), ...all(['A2', 'A3']),
    'converge:A1': (n) => (n === 1 ? failG('A1', 'A3') : pass('A1')), 'fix:A3:1': fixOk('A3'),
  }
  const { out, labels } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, replies)
  assert(labels.includes('fix:A3:1') && !labels.some((l) => l.startsWith('fix:A1')), labels.join())
  assert(labels.slice(labels.indexOf('fix:A3:1') + 1).join() === 'suite:A:2,converge:A1,converge:A2,converge:A3', labels.join())
  const A = out.lanes[0]
  assert(A.converge.A3.rounds === 1 && A.converge.A1.rounds === 0 && A.commits.A3.includes('fix'), JSON.stringify(A))
})

await scenario('shared/6: 6 specs, cap 2, A1 fails -> A3-A6 never graded before the fix', async () => {
  const replies = { 'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), ...all(ids(6).slice(1)), 'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A1') }
  const { labels, out } = await run(body, { workItem: 'w', settings: { ...SHARED, maxParallelGraders: 2 }, lanes: [committedLane(6)] }, replies)
  const before = labels.slice(0, labels.indexOf('fix:A1:1'))
  assert(before.join() === 'suite:A:1,converge:A1,converge:A2', before.join())
  assert(out.lanes[0].finished, 'not finished')
})

await scenario('shared/7: cap hit mid-chunk -> blocked as serial; later results dropped, not recorded; dependents skipped', async () => {
  const lanes = [lane('A', [spec('A1', 'committed', ['s1'], 2), spec('A2', 'committed', ['s2']), spec('A3', 'approved')]), lane('B', [spec('B1')], ['A'])]
  const replies = { 'suite:A:1': suiteOk(), 'converge:A1': failG('A1'), ...all(['A2']) }
  const { out, labels, logs } = await run(body, { workItem: 'w', settings: SHARED, lanes }, replies)
  const A = out.lanes[0]
  assert(A.blocked.map((b) => b.specId).join() === 'A1' && !('A2' in A.converge), JSON.stringify(A))
  assert(A.notRun.join() === 'A3' && !labels.includes('lane:A') && !labels.some((l) => l.startsWith('fix:')), labels.join())
  assert(logs.includes('A2 converge result dropped: graded before A1 was blocked'), JSON.stringify(logs))
  assert(out.skipped.map((s) => s.lane).join() === 'B', JSON.stringify(out.skipped))
})

await scenario('shared/8: a null or mismatched result mid-chunk before a later fail -> blocked, no fix', async () => {
  for (const bad of [null, pass('A9')]) {
    const replies = { 'suite:A:1': suiteOk(), ...all(['A1']), 'converge:A2': bad, 'converge:A3': failG('A3') }
    const { out, labels } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, replies)
    const A = out.lanes[0]
    assert(A.blocked.map((b) => b.specId).join() === 'A2' && !labels.some((l) => l.startsWith('fix:')), JSON.stringify([bad, A.blocked, labels]))
    assert(A.converge.A1.result === 'pass' && !('A3' in A.converge), JSON.stringify(A.converge))
  }
})

await scenario('shared/9: untestable then fail in one chunk -> untestable kept, fix for the failing spec', async () => {
  const unt = { specId: 'A1', criteria: [crit('untestable')], outOfScope: [] }
  const replies = { 'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), 'converge:A1': unt, 'converge:A2': (n) => (n === 1 ? failG('A2') : pass('A2')), 'fix:A2:1': fixOk('A2') }
  const { out, labels } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(2)] }, replies)
  const A = out.lanes[0]
  assert(labels.includes('fix:A2:1') && labels.filter((l) => l === 'converge:A1').length === 1, labels.join())
  assert(A.untestable.join() === 'A1' && A.converge.A2.result === 'pass' && !A.finished, JSON.stringify(A))
})

await scenario('fallback/1: suite null, dirty, no HEAD, or a missing run -> one at a time, no shared block, one log line with the reason', async () => {
  const cases = [
    [null, 'no result'],
    [suiteOk({ dirty: true }), 'uncommitted changes in the tree'],
    [suiteOk({ head: '' }), 'no HEAD in the result'],
    [suiteOk({ runs: [run1('test')] }), 'no analyze run'],
    [suiteOk({ runs: [run1('test'), run1('analyze', null)] }), 'analyze run has no exit code'],
    [suiteOk({ runs: [run1('test', 0, { command: 'tests/other.sh' }), run1('analyze')] }), 'test run names another command'],
    [suiteOk({ runs: [run1('test', 0, { log: `/repo/.git/speclane/suite/w/A/${'b'.repeat(12)}-test.log` }), run1('analyze')] }), "test log is not this round's"],
    [suiteOk({ runs: [run1('test', 0, { log: `/repo/.git/speclane/suite/w/B/${HEAD.slice(0, 12)}-test.log` }), run1('analyze')] }), "test log is not this round's"],
    [suiteOk({ runs: [run1('test', 0, { log: 'relative/x-test.log' }), run1('analyze')] }), "test log is not this round's"],
  ]
  {
    // every shared command skipped by its `when`: nothing shared, so no parallel graders
    const settings = { commands: { test: { run: 'tests/run.sh', when: 'tests/ changed' } } }
    const st = { head: HEAD, dirty: false, runs: [run1('test', null, { skipped: true, log: null })] }
    const { maxActive, logs } = await run(body, { workItem: 'w', settings, lanes: [committedLane(3)] }, { 'suite:A:1': st, ...all(ids(3)) }, { delays: slow(3) })
    assert(maxActive === 1 && logs.includes('Lane A: shared suite unavailable (test skipped by its condition); grading one at a time'), JSON.stringify([maxActive, logs]))
  }
  for (const [st, why] of cases) {
    const { calls, maxActive, logs } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, { 'suite:A:1': st, ...all(ids(3)) }, { delays: slow(3) })
    assert(maxActive === 1 && graders(calls).every((g) => !g.prompt.includes('Shared suite')), `${why}: maxActive ${maxActive}`)
    assert(logs.includes(`Lane A: shared suite unavailable (${why}); grading one at a time`), JSON.stringify([why, logs]))
  }
})

await scenario('fallback/2: worker stopped mid-lane -> its committed specs are graded one at a time with no suite run', async () => {
  const lanes = [lane('A', [spec('A1'), spec('A2'), spec('A3')])]
  const replies = { 'lane:A': worker('A', ['A1', 'A2'], { failedAt: 'A3', failure: 'tests red' }), ...all(ids(2)) }
  const { labels, maxActive, logs } = await run(body, { workItem: 'w', settings: SHARED, lanes }, replies, { delays: slow(2) })
  assert(labels.join() === 'lane:A,converge:A1,converge:A2' && maxActive === 1, JSON.stringify([labels, maxActive]))
  assert(logs.includes('Lane A: worker stopped at A3; grading one at a time without a shared suite'), JSON.stringify(logs))
})

await scenario('red/1: a shared command exits non-zero -> graders one at a time, each with the red-round block', async () => {
  const st = suiteOk({ runs: [run1('test', 1), run1('analyze')] })
  const { calls, maxActive, logs } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, { 'suite:A:1': st, ...all(ids(3)) }, { delays: slow(3) })
  assert(maxActive === 1, 'maxActive ' + maxActive)
  assert(graders(calls).every((g) => g.prompt.includes('round: shared-red') && g.prompt.includes('you are the only grader running')), 'red block')
  assert(logs.some((l) => l.includes('shared suite red at aaaaaaa (test exit 1)')), JSON.stringify(logs))
})

await scenario('graders cap: invalid maxParallelGraders (0, "4", 2.5) -> default 4', async () => {
  for (const cap of [0, '4', 2.5]) {
    const { maxActive } = await run(body, { workItem: 'w', settings: { ...SHARED, maxParallelGraders: cap }, lanes: [committedLane(6)] }, { 'suite:A:1': suiteOk(), ...all(ids(6)) }, { delays: slow(6) })
    assert(maxActive === 4, `cap ${JSON.stringify(cap)}: maxActive ${maxActive}`)
  }
})

await scenario('graderModel: the suite agent gets it too', async () => {
  const { calls } = await run(body, { workItem: 'w', settings: { ...SHARED, graderModel: 'm-x' }, lanes: [committedLane(1)] }, { 'suite:A:1': suiteOk(), ...all(ids(1)) })
  assert(calls.find((c) => c.label === 'suite:A:1').opts.model === 'm-x', 'suite model')
})

await scenario('fresh + pre: committed specs and the worker\'s specs each get their own suite round', async () => {
  const lanes = [lane('A', [spec('A1', 'committed', ['s1']), spec('A2'), spec('A3')])]
  const replies = { 'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), 'lane:A': worker('A', ['A2', 'A3']), ...all(ids(3)) }
  const { labels, out } = await run(body, { workItem: 'w', settings: SHARED, lanes }, replies)
  assert(labels.join() === 'suite:A:1,converge:A1,lane:A,suite:A:2,converge:A2,converge:A3', labels.join())
  assert(out.lanes[0].finished, 'not finished')
})

await scenario('shared/10: a compound shared command is grouped, so every part is logged and judged', async () => {
  const settings = { commands: { test: 'make a; make b && make c' } }
  const { calls } = await run(body, { workItem: 'w', settings, lanes: [committedLane(1)] }, { 'suite:A:1': null, ...all(ids(1)) })
  const sp = calls.find((c) => c.label === 'suite:A:1').prompt
  assert(sp.includes('{ echo "SPECLANE_HEAD=$(git rev-parse HEAD)"; ( make a; make b && make c ); } > "$L" 2>&1; echo "SPECLANE_EXIT=$?"'), sp)
})

await scenario('shared/11: after a fix, a suite result whose HEAD is not the fix commit is not shared', async () => {
  const fixSha = 'b'.repeat(40)
  const replies = {
    'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), ...all(['A2', 'A3']),
    'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A1', fixSha),
  }
  const { logs, out } = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, replies)
  assert(logs.includes('Lane A: shared suite unavailable (HEAD aaaaaaa is not the latest fix commit bbbbbbb); grading one at a time'), JSON.stringify(logs))
  assert(out.lanes[0].finished, 'not finished')
  const newestFirst = { ...replies, 'fix:A1:1': { ...fixOk('A1'), commits: [fixSha, 'c'.repeat(40)] } }
  const good0 = { ...newestFirst, 'suite:A:2': suiteOk({ head: fixSha, runs: ['test', 'analyze'].map((k) => run1(k, 0, { log: `/repo/.git/speclane/suite/w/A/${fixSha.slice(0, 12)}-${k}.log` })) }) }
  const r0 = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, good0)
  assert(r0.logs.filter((l) => l.includes('shared suite green')).length === 2, 'newest-first fix commits: ' + JSON.stringify(r0.logs))
  const good = { ...replies, 'suite:A:2': suiteOk({ head: fixSha, runs: ['test', 'analyze'].map((k) => run1(k, 0, { log: `/repo/.git/speclane/suite/w/A/${fixSha.slice(0, 12)}-${k}.log` })) }) }
  const r2 = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, good)
  assert(r2.logs.filter((l) => l.includes('shared suite green')).length === 2, JSON.stringify(r2.logs))
})

await scenario('shared/12: a grader that throws in a green round is a null result (blocked), even alone in its chunk', async () => {
  const replies = { 'suite:A:1': suiteOk(), ...all(['A1', 'A2']), 'converge:A3': () => { throw new Error('boom') } }
  const { out } = await run(body, { workItem: 'w', settings: { ...SHARED, maxParallelGraders: 2 }, lanes: [committedLane(3)] }, replies)
  const A = out.lanes[0]
  assert(A.blocked.length === 1 && A.blocked[0].specId === 'A3' && /returned no result/.test(A.blocked[0].reason), JSON.stringify(A.blocked))
})

await scenario('shared/13: a shared-round grader prompt is the legacy prompt plus the shared block, nothing else', async () => {
  const legacy = await run(body, { workItem: 'w', settings: { ...SHARED, maxParallelGraders: 1 }, lanes: [committedLane(3)] }, all(ids(3)))
  const shared = await run(body, { workItem: 'w', settings: SHARED, lanes: [committedLane(3)] }, { 'suite:A:1': suiteOk(), ...all(ids(3)) })
  for (const id of ids(3)) {
    const a = legacy.calls.find((c) => c.label === `converge:${id}`).prompt.split('\n')
    const b = shared.calls.find((c) => c.label === `converge:${id}`).prompt.split('\n')
    const kept = b.filter((ln) => !ln.startsWith('Shared suite (round:') && !ln.startsWith('- test `') && !ln.startsWith('- analyze `') && !ln.startsWith('Other graders run at the same time'))
    assert(kept.join('\n') === a.join('\n'), `${id}:\n${kept.join('\n')}\n---\n${a.join('\n')}`)
  }
})

await scenario('shared/14: two wave lanes converge at once with their own suite labels, log folders and groups', async () => {
  const la = { ...committedLane(2, 'A'), workspace: '/wt/w/A' }
  const lb = { ...committedLane(2, 'B'), workspace: '/wt/w/B' }
  const stB = suiteOk({ runs: ['test', 'analyze'].map((k) => run1(k, 0, { log: `/repo/.git/speclane/suite/w/B/${HEAD.slice(0, 12)}-${k}.log` })) })
  const replies = { 'suite:A:1': suiteOk(), 'suite:B:1': stB, ...all(ids(2, 'A')), ...all(ids(2, 'B')) }
  const { out, calls, logs } = await run(body, { workItem: 'w', mode: 'wave', settings: { ...SHARED, maxParallelLanes: 2 }, lanes: [la, lb] }, replies, { delays: { 'suite:A:1': 10, 'suite:B:1': 10 } })
  const sa = calls.find((c) => c.label === 'suite:A:1')
  const sb = calls.find((c) => c.label === 'suite:B:1')
  assert(sb.start < sa.end, 'suites did not overlap')
  assert(sa.prompt.includes('/speclane/suite/w/A/') && sb.prompt.includes('/speclane/suite/w/B/') && sa.opts.phase !== sb.opts.phase, 'folders or groups')
  assert(logs.filter((l) => l.includes('shared suite green')).length === 2 && out.lanes.every((x) => x.finished), JSON.stringify(logs))
})

await scenario('equivalence: 400 random lanes give the same return and fix calls with one grader at a time and with a green shared suite', async () => {
  let seed = 7
  const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff)
  const okSuite = { head: HEAD, dirty: false, runs: [{ kind: 'test', command: 't', log: `/r/speclane/suite/w/A/${HEAD.slice(0, 12)}-test.log`, exitCode: 0, skipped: false }] }
  const replies = (n, table) => {
    let ver = 0
    const ids_ = Array.from({ length: n }, (_, i) => `A${i + 1}`)
    const rep = {}
    for (const id of ids_) {
      rep[`converge:${id}`] = () => {
        const key = `${id}@${ver}`
        if (!(key in table)) {
          const x = rnd()
          table[key] = x < 0.55 ? pass(id)
            : x < 0.65 ? { specId: id, criteria: [crit('untestable')], outOfScope: [] }
            : x < 0.7 ? null
            : x < 0.73 ? pass('ZZ')
            : x < 0.78 ? { specId: id, criteria: [crit('pass')], outOfScope: ['p'] }
            : failG(id, rnd() < 0.5 ? ids_[Math.floor(rnd() * n)] : null)
        }
        return table[key]
      }
      for (let k = 1; k <= 3; k++) {
        rep[`fix:${id}:${k}`] = () => {
          const key = `fix:${id}:${k}@${ver}`
          if (!(key in table)) table[key] = rnd() < 0.1
          if (table[key]) return { specId: id, ok: false, commits: [], failure: 'x', deviations: [] }
          ver++
          return fixOk(id, `f${ver}`)
        }
      }
    }
    for (let k = 1; k <= 12; k++) rep[`suite:A:${k}`] = okSuite
    return rep
  }
  // Fix shas are `f<n>` (not hex), so no fix-commit HEAD check applies and every round after a fix is shared too.
  let diffs = 0
  let sharedRounds = 0
  for (let i = 0; i < 400; i++) {
    const n = 1 + Math.floor(rnd() * 7)
    const specs = Array.from({ length: n }, (_, j) => spec(`A${j + 1}`, 'committed', [`s${j}`], Math.floor(rnd() * 3)))
    const table = {}
    const outs = []
    for (const cap of [1, 2 + Math.floor(rnd() * 4)]) {
      const res = await run(body, { workItem: 'w', settings: { commands: { test: 't' }, maxParallelGraders: cap }, lanes: [lane('A', specs)] }, replies(n, table), { delays: {} })
      outs.push(JSON.stringify(res.out) + '|' + res.labels.filter((l) => l.startsWith('fix:')).join())
      if (cap > 1) sharedRounds += res.logs.filter((l) => l.includes('shared suite green')).length
      if (cap > 1) assert(!res.logs.some((l) => l.includes('shared suite unavailable')), 'a cap>1 round fell back: ' + JSON.stringify(res.logs))
    }
    if (outs[0] !== outs[1]) diffs++
  }
  assert(diffs === 0, `${diffs} lanes differ`)
  assert(sharedRounds >= 400, `only ${sharedRounds} shared rounds: the cap>1 runs did not exercise shared mode`)
})

// ---------------------------------------------------------------- sections: created up front, implement + converge per lane
const sectionsBeforeAgents = (order) => {
  const first = order.findIndex((o) => o.kind === 'agent')
  return first === -1 || order.slice(first).every((o) => o.kind === 'agent')
}

await scenario('sections: serial lanes get implement + converge sections in planned order, all before the first agent', async () => {
  const lanes = [lane('C', [spec('C1')]), lane('B', [spec('B1')], ['A']), lane('A', [spec('A1')])]
  const replies = { 'lane:A': worker('A', ['A1']), 'lane:B': worker('B', ['B1']), 'lane:C': worker('C', ['C1']), ...all(['A1', 'B1', 'C1']) }
  const { phases, order, labels } = await run(body, { workItem: 'w', lanes }, replies)
  const want = ['Lane C · implement', 'Lane C · converge', 'Lane A · implement', 'Lane A · converge', 'Lane B · implement', 'Lane B · converge']
  assert(phases.join('|') === want.join('|'), JSON.stringify(phases))
  assert(sectionsBeforeAgents(order) && order[0].kind === 'phase', JSON.stringify(order))
  assert(labels.join() === 'lane:C,converge:C1,lane:A,converge:A1,lane:B,converge:B1', labels.join())
})

await scenario('sections: the implement section names the specs by title', async () => {
  const lanes = [lane('A', [{ ...spec('A1'), title: 'Config keys' }, { ...spec('A2'), title: 'Lane helper' }])]
  const { phases } = await run(body, { workItem: 'w', lanes }, { 'lane:A': worker('A', ['A1', 'A2']), ...all(['A1', 'A2']) })
  assert(phases.join('|') === 'Lane A · implement · Config keys → Lane helper|Lane A · converge', JSON.stringify(phases))
})

await scenario('sections: pipelineHeader is the first section; missing, empty or not a string -> no header', async () => {
  const lanes = [lane('A', [spec('A1')])]
  const replies = { 'lane:A': worker('A', ['A1']), ...all(['A1']) }
  const header = '✓ spec 25m · ▶ execute · · finalize'
  const r = await run(body, { workItem: 'w', lanes, pipelineHeader: header }, replies)
  assert(r.phases.join('|') === `${header}|Lane A · implement|Lane A · converge` && r.order[0].title === header, JSON.stringify(r.order))
  for (const pipelineHeader of [undefined, '', 42, null, ['x'], { t: 'x' }]) {
    const { phases } = await run(body, { workItem: 'w', lanes, ...(pipelineHeader === undefined ? {} : { pipelineHeader }) }, replies)
    assert(phases.join('|') === 'Lane A · implement|Lane A · converge', JSON.stringify([pipelineHeader, phases]))
  }
  const long = 'x'.repeat(78) + '🚀🚀🚀'
  const { phases } = await run(body, { workItem: 'w', lanes, pipelineHeader: long }, replies)
  assert(Array.from(phases[0]).length === 80 && phases[0] === 'x'.repeat(78) + '🚀🚀', JSON.stringify(phases[0]))
})

await scenario('sections: workers run in implement; suite, converge and fix agents run in converge', async () => {
  const lanes = [lane('A', [spec('A1'), spec('A2')]), lane('B', [spec('B1')], ['A'])]
  const replies = {
    'lane:A': worker('A', ['A1', 'A2']), 'lane:B': worker('B', ['B1']),
    'converge:A1': (n) => (n === 1 ? failG('A1') : pass('A1')), 'fix:A1:1': fixOk('A1'), ...all(['A2', 'B1']),
    'suite:A:1': suiteOk(), 'suite:A:2': suiteOk(), 'suite:B:1': suiteOk(),
  }
  const { calls, phases } = await run(body, { workItem: 'w', settings: SHARED, lanes }, replies)
  const kinds = new Set(calls.map((c) => c.label.split(':')[0]))
  assert(['lane', 'suite', 'converge', 'fix'].every((k) => kinds.has(k)), [...kinds].join())
  for (const c of calls) {
    const name = c.label.split(':')[1]
    const want = c.label.startsWith('lane:') ? `Lane ${name} · implement` : `Lane ${name.replace(/\d+$/, '')} · converge`
    assert(c.opts.phase === want && phases.includes(want), `${c.label} in ${c.opts.phase}`)
  }
})

await scenario('sections: a lane that never runs keeps its sections, with no agents in them', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')], ['A'])]
  const replies = { 'lane:A': worker('A', ['A1']), 'converge:A1': failG('A1'), 'fix:A1:1': fixOk('A1'), 'fix:A1:2': fixOk('A1') }
  const { out, phases, calls } = await run(body, { workItem: 'w', lanes }, replies)
  assert(out.lanes[0].blocked.length === 1 && out.skipped.some((x) => x.lane === 'B'), JSON.stringify(out))
  assert(phases.join('|') === 'Lane A · implement|Lane A · converge|Lane B · implement|Lane B · converge', JSON.stringify(phases))
  assert(!calls.some((c) => c.opts.phase.startsWith('Lane B')), 'an agent ran in lane B')
})

await scenario('sections: a lane skipped up front for a missing dependency gets no sections', async () => {
  const lanes = [lane('A', [spec('A1')]), lane('B', [spec('B1')], ['X']), lane('C', [spec('C1')])]
  const replies = { 'lane:A': worker('A', ['A1']), 'lane:C': worker('C', ['C1']), ...all(['A1', 'C1']) }
  const { phases, order } = await run(body, { workItem: 'w', lanes }, replies)
  assert(phases.join('|') === 'Lane A · implement|Lane A · converge|Lane C · implement|Lane C · converge', JSON.stringify(phases))
  assert(sectionsBeforeAgents(order), JSON.stringify(order))
})

await scenario('sections: wave lanes get their sections in input order before any agent runs', async () => {
  const lanes = [lane('D', [spec('D1')]), lane('E', [spec('E1')]), lane('F', [spec('F1')], ['D'])]
  const replies = { 'lane:D': worker('D', ['D1']), 'lane:E': worker('E', ['E1']), ...all(['D1', 'E1']) }
  const { phases, order } = await run(body, { workItem: 'w', mode: 'wave', lanes, pipelineHeader: 'H' }, replies)
  assert(phases.join('|') === 'H|Lane D · implement|Lane D · converge|Lane E · implement|Lane E · converge', JSON.stringify(phases))
  assert(sectionsBeforeAgents(order) && order[0].kind === 'phase', JSON.stringify(order))
})

// ---------------------------------------------------------------- before/after: only section names changed
await scenario('before/after: every scenario dispatches the same agents and returns the same result as before sections', async () => {
  let src
  try {
    src = execFileSync('git', ['show', `${BASELINE}:workflows/execute.js`], { cwd: new URL('../..', import.meta.url), encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
  } catch {
    console.log(`SKIP before/after: ${BASELINE.slice(0, 7)} is not in this clone (shallow checkout?)`)
    return
  }
  const before = load('execute.js', src).body
  assert(recorded.length > 400, `only ${recorded.length} runs recorded`)
  let i = 0
  for (const rec of recorded) {
    i++
    const replay = new Proxy({}, { get: (_, k) => (n) => clone((rec.given[k] || [])[n - 1]) })
    const res = await runNow(before, clone(rec.args), replay, rec.opts)
    const calls = dispatch(res.calls)
    assert(calls.length === rec.calls.length && calls.every((c, k) => c === rec.calls[k]), `run ${i}: dispatch differs\n${calls.join('\n')}\n---\n${rec.calls.join('\n')}`)
    assert(JSON.stringify(res.out) === rec.out, `run ${i}: return differs\n${JSON.stringify(res.out)}\n---\n${rec.out}`)
  }
})

summary('execute.test.mjs')
