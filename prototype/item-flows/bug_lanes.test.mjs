// Prototype: does the test-first bug flow (ADR-0004 revision 3) run on today's execute-lanes
// with no workflow changes? And what does a chore lane need to converge on Sonnet?
// Uses the repo's stub harness against workflows/execute.js as it is on this branch.
// Run: node prototype/item-flows/bug_lanes.test.mjs
import { load, run, scenario, assert, summary, crit, pass, failG, worker, fixOk, spec, lane } from '../../tests/workflow/harness.mjs'

const { body } = load('execute.js')
// A bug item: lane A = SPEC-001 (regression test only), lane B = SPEC-002 (the fix), B depends on A.
const bugLanes = () => [lane('A', [spec('SPEC-001')]), lane('B', [spec('SPEC-002')], ['A'])]

await scenario('test-first bug: lane A converges (test fails at HEAD) before lane B implements the fix', async () => {
  const replies = { 'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': pass('SPEC-001'), 'lane:B': worker('B', ['SPEC-002']), 'converge:SPEC-002': pass('SPEC-002') }
  const { out, labels, maxActive } = await run(body, { workItem: '42-date-filter', lanes: bugLanes() }, replies)
  assert(labels.join() === 'lane:A,converge:SPEC-001,lane:B,converge:SPEC-002', labels.join())
  assert(maxActive === 1 && out.lanes.every((l) => l.finished), JSON.stringify(out))
})

await scenario('test-first bug: a regression test that already passes (no bug caught) blocks lane A, and the fix never runs', async () => {
  // The grader runs SPEC-001's acceptance command "exits non-zero with <assertion>": it exits 0 -> fail.
  const noRepro = { specId: 'SPEC-001', criteria: [crit('fail', '`pnpm vitest -t "filters by date"` exits non-zero')], outOfScope: [] }
  const replies = { 'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': noRepro, 'fix:SPEC-001:1': fixOk('SPEC-001'), 'fix:SPEC-001:2': fixOk('SPEC-001') }
  const { out, labels } = await run(body, { workItem: '42-date-filter', lanes: bugLanes() }, replies)
  assert(!labels.includes('lane:B'), 'fix lane ran on top of a test that catches nothing: ' + labels.join())
  assert(out.lanes[0].blocked[0]?.specId === 'SPEC-001', JSON.stringify(out.lanes[0].blocked))
  assert(out.skipped.some((s) => s.lane === 'B'), JSON.stringify(out.skipped))
})

await scenario('test-first bug: the fix lane re-checks only SPEC-002; SPEC-001 (now passing at HEAD) is not re-graded', async () => {
  // Converge re-grades later lane-mates in the SAME lane after a fix round. SPEC-001 sits in lane A, so a
  // fix round in lane B can't drag it back, which matters because its "fails" criterion is false after the fix.
  const replies = {
    'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': pass('SPEC-001'),
    'lane:B': worker('B', ['SPEC-002']), 'converge:SPEC-002': (n) => (n === 1 ? failG('SPEC-002') : pass('SPEC-002')), 'fix:SPEC-002:1': fixOk('SPEC-002'),
  }
  const { labels } = await run(body, { workItem: '42-date-filter', lanes: bugLanes() }, replies)
  assert(labels.filter((l) => l === 'converge:SPEC-001').length === 1, labels.join())
})

await scenario('GAP (chore on Sonnet): a sonnet-worker lane still converges on the grader model; no per-lane grader exists', async () => {
  const replies = { 'lane:A': worker('A', ['SPEC-001']), 'converge:SPEC-001': pass('SPEC-001') }
  const { calls } = await run(body, { workItem: 'bump-eslint', lanes: [lane('A', [spec('SPEC-001')], [], 'sonnet')], settings: { graderModel: 'claude-opus-4-6' } }, replies)
  const c = calls.find((x) => x.label === 'converge:SPEC-001').opts
  assert(c.model === 'claude-opus-4-6', 'expected today\'s behaviour (global graderModel): ' + JSON.stringify(c.model))
  // => R11 ("no grader-model call for chores") needs a lane property, e.g. `grader: 'sonnet'`, read in convergeSpecs.
})

summary('bug_lanes.test.mjs')
