import assert from 'node:assert/strict'
import { execFile, spawn } from 'node:child_process'
import { once } from 'node:events'
import { createServer } from 'node:http'
import { promisify } from 'node:util'
import { createHash } from 'node:crypto'
import { mkdir, mkdtemp, readFile, rm, stat, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { test, type TestContext } from 'node:test'
import { createFauxCore, fauxAssistantMessage, fauxToolCall, getCurrentTools, type TranscriptContext } from '@earendil-works/pi-ai'
import { SessionManager } from '@earendil-works/pi-coding-agent'
import { SeamController } from '../src/controller.js'
import { ToolProgress } from '../src/controlled/progress.js'
import { roleTools } from '../src/controlled/tools.js'
import type { Limits } from '../src/controlled/budget.js'

const repository = fileURLToPath(new URL('../../../../', import.meta.url))
const python = process.env.SEAM_TEST_PYTHON || 'python3'
const json = (value: unknown) => fauxAssistantMessage(JSON.stringify(value))
const tool = (name: string, args: Parameters<typeof fauxToolCall>[1]) => fauxAssistantMessage(fauxToolCall(name, args), { stopReason: 'toolUse' })
const edit = (oldText: string, newText: string) => tool('edit', { path: 'sources/main.py', oldText, newText })
const submit = json({ action: 'submit' })
const stop = json({ action: 'stop', reason: 'no alternative' })
const spec = { name: 'test', definition: 'Toy', entry_point: 'sources/main.py::run', sources: [{ path: 'sources/main.py' }] }
const source = (marker: string) => 'def run(x):\n    return x + 1\nvariant = ' + JSON.stringify(marker) + '\n'
const initial = (marker: string) => [
  tool('write', { path: 'solution_spec.json', content: JSON.stringify(spec) }),
  tool('write', { path: 'sources/main.py', content: source(marker) }), submit,
]
const latest = ({ messages }: TranscriptContext) => JSON.stringify(messages.findLast(m => m.role !== 'system'))
const parse = async (path: string) => JSON.parse(await readFile(path, 'utf8'))
const lines = async (path: string) => (await readFile(path, 'utf8')).trim().split('\n').map(line => JSON.parse(line))
const hash = async (path: string) => createHash('sha256').update(await readFile(path)).digest('hex')

async function fixture(t: TestContext, scenario = 'repair', controlledBudget: Partial<Limits> = {}, defaultTimeoutSeconds = 45) {
  const root = await mkdtemp(join(tmpdir(), 'seam-test-controlled-'))
  const workspace = join(root, 'workspace')
  const kb = join(root, 'kb')
  await mkdir(workspace)
  await mkdir(join(kb, '.venv/bin'), { recursive: true })
  await writeFile(join(kb, 'scenario'), scenario)
  await writeFile(join(kb, 'pyproject.toml'), '[project]\n')
  const runtime = join(kb, '.venv/bin/python')
  await writeFile(runtime, `#!/bin/sh
case "$*" in
  *--version*) echo 'Python 3.12' ;;
  *is_available*) echo '{"torch_version":"2.6","torch_npu_version":"2.6","npu_available":true,"device_count":1,"device_names":["Ascend910B"],"apis":[]}' ;;
  *) echo 'True' ;;
esac
`, { mode: 0o755 })
  const script = await readFile(new URL('./fixtures/controlled_uv.py', import.meta.url), 'utf8')
  await writeFile(join(kb, 'uv'), '#!/usr/bin/env python3\n' + script, { mode: 0o755 })
  const variables = { PATH: kb + ':' + process.env.PATH, PYTHON: runtime,
    SEAM_ASCEND_DEVICE: scenario === 'auto' ? 'auto' : '0', SEAM_NPU_POOL: scenario === 'auto' ? '3' : '0',
    SEAM_NPU_POOL_DIR: join(root, 'pool'),
    SEAM_CONTROLLED_KB: join(root, 'missing.sqlite'), SEAM_OPERATOR_SHORT_TMP_ROOT: join(root, 'tmp') }
  const saved = Object.fromEntries(Object.keys(variables).map(name => [name, process.env[name]]))
  Object.assign(process.env, variables)
  await writeFile(join(workspace, 'definition.json'), JSON.stringify({ name: 'Toy', reference: 'def run(x): return x + 1' }))
  const workloads = Array.from({ length: 10 }, (_, i) => ({ uuid: 'case-0' + (30 + i), axes: { K: 30 + i } }))
  await writeFile(join(workspace, 'workload.jsonl'), workloads.map(w => JSON.stringify(w)).join('\n') + '\n')
  const faux = createFauxCore({ models: [{ id: 'qwen-fixture', contextWindow: 262144, reasoning: true }] })
  const model = { model: faux.getModel(), streamFn: faux.streamSimple }
  const runRoot = join(root, 'runs')
  const controller = new SeamController({ repository, python, runRoot, workflows: { controlled: 'src/workflow/npu_kernelbench_controlled.yaml' },
    roleTools, roleModels: { developer: model, oracle: model }, defaultTimeoutSeconds, maxPromptBytes: 1, controlledBudget })
  t.after(async () => {
    await controller.dispose()
    for (const [key, value] of Object.entries(saved)) {
      if (value === undefined) delete process.env[key]
      else process.env[key] = value
    }
    if (!process.env.SEAM_KEEP_CONTROLLED_TESTS) await rm(root, { recursive: true, force: true })
    else console.log('Test-only artifacts', root)
  })
  async function run() {
    await controller.run({ runId: 'fixture', workspace, workflow: 'controlled', context: {
      OPERATOR_TASK_DIR: workspace, OPERATOR_OUTPUT_DIR: root, OPERATOR_SOLUTION_PATH: join(workspace, 'solution.json'),
      OPERATOR_CONSTRAINTS: join(repository, 'docs/operator_constraints.example.json'), TARGET_SOC: 'Ascend910B3',
      KERNELBENCH_ROOT: kb, SOLUTION_TYPE: 'ascendc',
    } })
    const result = await controller.wait('fixture', 60000)
    assert.ok(result.status !== 'starting' && result.status !== 'running', 'Run did not terminate')
    const directory = join(runRoot, 'fixture', 'controlled')
    const decisions = await lines(join(directory, 'decisions.jsonl'))
    const state = result.state.controlled as any
    return { ...result, state, decisions, directory, details: JSON.stringify({ error: result.error, state, root }) }
  }
  return { root, workspace, kb, run, faux, controller }
}

test('Prepare opens an editable scaffold with complete cards and catches setup errors before compiling', async t => {
  const { run, faux, workspace } = await fixture(t)
  await writeFile(join(workspace, 'definition.json'), JSON.stringify({
    name: 'Toy', reference: 'def run(x): return torch.abs(x)', inputs: { x: {} }, outputs: { y: {} },
  }))
  const rows = [71, 112].map(n => ({ uuid: `u${n}`, inputs: { x: { type: 'random', dtype: 'float32', shape: [n] } } }))
  await writeFile(join(workspace, 'workload.jsonl'), rows.map(r => JSON.stringify(r)).join('\n'))
  let first: any
  const errors: string[] = []
  const manifest = { ...spec, sources: [...spec.sources, { path: 'sources/kernel.asc' }] }
  faux.setResponses([
    ctx => {
      first = JSON.parse(lastBody(ctx).split('\n').at(-2)!)
      return tool('edit', { path: 'sources/op_kernel/kernel.cpp', oldText: 'seam_kernel(', newText: 'draft_kernel(' })
    }, submit,
    ctx => { errors.push(lastBody(ctx)); return tool('write', { path: 'sources/kernel.asc', content: '// draft' }) },
    tool('write', { path: 'solution_spec.json', content: JSON.stringify({ ...manifest, build_method: 'ascend' }) }), submit,
    ctx => { errors.push(lastBody(ctx)); return tool('write', { path: 'solution_spec.json', content: JSON.stringify(manifest) }) },
    submit, ctx => { errors.push(lastBody(ctx)); return stop },
  ])
  const result = await run()
  assert.equal(first.route, 'develop')
  assert.equal(first.can_edit, true)
  assert.equal(first.scaffold.build_method, 'cmake')
  assert.equal(first.environment.target_soc, 'Ascend910B3')
  assert.deepEqual(first.specification.profile.inputs.x[0].dimension_ranges, [[71, 112]])
  assert.ok(first.knowledge.cards.some((c: any) => c.body.includes('DataCopyPad(')))
  assert.deepEqual(first.knowledge, (await parse(join(result.directory, 'research.json'))).knowledge)
  assert.match(first.sources['sources/op_host/host.cpp'], /TORCH_LIBRARY/)
  assert.doesNotMatch(JSON.stringify(first.sources), /torch\.abs|AscendC::Abs/)
  assert.match(await readFile(join(workspace, 'sources/op_kernel/kernel.cpp'), 'utf8'), /draft_kernel/)
  assert.match(errors[0]!, /SEAM_TODO.*op_kernel/)
  assert.match(errors[1]!, /spec.build_method.*ascend.*bisheng/)
  assert.match(errors[2]!, /bisheng.*kernel.asc/)
  assert.ok(errors.every(e => JSON.parse(e.split('\n').at(-2)!).knowledge === undefined))
  assert.equal(result.state.budget.builds, 40)
  assert.equal(result.decisions.filter(d => d.event === 'session').length, 1)
  assert.equal(result.decisions.filter(d => d.event === 'compile').length, 0)
})

test('empty lookups and blank or repeated writes give way to one investigation and an early submit hint', async t => {
  const { run, faux } = await fixture(t)
  const missing = { mode: 'symbol', query: 'NoSuchSeamApi' }
  const query = tool('lookup', missing)
  const blank = tool('write', { path: 'sources/unused.cpp', content: '  \n' })
  const notices: string[] = []
  let ticket: any
  faux.setResponses([
    fauxAssistantMessage([fauxToolCall('lookup', missing), fauxToolCall('lookup', { ...missing, query: 'MissingAlt' })], { stopReason: 'toolUse' }),
    query, ctx => { notices.push(lastBody(ctx)); return blank }, blank,
    ctx => { notices.push(lastBody(ctx)); return query }, query,
    ctx => {
      ticket = JSON.parse(lastBody(ctx).split('\n').at(-2)!)
      return json({ verdict: 'narrowed', evidence: ['card'], scope: 'input', finding: 'The card specifies the input format', next_check: 'verify the draft signature' })
    },
    ...initial('OK').slice(0, -1), ctx => { notices.push(lastBody(ctx)); return submit },
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(ticket.trigger, 'development_stalled')
  assert.match(notices[0]!, /consult/)
  assert.match(notices[1]!, /Two more/)
  assert.match(notices[2]!, /submit now/)
  assert.match(notices[2]!, /"action":"submit"/)
  const turns = result.decisions.filter(d => d.event === 'tool_turn')
  assert.deepEqual(turns.slice(0, 6).map(d => d.idle_turns), [1, 2, 3, 4, 5, 6])
  assert.deepEqual(turns.filter(d => d.signal).map(d => d.signal), ['no_new_evidence', 'no_new_evidence', 'submit_candidate'])
  const calls = result.decisions.filter(d => d.event === 'tool' && d.name === 'lookup')
  assert.equal(calls[0].id, calls[2].id)
  assert.ok(calls[2].repeated && calls[2].new_items === 0 && calls[2].returned_bytes < calls[0].returned_bytes)
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'developer').length, 1)
  assert.equal(result.decisions.filter(d => d.event === 'compile').length, 1)
})

test('two turns rewriting a ready draft request an action without auto-submitting or commissioning an oracle', async t => {
  const { run, faux } = await fixture(t)
  const same = () => tool('write', { path: 'sources/main.py', content: source('OK') })
  let hint = ''
  let names: string[] = []
  faux.setResponses([...initial('OK').slice(0,-1), same(), same(), ctx => {
    names = getCurrentTools(ctx.messages).map(t => t.name)
    hint = lastBody(ctx)
    return stop
  }])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.deepEqual(names, [])
  assert.match(hint, /unchanged files/)
  assert.equal(result.decisions.filter(d => d.signal === 'request_decision').length, 1)
  assert.ok(!result.decisions.some(d => d.role === 'oracle' || d.event === 'pack'))
})

test('the draft reminder counts only later tokens and defers to evidence, missing files and investigations', () => {
  const p = new ToolProgress()
  p.addGeneration(41_000)
  p.edited = true
  assert.equal(p.finish(false, false, true).signal, 'submit_candidate')
  p.addGeneration(15_999)
  p.edited = true
  assert.equal(p.checkSources, false)
  assert.equal(p.finish(false, false, true).signal, undefined)
  p.addGeneration(1)
  p.edited = true
  assert.equal(p.checkSources, true)
  p.note('new declaration')
  assert.equal(p.finish(false, false, true).signal, undefined)
  for (const [oracle, paused, ready] of [[true, false, true], [false, true, true], [false, false, false]] as const) {
    p.edited = true
    assert.equal(p.finish(oracle, paused, ready).signal, undefined)
  }
  p.edited = true
  const decision = p.finish(false, false, true)
  assert.equal(decision.signal, 'request_decision')
  assert.equal(decision.decision_delay_tokens, 16_000)
})

test('a long revision of a ready draft pauses tools once and lets the developer decline submission', async t => {
  const { run, faux } = await fixture(t)
  let hint = ''
  let names: string[] = []
  // The faux provider counts one output token per four characters.
  const revision = fauxAssistantMessage([{ type: 'thinking', thinking: 'a'.repeat(64_000) },
    fauxToolCall('edit', { path: 'sources/main.py', oldText: 'OK', newText: 'FIXED' })], { stopReason: 'toolUse' })
  faux.setResponses([...initial('OK').slice(0,-1), revision, ctx => {
    hint = lastBody(ctx)
    names = getCurrentTools(ctx.messages).map(t => t.name)
    return stop
  }])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.deepEqual(names, [])
  assert.match(hint, /since the draft was ready/)
  assert.equal(result.decisions.filter(d => d.signal === 'request_decision').length, 1)
  assert.ok(!result.decisions.some(d => d.role === 'oracle' || d.event === 'pack'))
})

test('a useful edit between identical writes preserves the tools and the normal workflow', async t => {
  const { run, faux } = await fixture(t)
  const same = (v: string) => tool('write', { path: 'sources/main.py', content: source(v) })
  let names: string[] = []
  faux.setResponses([...initial('OK').slice(0,-1), same('OK'), edit('OK','FIXED'), same('FIXED'), ctx => {
    names = getCurrentTools(ctx.messages).map(t => t.name)
    return submit
  }])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(names.includes('write') && names.includes('edit'))
  assert.ok(!result.decisions.some(d => d.signal === 'request_decision'))
})

test('evidence accepts exact prepared card names without reading arbitrary files or counting aliases twice', async t => {
  const { run, faux } = await fixture(t)
  const file = '02_datacopy_tail_alignment.md'
  const excerpts: string[] = []
  faux.setResponses([
    tool('evidence', { id: 'card', file }),
    ctx => { excerpts.push(lastBody(ctx, 'toolResult')); return tool('evidence', { id: 'research', file }) },
    ctx => { excerpts.push(lastBody(ctx, 'toolResult')); return tool('evidence', { id: 'research', file: '../' + file }) },
    stop,
  ])
  const result = await run()
  const knowledge = (await parse(join(result.directory, 'research.json'))).knowledge
  const expected = knowledge.cards.filter((c: any) => c.source_path === file)
  assert.ok(expected.length > 0)
  assert.deepEqual(JSON.parse(excerpts[0]!), { cards: expected })
  assert.equal(excerpts[1], excerpts[0])
  assert.equal(result.decisions.filter(d => d.event === 'tool_turn')[1].added, 0)
  assert.ok(result.decisions.some(d => d.event === 'denied' && /Unknown evidence file/.test(d.reason)))
})

test('rereading a supplied card and writing whitespace cannot renew a stalled investigation', async t => {
  const { run, faux } = await fixture(t)
  const reread = tool('lookup', { mode: 'example', query: 'DataCopyPad' })
  const unresolved = json({ verdict: 'unresolved', evidence: [], scope: 'draft', finding: 'Missing draft implementation', next_check: 'implement the kernel' })
  faux.setResponses([reread, reread, reread, reread, reread, reread, unresolved,
    tool('write', { path: 'sources/empty.cpp', content: ' \n' }), reread, reread, reread, reread, reread])
  const result = await run()
  assert.equal(result.state.reason, 'development_stalled', result.details)
  const first = result.decisions.find(d => d.event === 'tool' && d.name === 'lookup')
  const answer = await parse(join(result.directory, 'records', first.id + '.json'))
  assert.ok(answer.results.some((c: any) => c.body.includes('DataCopyPad(')))
  assert.equal(first.new_items, 0)
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'oracle').length, 1)
  assert.equal(result.decisions.filter(d => d.event === 'compile').length, 0)
})

test('a repair resets idle turns but does not make an initial SDK card new again', async t => {
  const { run, faux } = await fixture(t)
  const reread = tool('lookup', { mode: 'example', query: 'DataCopyPad' })
  faux.setResponses([...initial('BAD_CALL'), reread,
    tool('read', { path: 'workload.jsonl', offset: 30, limit: 30 }),
    edit('BAD_CALL', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const lookup = result.decisions.find(d => d.event === 'tool' && d.name === 'lookup')
  const answer = await parse(join(result.directory, 'records', lookup.id + '.json'))
  assert.ok(answer.results.length > 0 && !lookup.repeated)
  assert.equal(lookup.new_items, 0)
  const turns = result.decisions.filter(d => d.event === 'tool_turn' && d.seq > lookup.seq)
  assert.deepEqual(turns.slice(0, 2).map(d => d.idle_turns), [1, 0])
  assert.equal(result.decisions.filter(d => d.event === 'session').length, 1)
})

test('new pages allow continued research after a no-edit hint, without a forced investigation', async t => {
  const { run, faux } = await fixture(t)
  const page = (offset: number) => tool('read', { path: 'workload.jsonl', offset, limit: 30 })
  let hint = ''
  faux.setResponses([page(0), page(30), page(60), page(90), ctx => { hint = lastBody(ctx); return page(120) },
    page(150), page(180), ...initial('OK')])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.match(hint, /last 4 tool turns/)
  assert.match(hint, /compilable candidate/)
  assert.ok(!result.sessions.oracle)
  assert.equal(result.decisions.filter(d => d.signal === 'no_edit').length, 1)
  assert.ok(!result.decisions.some(d => d.signal === 'no_new_evidence'))
})

test('a Python syntax failure returns a precise location and source before any compiler runs', async t => {
  const { run, faux } = await fixture(t)
  let diagnostic = ''
  faux.setResponses([...initial('OK').slice(0, -1), edit('return x + 1', 'return x +'), submit,
    ctx => { diagnostic = lastBody(ctx); return edit('return x +', 'return x + 1') }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(result.decisions.some(d => d.reason === 'python_syntax_error' && d.after.can_edit))
  assert.match(diagnostic, /sources\/main.py/)
  assert.match(diagnostic, /return x \+.*\^.*SyntaxError/s)
  assert.match(diagnostic, /"line":\s*2/)
  assert.equal(result.decisions.filter(d => d.event === 'compile').length, 1)
})

for (const scenario of ['stream_fault', 'stream_drift']) {
  test('a candidate fault followed by reference errors requires a comparable fresh replay: ' + scenario, async t => {
    const { faux, run, kb } = await fixture(t, scenario)
    faux.setResponses([...scoped('STREAM_FAULT'), edit('STREAM_FAULT', 'FIXED'), submit])
    const result = await run()
    const trials = await lines(join(kb, 'executions.jsonl'))
    const replay = trials.filter(e => e.traces.includes('/diagnose-'))
    assert.equal(replay.length, 1, result.details)
    assert.deepEqual(replay[0].uuids, trials.find(e => e.traces.includes('/fast-')).uuids.slice(0, 1))
    assert.equal(replay[0].sync, 'async')
    const first = result.decisions.find(d => d.event === 'fast')
    assert.equal(first.after.route, scenario === 'stream_fault' ? 'develop' : 'full')
    assert.equal(trials.filter(e => e.operation === 'full').length, 2)
    assert.equal(result.status, 'complete', result.details)
  })
}

test('compiled worker repairs first error in the same session and publishes only after clean full verification', async t => {
  const { faux, run, workspace, kb } = await fixture(t)
  let sawError = false
  faux.setResponses([...initial('BAD_CALL'), context => {
    sawError = /no matching function/.test(latest(context)) && /SetHF32/.test(latest(context))
      && /requires bool argument/.test(latest(context)) && /bisheng/.test(latest(context))
    return edit('BAD_CALL', 'FIXED')
  }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(sawError)
  assert.equal(result.decisions.filter(d => d.event === 'session').length, 1)
  assert.deepEqual(result.decisions.filter(d => d.event === 'compile').map(d => d.after.route), ['develop', 'fast'])
  const evaluations = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full')
  assert.equal(evaluations.length, 2)
  assert.notEqual(evaluations[0].task, evaluations[1].task)
  assert.notEqual(evaluations[0].traces, evaluations[1].traces)
  assert.ok(evaluations[1].verify)
  for (const evaluation of evaluations) {
    const feedback = await parse(join(evaluation.traces, '../feedback.json'))
    assert.equal(feedback.schema, 'kernelbench.feedback.v1')
    assert.equal(feedback.metrics.operator_passed, true)
    assert.equal(await hash(feedback.artifacts.solution), result.state.candidate_sha256)
  }
  assert.equal(await hash(join(workspace, 'solution.json')), result.state.candidate_sha256)
  assert.equal((await parse(join(workspace, 'solution.json'))).sources[0].content, source('FIXED'))
  assert.equal(result.executionEngine, 'seam-pi')
  assert.equal(result.state.operator_passed, true)
  assert.equal(result.state.evidence.length, 2)
})

for (const [scenario, status, reason] of [
  ['partial', 'failed', 'invalid_evaluation'], ['duplicate', 'failed', 'invalid_evaluation'],
  ['nonzero', 'failed', 'invalid_evaluation'], ['environment_failure', 'blocked', 'evaluation_unavailable'],
  ['shared', 'failed', 'shared_input_false_pass'], ['unsupported', 'complete', 'verified_twice'],
  ['unsupported_build', 'complete', 'verified_twice'],
  ['independent_ok', 'complete', 'verified_with_independent_inputs'],
  ['independent_missing', 'blocked', 'independent_check_unavailable'],
  ['independent_seed', 'blocked', 'independent_input_mismatch'],
  ['independent_bytes', 'blocked', 'independent_input_mismatch'],
  ['independent_config', 'blocked', 'independent_input_mismatch'],
  ['independent_verify', 'blocked', 'independent_input_mismatch'],
  ['independent_no_full_metadata', 'complete', 'verified_with_independent_inputs'],
  ['independent_legacy_hash', 'complete', 'verified_with_independent_inputs'],
  ['independent_baseline_drift', 'blocked', 'independent_input_mismatch'],
  ['no_metadata', 'complete', 'verified_twice'],
] as const) {
  test('Controller independently checks full evidence: ' + scenario, async t => {
    const { run, faux, workspace, kb, root } = await fixture(t, scenario)
    faux.setResponses(initial('OK'))
    const result = await run()
    assert.equal(result.status, status, result.details)
    assert.equal(result.state.reason, reason, result.details)
    assert.deepEqual(result.decisions.filter(d => d.after.outcome === 'complete').map(d => d.event),
      status === 'complete' ? ['finish'] : [])
    const events = await lines(join(kb, 'executions.jsonl'))
    const full = events.filter(e => e.operation === 'full')
    if (['nonzero', 'partial'].includes(scenario)) assert.deepEqual(full.map(e => e.verify), [false, false])
    if (['environment_failure', 'duplicate'].includes(scenario)) assert.equal(full.length, 1)
    if (status !== 'complete') await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
    if (['duplicate', 'nonzero', 'shared'].includes(scenario)) {
      const raw = await parse(join(full[0].traces, '../feedback.json'))
      assert.equal(raw.metrics.operator_passed, true)
    }
    if (scenario === 'partial') assert.equal((await lines(full[0].traces)).length, 4)
    if (scenario === 'shared') {
      assert.equal(events.at(-1).operation, 'independent')
      assert.equal(result.state.counterexamples[0], 'case-038')
      assert.ok(result.state.best.version.snapshot.startsWith(root))
    }
    if (scenario.startsWith('independent_')) {
      const trial = events.at(-1)
      assert.equal(trial.operation, 'independent')
      assert.equal(trial.uuids.length, 10)
      assert.equal(full.length, 2)
      const needsBaseline = ['independent_no_full_metadata', 'independent_legacy_hash', 'independent_baseline_drift'].includes(scenario)
      assert.equal(result.state.evidence.length, needsBaseline ? 4 : 3)
      if (needsBaseline) {
        const baseline = events.at(-2)
        assert.match(baseline.traces, /input_baseline-/)
        assert.deepEqual(baseline.uuids, trial.uuids)
        assert.equal((await lines(baseline.traces))[0].provenance.device, (await lines(trial.traces))[0].provenance.device)
      }
      if (status === 'complete') assert.equal(await hash(join(workspace, 'solution.json')), result.state.candidate_sha256)
    }
    if (scenario === 'no_metadata') {
      const obs = await parse(join(full[0].traces, '../observation.json'))
      assert.ok(obs.rows[0].missing.includes('input_fingerprint'))
      assert.ok(obs.rows[0].missing.includes('library_id'))
    }
  })
}

for (const scenario of ['transient_crash', 'transient_verify', 'transient_host_timeout', 'transient_partial']) {
  test('a transient evaluator failure consumes budget and requires a fresh pair: ' + scenario, async t => {
    const { run, faux, kb } = await fixture(t, scenario, { fullSeconds: 2 })
    faux.setResponses(initial('OK'))
    const result = await run()
    assert.equal(result.status, 'complete', result.details)
    const full = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full')
    assert.deepEqual(full.map(e => e.verify), scenario === 'transient_verify'
      ? [false, true, false, true] : [false, false, true])
    assert.equal(new Set(full.map(e => e.task)).size, full.length)
    assert.equal(new Set(full.map(e => e.traces)).size, full.length)
    const retry = result.decisions.find(d => d.reason === 'retry_clean_full_pair')
    assert.ok(retry && retry.after.route === 'full' && retry.after.budget.builds === retry.before.budget.builds - 1)
    const evidence = await parse(join(result.directory, 'records', retry.evidence.at(-1) + '.json'))
    if (scenario === 'transient_host_timeout') assert.match(evidence.reason, /time allocation exhausted/)
    else if (scenario === 'transient_partial') assert.equal(evidence.rows.length, 4)
    else assert.equal(evidence.exit_code, scenario === 'transient_verify' ? 124 : 17)
    const accepted = await Promise.all(full.slice(-2).map(e => parse(join(e.traces, '../observation.json'))))
    assert.deepEqual(result.state.evidence, accepted.map(o => o.id))
    assert.ok(retry.evidence.every((id: string) => !result.state.evidence.includes(id)))
  })
}

test('revoked passes retain evidentiary value when the retry contradicts a full-only UUID', async t => {
  const { run, faux, workspace } = await fixture(t, 'retry_conflict')
  faux.setResponses([...initial('FLAKY'), edit('FLAKY', 'BYPASS'), stop])
  const result = await run()
  const retry = result.decisions.find(d => d.reason === 'retry_clean_full_pair')
  assert.equal(result.state.pause?.uuid, 'case-038', result.details)
  assert.equal(result.state.pause.evidence[1], retry.evidence[0])
  assert.equal(result.state.operator_passed, false)
  assert.ok(result.decisions.some(d => d.event === 'denied' && d.name === 'edit' && d.before.paused))
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

for (const builds of [5, 6]) {
  test('two full timeouts return to development and require a fresh passing pair with ' + builds + ' builds', async t => {
    const { run, faux, kb } = await fixture(t, 'fast_and_full_timeout', { fullSeconds: 2, probeSeconds: 2, builds })
    let feedback = ''
    faux.setResponses([...initial('STALL'), ctx => {
      feedback = latest(ctx)
      return edit('STALL', 'FIXED')
    }, submit])
    const result = await run()
    assert.equal(result.status, 'complete', result.details)
    const retry = result.decisions.find(d => d.reason === 'repeated_full_timeout')
    assert.ok(retry && retry.after.can_edit)
    assert.equal(new Set(retry.evidence).size, 2)
    assert.match(feedback, /full_timeouts/)
    assert.match(feedback, /Cause unknown/)
    assert.match(feedback, /last_phase/)
    const fast = result.decisions.find(d => d.reason === 'fast_timeout')
    const timeout = await parse(join(result.directory, 'records', fast.evidence[0] + '.json'))
    const marker = await parse(join(result.directory, timeout.probe.path))
    assert.deepEqual(timeout.probe.progress, { uuid: marker.uuid, last_phase: 'evaluation', verdict: null })
    for (const id of retry.evidence) {
      const event = await parse(join(result.directory, 'records', id + '.json'))
      assert.equal(event.action, 'full')
      assert.equal(event.candidate_sha256, retry.after.candidate_sha256)
      assert.ok(!result.state.evidence.includes(id))
    }
    assert.notEqual(result.state.candidate_sha256, retry.after.candidate_sha256)
    const full = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full')
    assert.deepEqual(full.map(e => e.verify), [false, false, false, true])
    assert.equal(new Set(full.map(e => e.traces)).size, 4)
    assert.equal(result.state.budget.builds, 0)
  })
}

for (const builds of [4, 6]) {
  test('two full timeouts cannot authorize re-evaluating unchanged code with ' + builds + ' builds', async t => {
    const { run, faux, workspace, kb } = await fixture(t, 'repeated_host_timeout', { fullSeconds: 2, builds })
    faux.setResponses([...initial('STALL'), edit('variant =', '# comment only\nvariant ='), submit])
    const result = await run()
    assert.equal(result.status, 'failed', result.details)
    assert.equal(result.state.reason, builds === 4 ? 'budget_exhausted' : 'repeated_evaluation_timeout')
    assert.equal((await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full').length, 2)
    await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
  })
}

test('a retry cannot spend the last build reserved for clean verification', async t => {
  const { run, faux, kb } = await fixture(t, 'transient_crash', { builds: 3 })
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.state.reason, 'budget_exhausted', result.details)
  assert.equal((await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full').length, 1)
})

test('auto leases select the same available device for diagnostics and each official process', async t => {
  const { run, faux, kb } = await fixture(t, 'auto')
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const events = await lines(join(kb, 'executions.jsonl'))
  assert.deepEqual(events.map(e => e.operation), ['probe', 'full', 'full'])
  const leases = await lines(join(result.directory, 'leases.jsonl'))
  assert.deepEqual(leases.map(l => [l.action, l.device]), [['fast', 3], ['full', 3], ['verify', 3]])
  for (const event of events) {
    const rows = await lines(event.traces)
    assert.ok(rows.length && rows.every(row => row.provenance.device === 3))
  }
})

test('auto mode skips a busy card for fast and full runs and retains the environment cooldown', async t => {
  const { run, faux, root } = await fixture(t, 'environment_failure')
  process.env.SEAM_ASCEND_DEVICE = 'auto'
  process.env.SEAM_NPU_POOL = '2,7'
  const holder = spawn(python, ['-c', [
    'from pathlib import Path',
    'import time,fcntl',
    'Path("pool").mkdir(exist_ok=True)',
    'fd = open("pool/card_2.lock", "w")',
    'fcntl.flock(fd, fcntl.LOCK_EX)',
    'print("locked", flush=True)',
    'time.sleep(30)',
  ].join('\n')], { cwd: root })
  t.after(() => { if (holder.exitCode === null) holder.kill() })
  await once(holder.stdout, 'data')
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'blocked', result.details)
  const leases = await lines(join(result.directory, 'leases.jsonl'))
  assert.deepEqual(leases.map(l => [l.action, l.device]), [['fast', 7], ['full', 7]])
  assert.equal((await parse(join(root, 'pool/card_7.cooldown'))).reason, 'kernel_eval_env_fault')
})

test('a new full-only counterexample reaches the developer as original evidence and becomes a fast regression', async t => {
  const { run, faux, kb } = await fixture(t)
  let received = ''
  faux.setResponses([...initial('NEW_BAD'), context => {
    received = latest(context)
    return edit('NEW_BAD', 'FIXED')
  }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.match(received, /Trace original: mismatch at K=38/)
  assert.match(received, /case-038/)
  assert.ok(!result.sessions.oracle)
  const trials = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'probe')
  assert.ok(!trials[0].uuids.includes('case-038'))
  assert.ok(trials[1].uuids.includes('case-038') && trials[1].uuids.includes('case-037'))
  assert.ok(result.decisions.every(d => !d.after.paused))
})
test('numeric mismatch with an empty log requests coordinate and both values via a diagnostic copy', async t => {
  const { run, faux } = await fixture(t)
  let report = ''
  faux.setResponses([...initial('MISSING_DETAIL'), context => { report = latest(context); return stop }])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.match(report, /coordinate.*actual.*reference/)
  assert.ok(result.decisions.some(d => d.reason === 'request_coordinate_and_both_values'))
})

const branch = { axis: 'K', op: '>=', value: 38 }
const scoped = (marker: string) => [...initial(marker).slice(0, -1), json({ action: 'submit', branches: [branch] })]
const comparison = (repeats = 2, uuid = 'case-038') => tool('compare_runs', {
  factor: 'blocking', uuid, prediction: 'only asynchronous execution fails',
  falsifier: 'a blocking failure refutes the prediction', repeats,
})
const consult = json({ action: 'consult', question: 'Does 038 require a predecessor?', criterion: 'Hold inputs and library constant' })
const resume = (sha: string, id: string, uuid = 'case-038') => json({ action: 'resume', candidate_sha256: sha, evidence_id: id,
  fix_direction: 'synchronization', repair: 'order the host submission on the current stream',
  regression: { uuid, sync: 'async' } })
function lastBody(ctx: TranscriptContext, role?: 'toolResult') {
  const message = role ? ctx.messages.findLast(m => m.role === role)! : ctx.messages.findLast(m => m.role !== 'system')!
  return typeof message.content === 'string' ? message.content : message.content.map(b => b.type === 'text' ? b.text : '').join('')
}

for (const scenario of ['verification', 'bare_verify']) {
  test('a valid verification failure revokes the original pass, investigates and permits a fresh repair: ' + scenario, async t => {
    const { run, faux, kb } = await fixture(t, scenario)
    let handoff = ''
    faux.setResponses([...initial('UNSTABLE'),
      ctx => {
        handoff = latest(ctx)
        return scenario === 'verification' ? comparison() : edit('UNSTABLE', 'FIXED')
      },
      ...(scenario === 'verification' ? [(ctx: TranscriptContext) => {
        const pair = JSON.parse(lastBody(ctx))
        return resume(pair.candidate_sha256, pair.id)
      }, edit('UNSTABLE', 'FIXED')] : []), submit])
    const result = await run()
    assert.equal(result.status, 'complete', result.details)
    assert.match(handoff, /revoked_full_pass/)
    assert.match(handoff, /clean rebuild failed at K=38/)
    const failed = result.decisions.find(d => d.event === 'verify' && d.after.paused)
    assert.equal(failed.after.pause.uuid, 'case-038')
    assert.equal(failed.after.pause.reason, scenario === 'verification' ? 'conflicting_observations' : 'comparison_pending')
    assert.ok(result.state.counterexamples.includes('case-038'))
    assert.ok(failed.evidence.every((id: string) => !result.state.evidence.includes(id)))
    assert.notEqual(failed.after.candidate_sha256, result.state.candidate_sha256)
    assert.equal(result.state.best.version.candidate_sha256, result.state.candidate_sha256)
    assert.ok(result.state.evidence.includes(result.state.best.evaluation))
    const events = await lines(join(kb, 'executions.jsonl'))
    assert.deepEqual(events.filter(e => e.operation === 'full').map(e => e.verify), [false, true, false, true])
    assert.ok(events.some(e => e.traces.includes(scenario === 'verification' ? '/regression-' : '/baseline-')))
  })
}

test('an incomparable library or input is released only with a valid new baseline', async t => {
  const { run, faux, kb } = await fixture(t)
  faux.setResponses([...scoped('INCOMPARABLE'), edit('INCOMPARABLE', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const baseline = result.decisions.find(d => d.event === 'baseline')
  assert.equal(baseline.reason, 'incomparable_original_replaced_by_valid_baseline')
  assert.equal(baseline.evidence.length, 4)
  const trials = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.traces.includes('/baseline-'))
  assert.equal(trials.length, 2)
  assert.ok(baseline.before.paused && !baseline.after.paused)
  assert.ok(!result.decisions.some(d => d.after.route === 'develop' && d.after.paused))
})

for (const scenario of ['bare_forward', 'bare_reverse']) {
  test('a full trace without provenance keeps the actual failing arm through release and replay: ' + scenario, async t => {
    const { run, faux, kb } = await fixture(t, scenario)
    const reverse = scenario === 'bare_reverse'
    const uuid = 'case-038'
    let pair: any
    faux.setResponses([...initial('PENDING'), comparison(), ctx => {
      pair = JSON.parse(lastBody(ctx))
      return resume(pair.candidate_sha256, pair.id)
    }, edit('PENDING', 'FIXED'), submit])
    const result = await run()
    assert.equal(result.status, 'complete', result.details)
    const diagnose = result.decisions.find(d => d.event === 'diagnose')
    const baseline = result.decisions.find(d => d.event === 'baseline')
    assert.equal(diagnose.after.pause.reason, 'comparison_pending')
    assert.deepEqual(baseline.evidence.slice(0, 2), diagnose.after.pause.evidence)
    assert.equal(baseline.evidence.length, 4)
    const record = (id: string) => parse(join(result.directory, 'records', id + '.json'))
    const raw = await record(baseline.evidence[0])
    const row = raw.rows.find((r: any) => r.uuid === uuid)
    assert.deepEqual([row.device, row.sync, row.library_id, row.input_fingerprint], [null, null, null, null])
    const [failed, passed] = await Promise.all(baseline.after.pause.evidence.map(record))
    assert.equal(failed.rows.find((r: any) => r.uuid === uuid).status, 'INCORRECT_NUMERICAL')
    assert.equal(passed.rows.find((r: any) => r.uuid === uuid).status, 'PASSED')
    assert.equal(pair.failed_evidence, pair.evidence[reverse ? 1 : 0])
    assert.equal(pair.applies_to_pause, true)
    const trials = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.traces.includes('/regression-'))
    assert.deepEqual(trials.map(e => e.sync), reverse ? ['blocking', 'async'] : ['async'])
    assert.ok(trials.every(e => e.uuids.length === 1 && e.uuids[0] === uuid))
  })
}

test('a second, different failure is supplemental evidence and does not invent a passing arm', async t => {
  const { run, faux } = await fixture(t, 'bare_two_failures')
  faux.setResponses([...initial('PENDING'), edit('PENDING', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(result.decisions.some(d => d.event === 'diagnose' && d.reason === 'repair_in_session'))
  assert.ok(!result.decisions.some(d => d.after.paused))
})

test('BatchMatmul-038: real tools cannot edit or replace while paused; a stable single-factor contrast enables review', async t => {
  const { run, faux, workspace, kb } = await fixture(t)
  // Ten public shape/dtype tuples only. No dataset, saved solution or score is needed.
  const cases = [
    [64, 528, 1056, 'bfloat16'], [60, 482, 963, 'float32'], [49, 785, 1571, 'float16'],
    [205, 411, 822, 'float16'], [84, 668, 1337, 'float16'], [215, 429, 858, 'bfloat16'],
    [244, 488, 976, 'float32'], [250, 500, 1000, 'float32'], [16, 1999, 3999, 'float32'],
    [44, 1424, 2848, 'float32'],
  ] as const
  const workloads = cases.map(([b, m, k, dtype], i) => ({ uuid: 'BatchMatmul-0' + (30 + i), axes: null,
    inputs: { A: { type: 'random', shape: [b, m, k], dtype }, B: { type: 'random', shape: [b, k, m], dtype } } }))
  await writeFile(join(workspace, 'definition.json'), JSON.stringify({ name: 'BatchMatmul', inputs: { A: {}, B: {} },
    reference: 'import torch\ndef run(A, B): return torch.bmm(A, B)' }))
  await writeFile(join(workspace, 'workload.jsonl'), workloads.map(w => JSON.stringify(w)).join('\n') + '\n')
  const uuid = 'BatchMatmul-038'
  const candidate = 'import torch\ndef run(A, B):\n    return torch.ops.cpp_extension_acs.ASYNC_BAD(A, B)\n'
  let evidence = ''
  let sha = ''
  const checks: string[] = []
  const denied = (context: TranscriptContext) => { checks.push(latest(context)); return tool('write', { path: 'solution.json', content: 'BAD' }) }
  faux.setResponses([
    tool('write', { path: 'solution_spec.json', content: JSON.stringify({ ...spec, definition: 'BatchMatmul' }) }),
    tool('write', { path: 'sources/main.py', content: candidate }), submit,
    ctx => {
      checks.push(latest(ctx))
      return tool('read', { path: '../kb/scenario' })
    },
    ctx => { checks.push(latest(ctx)); return edit('ASYNC_BAD', 'UNAUTHORIZED') }, denied,
    ctx => { checks.push(latest(ctx)); return tool('replay', { uuid, sync: 'blocking' }) },
    ctx => { checks.push(latest(ctx)); return submit },
    ctx => { checks.push(latest(ctx)); return resume('not-current', 'guess', uuid) },
    consult,
    ctx => {
      checks.push(getCurrentTools(ctx.messages).map(t => t.name).join(','))
      return comparison(2, uuid)
    },
    ctx => {
      const result = JSON.parse(lastBody(ctx))
      evidence = result.id
      sha = result.candidate_sha256
      checks.push(String(result.stable && result.comparable && result.fix_direction))
      return json({ verdict: 'narrowed', evidence: [evidence], scope: '038 singleton', finding: 'Only the singleton failed', next_check: 'async regression' })
    },
    ctx => { checks.push(latest(ctx)); return resume(sha, evidence, uuid) },
    edit('ASYNC_BAD', 'FIXED'), submit,
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details + JSON.stringify(checks).slice(-1000))
  assert.match(checks[0]!, /conflicting_observations/)
  assert.match(checks[1]!, /outside authorized scope/)
  assert.match(checks[2]!, /paused/)
  assert.match(checks[3]!, /paused/)
  assert.match(checks[4]!, /PASSED|failures/)
  assert.match(checks[5]!, /paused_submission_rejected/)
  assert.equal(checks[6], 'read,lookup,evidence,oracle_probe,compare_runs')
  assert.equal(checks[7], 'synchronization')
  assert.match(checks[8]!, /investigation_returned/)
  assert.ok(result.decisions.find(d => d.reason === 'resume_evidence_insufficient').after.paused)
  const unlocked = result.decisions.find(d => d.reason === 'controlled_contrast_authorized')
  assert.ok(unlocked.before.paused && !unlocked.after.paused)
  assert.ok(unlocked.evidence.includes(evidence))
  assert.equal(unlocked.resume.authorized, true)
  assert.deepEqual(unlocked.resume.regression, { uuid, sync: 'async' })
  assert.equal(result.decisions.filter(d => d.event === 'pack').length, 2)
  const contrast = await parse(join(result.directory, 'records', evidence + '.json'))
  assert.equal(contrast.measured.length, 4)
  assert.equal(contrast.applies_to_pause, true)
  assert.deepEqual(contrast.measured.map((r: any) => r.sync), ['async', 'blocking', 'async', 'blocking'])
  assert.equal(new Set(contrast.measured.map((r: any) => r.input_fingerprint)).size, 1)
  assert.equal(new Set(contrast.measured.map((r: any) => r.library_id)).size, 1)
  const trials = await lines(join(kb, 'executions.jsonl'))
  assert.ok(trials.some(e => e.traces.includes('/fast-') && e.uuids.includes(uuid) && e.sync === 'async'))
  const card = await parse(join(result.directory, 'card.json'))
  assert.deepEqual(card.cases[uuid].derived_axes, { M: 1999, K: 3999, N: 1999, B: 16 })
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), candidate.replace('ASYNC_BAD', 'FIXED'))
  assert.notEqual(result.sessions.oracle, result.sessions.developer)
})

test('progress is not cut off by the old stagnation threshold; the first repeated error commissions one investigation', async t => {
  const { faux, run } = await fixture(t)
  let tools: string[] = []
  faux.setResponses([
    ...initial('BAD_CALL'), edit('BAD_CALL', 'BAD_CALL v2'), submit,
    context => {
      tools = getCurrentTools(context.messages).map(t => t.name)
      return json({ verdict: 'unresolved', evidence: [], scope: 'compile', finding: 'The declaration is missing', next_check: 'check host declaration' })
    },
    edit('v2', 'revision_3'), submit, edit('revision_3', 'revision_4'), submit, edit('revision_4', 'revision_5'), submit,
    edit('BAD_CALL revision_5', 'FIXED'), submit,
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(tools.includes('lookup') && !tools.includes('write'))
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'oracle').length, 1)
  assert.equal(result.decisions.filter(d => d.event === 'compile').length, 6)
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'developer').length, 1)
  assert.ok(result.decisions.every(d => !d.after.paused))
})

test('new coordinates from a comparable supplemental replay postpone a repeated-failure investigation', async t => {
  const { run, faux } = await fixture(t)
  faux.setResponses([...initial('LATE_DETAIL V1'), edit('V1', 'V2'), submit, edit('LATE_DETAIL V2', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const supplemental = result.decisions.filter(d => d.event === 'diagnose')
  assert.equal(supplemental.length, 2)
  assert.equal(supplemental[1].progress.repeated, true)
  assert.equal(supplemental[1].progress.newDetails, true)
  assert.equal(result.sessions.oracle, undefined)
})

test('line and comment edits require a new freeze without counting as substantive changes', async t => {
  const { run, faux } = await fixture(t)
  faux.setResponses([...initial('BAD_CALL'), edit('variant =', '\n# retry\nvariant ='), submit,
    edit('BAD_CALL', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const builds = result.decisions.filter(d => d.event === 'compile')
  assert.equal(builds.length, 3)
  assert.notEqual(builds[0].after.candidate_sha256, builds[1].after.candidate_sha256)
  assert.equal(builds[1].progress.changed, false)
  assert.equal(builds[1].progress.repeated, true)
  assert.equal(result.sessions.oracle, undefined)
})

test('different consultation tickets are isolated; unreferenced conclusions never authorize a pass', async t => {
  const { faux, run } = await fixture(t)
  const seen: string[] = []
  let firstTicket = ''
  let firstRead = ''
  faux.setResponses([
    ...initial('NEW_BAD'), consult,
    ctx => {
      firstTicket = JSON.parse(lastBody(ctx).split('\n').at(-2)!).id
      return json({ verdict: 'unresolved', evidence: [], scope: 'private-first-answer', finding: 'The queue is not verified', next_check: 'consider the host queue' })
    },
    json({ action: 'consult', question: 'Does the precision branch apply?', criterion: 'Match the failed dtype' }),
    ctx => {
      seen.push(JSON.stringify(ctx.messages))
      return tool('evidence', { id: firstTicket })
    },
    ctx => {
      firstRead = lastBody(ctx)
      return json({ verdict: 'answered', evidence: [firstTicket], scope: 'trust-me', finding: 'An earlier ticket claimed a match', next_check: 'deliver' })
    },
    ctx => { seen.push(latest(ctx)); return stop },
  ])
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  assert.doesNotMatch(seen[0]!, /private-first-answer|Does 038 require a predecessor/)
  assert.match(firstTicket, /^commission-/)
  assert.ok(!seen[0]!.includes(firstTicket))
  assert.match(firstRead, /not in this commission/)
  assert.doesNotMatch(firstRead, /private-first-answer/)
  assert.doesNotMatch(seen[1]!, /trust-me/)
  assert.match(seen[1]!, /rejected_advice/)
  assert.ok(!result.decisions.some(d => d.reason === 'correct_evidence'))
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'oracle').length, 2)
  assert.equal(result.decisions.filter(d => d.event === 'prediction').length, 0)
})

for (const oracleTokens of [2048, 4096, null]) {
  test('a limited investigation stops tools only near its final thinking allowance: ' + oracleTokens, async t => {
    const { faux, run } = await fixture(t, 'repair', { oracleTokens, thinkingTokens: 1024 })
    let evidence = '', prompt = '', returned = ''
    const tools: string[][] = []
    faux.setResponses([...initial('BAD_CALL'), consult,
      ctx => {
        evidence = JSON.parse(lastBody(ctx).split('\n').at(-2)!).facts.id
        tools.push(getCurrentTools(ctx.messages).map(t => t.name))
        return tool('read', { path: 'sources/main.py' })
      },
      ctx => {
        tools.push(getCurrentTools(ctx.messages).map(t => t.name))
        prompt = latest(ctx)
        return json({ verdict: 'narrowed', scope: 'compiler', evidence: [evidence], finding: 'observed',
          next_check: 'verify declaration' })
      },
      ctx => { returned = lastBody(ctx); return edit('BAD_CALL', 'FIXED') }, submit])
    const result = await run()
    const limited = oracleTokens === 2048
    assert.equal(result.status, 'complete', result.details)
    assert.ok(tools[0]!.includes('read'))
    assert.deepEqual(tools[1], limited ? [] : tools[0])
    assert.equal(prompt.includes('Tools are paused'), limited)
    const prompts = result.decisions.filter(d => d.signal === 'request_finding')
    assert.equal(prompts.length, limited ? 1 : 0)
    if (limited) assert.equal(prompts[0].oracle_tokens_left, prompts[0].budget.oracleTokens)
    assert.equal(JSON.parse(returned.split('\n').at(-2)!).consultation.verdict, 'narrowed')
    assert.equal(result.decisions.filter(d => d.event === 'model_request' && d.role === 'oracle').length, 2)
  })
}

test('oracle contract corrections cannot silently drop a finding while fixing next_check', async t => {
  const { faux, run } = await fixture(t, 'repair', { oracleTokens: 4096 })
  const reply = { verdict: 'narrowed', scope: 'draft', next_check: 'verify declaration' }
  let id = '', advice: any
  const corrections: string[] = []
  faux.setResponses([...initial('BAD_CALL'), consult,
    ctx => {
      id = JSON.parse(lastBody(ctx).split('\n').at(-2)!).facts.id
      return json({ ...reply, evidence: [id], finding: 'observed error', next_check: null })
    },
    ctx => { corrections.push(latest(ctx)); return json({ ...reply, evidence: [id] }) },
    ctx => {
      corrections.push(latest(ctx))
      return json({ ...reply, evidence: [id], finding: 'observed error' })
    },
    ctx => {
      advice = JSON.parse(lastBody(ctx).split('\n').at(-2)!).consultation
      return edit('BAD_CALL', 'FIXED')
    }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(corrections.length, 2)
  assert.match(corrections[0]!, /next_check/)
  assert.match(corrections[1]!, /finding/)
  assert.equal(advice.finding, 'observed error')
  assert.deepEqual(advice.evidence, [id])
  assert.equal(result.decisions.filter(d => d.event === 'model_request' && d.role === 'oracle').length, 3)
})

test('a compiler-only commission can fix file citations once without new tools, quota or session', async t => {
  const { faux, run } = await fixture(t, 'repair', { oracleTokens: 2048 })
  let ticket: any, corrected: any, returned: any
  const tools: string[][] = []
  const advice = { verdict: 'answered', scope: 'failed compilation', next_check: 'check API', finding: 'see sources/main.py:2' }
  faux.setResponses([...initial('BAD_CALL'), consult,
    ctx => {
      ticket = JSON.parse(lastBody(ctx).split('\n').at(-2)!)
      tools.push(getCurrentTools(ctx.messages).map(t => t.name))
      return json({ ...advice, evidence: [ticket.facts.id, 'sources/main.py:2'] })
    },
    ctx => {
      corrected = JSON.parse(lastBody(ctx).split('\n').at(-1)!)
      tools.push(getCurrentTools(ctx.messages).map(t => t.name))
      return json({ ...advice, evidence: [ticket.facts.id] })
    },
    ctx => { returned = JSON.parse(lastBody(ctx).split('\n').at(-2)!); return edit('BAD_CALL', 'FIXED') }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(ticket.diagnostic_build, false)
  assert.deepEqual(tools, [['read', 'lookup', 'evidence'], []])
  assert.deepEqual(corrected.invalid, ['sources/main.py:2'])
  assert.ok(corrected.allowed.includes(ticket.facts.id))
  assert.equal(returned.consultation.verdict, 'answered')
  assert.deepEqual(returned.consultation.evidence, [ticket.facts.id])
  const calls = result.decisions.filter(d => d.event === 'model_request' && d.role === 'oracle')
  assert.equal(calls.length, 2)
  assert.equal(calls[0].sessions.oracle, calls[1].sessions.oracle)
  assert.equal(calls[1].request.generation, 2048 - calls[0].request.spent)
  const record = await parse(join(result.directory, 'records', ticket.id + '.json'))
  assert.deepEqual(record.commission.correction.invalid, corrected.invalid)
  assert.equal(record.stale, false)
})

for (const retry of ['unknown ID', 'malformed JSON']) {
  test('an unsuccessful evidence correction yields unresolved advice: ' + retry, async t => {
    const { faux, run } = await fixture(t)
    const reply = { verdict: 'narrowed', evidence: [], scope: 'not supported', finding: 'No supporting observation', next_check: 'unsupported action' }
    let brief = ''
    faux.setResponses([consult, json(reply), retry === 'unknown ID' ? json({ ...reply, evidence: ['guess'] }) : fauxAssistantMessage('{'),
      ctx => { brief = lastBody(ctx); return stop }])
    const result = await run()
    assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
    assert.equal(result.decisions.filter(d => d.event === 'model_request' && d.role === 'oracle').length, 2)
    assert.match(brief, /rejected_advice/)
    assert.doesNotMatch(brief, /unsupported action/)
    assert.equal(JSON.parse(brief.split('\n').at(-2)!).consultation.verdict, 'unresolved')
  })
}

test('Pi compacts a split tool turn in place without restoring write access or spending the verification reserve', async t => {
  const { faux, run, kb, workspace } = await fixture(t, 'window', { window: 19000, generation: 1024, oracleExperiments: 2 })
  await writeFile(join(workspace, 'definition.json'), JSON.stringify({ name: 'Toy', reference: 'def run(x): return x + 1' }) + ' '.repeat(70000))
  const log: string[] = []
  faux.setResponses([
    ...initial('ASYNC_BAD'), tool('read', { path: 'definition.json', limit: 32000 }),
    tool('read', { path: 'definition.json', offset: 32000, limit: 26000 }),
    (_ctx, options) => {
      assert.equal(options?.cacheRetention, 'none')
      return fauxAssistantMessage('History summary: edited ASYNC_BAD.')
    },
    (_ctx, options) => {
      assert.equal(options?.cacheRetention, 'none')
      return fauxAssistantMessage('Turn summary: conflict on case-038.')
    },
    ctx => { log.push(JSON.stringify(ctx.messages)); return edit('ASYNC_BAD', 'SHOULD_FAIL') },
    ctx => { log.push(latest(ctx)); return consult },
    comparison(8),
    ctx => {
      log.push(latest(ctx))
      return json({ verdict: 'unresolved', evidence: [], scope: 'pending', finding: 'Comparison is pending', next_check: 'perform contrast' })
    },
    edit('ASYNC_BAD', 'STILL_LOCKED'), stop,
  ])
  const result = await run()
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'developer').length, 1, result.details)
  const requests = result.decisions.filter(d => d.event === 'model_request')
  assert.equal(requests.length, faux.state.callCount)
  const summaries = requests.filter(r => r.compaction === 'threshold')
  assert.equal(summaries.length, 2, result.details)
  assert.ok(summaries.every(r => r.before.paused && r.request.output > 0))
  const file = SessionManager.findById(workspace, result.sessions.developer!, join(result.directory, '../sessions'))
  const entries = await lines(file!)
  const assistants = entries.filter(e => e.message?.role === 'assistant')
  assert.equal(assistants.length, 9)
  const compacted = entries.filter(e => e.type === 'compaction')
  assert.equal(compacted.length, 1)
  assert.equal(compacted[0].usage.output, summaries[0].request.output + summaries[1].request.output)
  assert.equal(result.state.budget.tokens, 4_000_000 - requests.reduce((n, r) => n + r.request.output, 0))
  assert.match(log[0]!, /History summary: edited ASYNC_BAD/)
  assert.match(log[0]!, /Turn summary: conflict on case-038/)
  assert.match(log[1]!, /paused/)
  assert.match(log[2]!, /commission experiment limit/)
  assert.equal(result.state.paused, true)
  assert.equal(result.decisions.filter(d => d.event === 'denied' && d.name === 'edit').length, 2)
  const refused = result.decisions.find(d => d.event === 'denied' && d.name === 'compare_runs')
  assert.equal(refused.before.budget.deviceSeconds, refused.after.budget.deviceSeconds)
  assert.equal(refused.before.budget.builds, refused.after.budget.builds)
  assert.ok(!(await lines(join(kb, 'executions.jsonl'))).some(e => e.traces.includes('/compare-')))
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
})

test('Pi retries a provider overflow in the same session after summarizing the failed build', async t => {
  const { faux, run, workspace } = await fixture(t, 'repair', { window: 20000, generation: 1024 })
  // Give Pi a cut point before the compiler response without crossing its proactive threshold.
  await writeFile(join(workspace, 'definition.json'), JSON.stringify({ name: 'Toy', reference: 'def run(x): return x + 1' }) + ' '.repeat(24000))
  let recovered = ''
  faux.setResponses([tool('read', { path: 'definition.json', limit: 24000 }), ...initial('BAD_CALL'),
    () => fauxAssistantMessage('', { stopReason: 'error', errorMessage: 'context window exceeded' }),
    (_ctx, options) => {
      assert.equal(options?.cacheRetention, 'none')
      return fauxAssistantMessage('Recovered summary: implementing Toy.')
    },
    ctx => { recovered = JSON.stringify(ctx.messages); return edit('BAD_CALL', 'FIXED') }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.match(recovered, /Recovered summary/)
  assert.match(recovered, /no matching function/)
  assert.equal(result.decisions.filter(d => d.compaction === 'overflow').length, 1)
  assert.equal(result.decisions.filter(d => d.event === 'session').length, 1)
})

for (const tokens of [64, 256]) {
  test(`a length stop is distinguished from a service failure with ${tokens} tokens`, async t => {
    const { faux, run } = await fixture(t, 'repair', { tokens, generation: 64 })
    faux.setResponses([fauxAssistantMessage('x'.repeat(256), { stopReason: 'length' })])
    const result = await run()
    assert.equal(result.status, 'failed', result.details)
    assert.equal(result.state.reason, tokens === 64 ? 'budget_exhausted' : 'generation_truncated')
    assert.equal(result.state.budget.tokens, tokens - 64)
    assert.equal(faux.state.callCount, 1)
  })
}

test('a truncated decision after tools can resume the same developer session once', async t => {
  const { run, faux } = await fixture(t, 'repair', { generation: 256 })
  let context = ''
  faux.setResponses([tool('read', { path: 'definition.json' }),
    fauxAssistantMessage('x'.repeat(1024), { stopReason: 'length' }), ctx => {
      context = latest(ctx)
      return initial('OK')[0]!
    }, ...initial('OK').slice(1)])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.match(context, /truncated_turn/)
  assert.equal(result.decisions.filter(d => d.event === 'session').length, 1)
  const requests = result.decisions.filter(d => d.request).map(d => d.request)
  assert.equal(requests[1].stopReason, 'length')
  assert.equal(requests[1].spent, 256)
  assert.equal(result.decisions.filter(d => d.event === 'review' && d.reason === 'retry_truncated_turn').length, 1)
})

for (const tokens of [450, 4096]) {
  test('truncated decisions need another generation allowance and can only resume once, tokens ' + tokens, async t => {
    const { run, faux, workspace } = await fixture(t, 'repair', { generation: 256, tokens })
    const attempt = () => [tool('read', { path: 'definition.json' }),
      fauxAssistantMessage('x'.repeat(1024), { stopReason: 'length' })]
    faux.setResponses([...attempt(), ...attempt(), ...initial('OK')])
    const result = await run()
    assert.equal(result.status, 'failed', result.details)
    assert.equal(result.state.reason, 'generation_truncated', result.details)
    assert.equal(faux.state.callCount, tokens === 450 ? 2 : 4)
    await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
  })
}

test('a length-truncated write is not executed and Pi can retry with the remaining budget', async t => {
  const { run, faux, workspace } = await fixture(t)
  const write = fauxToolCall('write', { path: 'sources/partial.cpp', content: 'incomplete' })
  let feedback = ''
  faux.setResponses([fauxAssistantMessage(write, { stopReason: 'length' }),
    ctx => { feedback = lastBody(ctx, 'toolResult'); return initial('OK')[0]! }, ...initial('OK').slice(1)])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.match(feedback, /truncated/)
  await assert.rejects(stat(join(workspace, 'sources/partial.cpp')), /ENOENT/)
  assert.ok(result.decisions.some(d => d.event === 'denied' && d.name === 'write'))
})

test('an oversized specification is paged on window rebuild and remains available as a role-scoped original', async t => {
  const { faux, run, workspace } = await fixture(t, 'window', { window: 12000, generation: 1024 })
  await writeFile(join(workspace, 'definition.json'), JSON.stringify({
    name: 'Toy', reference: 'def run(x): return x + 1\n# ' + 'x'.repeat(65000) + 'ORIGINAL_END',
  }))
  let original = ''
  let prompt = ''
  let page = ''
  faux.setResponses([
    ctx => {
      prompt = lastBody(ctx)
      original = JSON.parse(prompt.split('\n').at(-2)!).original_brief
      return tool('evidence', { id: original, offset: 63000, limit: 16000 })
    },
    ctx => { page = lastBody(ctx); return stop },
  ])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.match(original, /^brief-/)
  assert.doesNotMatch(prompt, /ORIGINAL_END/)
  assert.match(page, /ORIGINAL_END/)
  assert.ok(result.decisions.some(d => d.event === 'session' && d.reason === 'window'))
  assert.equal(result.decisions.filter(d => d.event === 'tool' && d.name === 'evidence').length, 1)
})

for (const repaired of ['FIXED', 'NEW_BAD']) {
  test('the last repair spends two remaining builds on full and clean verification only if correct: ' + repaired, async t => {
    const { faux, run, workspace } = await fixture(t, 'repair', { builds: 3 })
    faux.setResponses([...initial('BAD_CALL'), edit('BAD_CALL', repaired), submit])
    const result = await run()
    const passes = repaired === 'FIXED'
    assert.equal(result.status, passes ? 'complete' : 'failed', result.details)
    const stages = result.decisions.filter(d => ['compile','fast','full','verify'].includes(d.event)).map(d => d.event)
    assert.deepEqual(stages, passes ? ['compile','full','verify'] : ['compile','full'])
    assert.equal(result.state.budget.builds, passes ? 0 : 1)
    if (!passes) await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
  })
}

test('a failed compile with only the verification reserve cannot open a new model turn', async t => {
  const { faux, run, workspace } = await fixture(t, 'budget', { builds: 2 })
  faux.setResponses(initial('BAD_CALL'))
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  assert.equal(result.state.reason, 'budget_exhausted')
  assert.equal(result.state.budget.builds, 1)
  assert.match(result.state.recovery, /repair build.*verification reserve/)
  const compiled = result.decisions.find(d => d.event === 'compile')
  assert.ok(compiled.evidence.length > 0)
  assert.ok(!result.decisions.some(d => d.event === 'model_request' && d.seq > compiled.seq))
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

test('budget runs out before a new build can consume the final verification reserve', async t => {
  const { faux, run, workspace } = await fixture(t, 'budget', { builds: 2 })
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  assert.equal(result.state.reason, 'budget_exhausted', result.details)
  assert.equal(result.state.budget.builds, 1)
  assert.match(result.state.recovery, /verification reserve/)
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

test('the Controlled model deadline during a stream is charged and classified as a budget stop', async t => {
  const { faux, run, workspace } = await fixture(t, 'budget', {
    wallSeconds: 10, fullSeconds: 3, tokens: 10000, generation: 1024,
  })
  faux.setResponses([async (_context, options) => {
    assert.ok(options?.signal)
    if (!options.signal.aborted) await once(options.signal, 'abort')
    return submit
  }])
  const result = await run()
  assert.equal(faux.state.callCount, 1)
  assert.equal(result.status, 'failed', result.details)
  assert.equal(result.state.reason, 'budget_exhausted')
  assert.match(result.state.recovery, /wall time/)
  const requests = result.decisions.filter(d => d.request).map(d => d.request)
  assert.equal(requests.length, 1)
  assert.equal(requests[0].stopReason, 'aborted')
  assert.equal(requests[0].spent, requests[0].output || requests[0].generation)
  assert.equal(result.state.budget.tokens, 10000 - requests[0].spent)
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

test('exhausted wall time stops before a model or evaluator can run', async t => {
  const { run, kb, workspace } = await fixture(t, 'budget', { wallSeconds: 0 })
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  assert.equal(result.state.reason, 'budget_exhausted')
  assert.deepEqual(result.sessions, {})
  await assert.rejects(stat(join(kb, 'executions.jsonl')), /ENOENT/)
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

test('an oracle cannot spend the repair allowance, and the same developer can finish with the reserved tokens', async t => {
  const { faux, run } = await fixture(t, 'repair', { tokens: 100000, repairTokens: 100000 })
  faux.setResponses([...initial('NEW_BAD'), consult, edit('NEW_BAD', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const denied = result.decisions.find(d => d.event === 'model_request' && d.role === 'oracle')
  assert.match(denied.error, /token_budget_exhausted/)
  assert.equal(denied.before.budget.tokens, denied.after.budget.tokens)
  assert.ok(result.decisions.some(d => d.reason === 'commission_budget_exhausted'))
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'developer').length, 1)
})

for (const deviceSeconds of [116, 136]) {
  test('a known input risk reserves the independent check and a missing baseline before full: ' + deviceSeconds, async t => {
    const { faux, run, kb } = await fixture(t, 'repair', { deviceSeconds, fullSeconds: 50, probeSeconds: 25 })
    faux.setResponses([...initial('OK').slice(0, -1), json({ action: 'submit', input_risk: true })])
    const result = await run()
    assert.equal(result.state.reason, 'budget_exhausted', result.details)
    assert.match(result.state.recovery, /device time or verification reserve/)
    const log = join(kb, 'executions.jsonl')
    // Fast plus both reserved probes and verification cost 125 s. Starting
    // the first full process with those reservations needs 150 s remaining.
    if (deviceSeconds < 125) await assert.rejects(stat(log), /ENOENT/)
    else assert.deepEqual((await lines(log)).map(e => e.operation), ['probe'])
  })
}

test('an investigation cannot spend the device allowance for the promised regression', async t => {
  const { faux, run, kb } = await fixture(t, 'repair', { deviceSeconds: 137, fullSeconds: 40, probeSeconds: 10 })
  faux.setResponses([...initial('ASYNC_BAD'), consult, comparison(),
    json({ verdict: 'unresolved', evidence: [], scope: '038', finding: 'No remaining checks', next_check: 'recheck the remaining allowance' }), stop])
  const result = await run()
  const denied = result.decisions.find(d => d.event === 'denied' && d.name === 'compare_runs')
  assert.match(denied.reason, /device time or verification reserve/)
  assert.equal(denied.before.budget.deviceSeconds, denied.after.budget.deviceSeconds)
  assert.ok(!(await lines(join(kb, 'executions.jsonl'))).some(e => e.traces.includes('/compare-')))
  assert.equal(result.state.paused, true)
})

test('source mutations invalidate frozen acceptance and version-scoped advice; a failed repair cannot publish an older package', async t => {
  const { faux, run, workspace } = await fixture(t)
  faux.setResponses([...initial('NEW_BAD'), tool('write', { path: 'solution_spec.json', content: '{"sources":[]}' }), submit, stop])
  const result = await run()
  const editEvent = result.decisions.find(d => d.event === 'tool' && d.name === 'write' && d.before.version)
  assert.ok(editEvent.before.candidate_sha256 && !editEvent.after.candidate_sha256)
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.deepEqual(result.state.counterexamples, ['case-038'])
  assert.equal(result.state.best.passed, 9)
  assert.equal(result.decisions.filter(d => d.event === 'full').length, 1)
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

async function streamingLauncher(t: TestContext, scenario: 'success' | 'retry_budget' | 'missing_tokenizer' | 'render') {
  const { workspace, kb, root } = await fixture(t, 'streaming')
  await writeFile(join(workspace, 'solution.json'), 'PRIVATE_PRIOR_ARTIFACT')
  await writeFile(join(workspace, 'solution_spec.json'), 'PRIVATE_PRIOR_ARTIFACT')
  await writeFile(join(workspace, 'history.md'), 'PRIVATE_PRIOR_ARTIFACT')
  const calls: any[] = []
  const tokenized: any[] = []
  const rendered: any[] = []
  const server = createServer(async (req, res) => {
    let data = ''
    for await (const chunk of req) data += chunk
    const payload = JSON.parse(data)
    if (req.url === '/tokenize') {
      tokenized.push(payload)
      if (scenario === 'missing_tokenizer') {
        res.writeHead(404)
        return res.end()
      }
      if (scenario === 'render' && payload.tools) {
        res.writeHead(422)
        return res.end()
      }
      res.writeHead(200, { 'Content-Type': 'application/json' })
      return res.end(JSON.stringify({ count: 400 + tokenized.length, max_model_len: 16384 }))
    }
    if (req.url === '/v1/chat/completions/render' && scenario === 'render') {
      rendered.push(payload)
      res.writeHead(200, { 'Content-Type': 'application/json' })
      return res.end(JSON.stringify({ token_ids: Array(400 + rendered.length).fill(10) }))
    }
    if (req.url !== '/v1/chat/completions') { res.writeHead(404); return res.end() }
    const i = calls.push(payload)
    const write = (path: string, content: string) => ({
      tool_calls: [{ index: 0, id: 'write' + i, type: 'function', function: { name: 'write', arguments: JSON.stringify({ path, content }) } }],
    })
    const delta = [
      { content: 'invalid json' },
      write('solution_spec.json', JSON.stringify(spec)), write('sources/main.py', source('OK')),
      { content: '{"action":"submit"}' },
    ][i - 1] ?? { content: '{"action":"stop"}' }
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    const emit = (body: unknown) => res.write('data: ' + JSON.stringify(body) + '\n\n')
    const response = (delta: unknown, finish_reason: string | null = null) => emit({
      id: 'fixture' + i, created: 1, object: 'chat.completion.chunk', model: 'qwen3.8-27b',
      choices: [{ index: 0, delta, finish_reason }],
    })
    response({ role: 'assistant', reasoning_content: 'fixture-marker-' + i })
    response(delta)
    response({}, 'tool_calls' in delta ? 'tool_calls' : 'stop')
    emit({ id: 'fixture' + i, choices: [], usage: { prompt_tokens: 400 + i, completion_tokens: 40, total_tokens: 440 + i,
      prompt_tokens_details: { cached_tokens: 300 }, completion_tokens_details: { reasoning_tokens: 25 } } })
    res.end('data: [DONE]\n\n')
  })
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  t.after(() => { server.closeAllConnections(); server.close() })
  const address = server.address()
  assert.ok(address && typeof address === 'object')
  const execute = promisify(execFile)
  const pythonBin = (await execute(python, ['-c', 'import sys; print(sys.executable)'])).stdout.trim()
  const output = join(root, 'launcher')
  const budget = join(root, 'limits.json')
  await writeFile(budget, JSON.stringify({ window: 16384, generation: 2048,
    ...(scenario === 'render' ? { thinkingTokens: 1024 } : {}),
    ...(scenario === 'retry_budget' ? { tokens: 40 } : {}) }))
  const args = [join(repository, 'src/workflow/run_operator.sh'), workspace, kb, '--workflow', 'controlled',
    '--python', pythonBin, '--operator-output-dir', output, '--run-id', 'stream', '--target-soc', 'Ascend910B',
    '--controlled-budget', budget, '--base-url', 'http://127.0.0.1:' + address.port + '/v1']
  const command = await execute('bash', args, { timeout: 40000, maxBuffer: 1024 * 1024 * 4,
    env: { ...process.env, SEAM_AGENT_TMPDIR: root, SEAM_CONTROLLED_TOKENIZER: 'auto',
      SEAM_CONTROLLED_TEMPERATURE: scenario === 'render' ? '0.65' : '',
      SEAM_CONTROLLED_EFFORT_FIELD: scenario === 'render' ? 'template' : 'top-level' } }).catch(e => e)
  const snapshot = await parse(join(output, 'run-root/stream/state.json'))
  return { snapshot, calls, tokenized, rendered, command, output }
}

test('launcher and local streaming endpoint: Qwen fields, replay, tool definitions, JSON retry and token usage cross the wire', async t => {
  const { snapshot, calls, tokenized, command, output } = await streamingLauncher(t, 'success')
  assert.equal(snapshot.status, 'complete', JSON.stringify([snapshot.state.controlled, command.stderr]))
  assert.equal(calls.length, 4)
  assert.equal(tokenized.length, calls.length)
  for (const [index, payload] of calls.entries()) {
    assert.equal(payload.max_tokens, 2048)
    assert.equal(payload.temperature, undefined)
    assert.equal(payload.thinking_token_budget, undefined)
    assert.equal(payload.reasoning_effort, 'xhigh')
    assert.equal(payload.chat_template_kwargs.enable_thinking, true)
    assert.equal(payload.chat_template_kwargs.preserve_thinking, true)
    assert.equal(payload.chat_template_kwargs.reasoning_effort, undefined)
    assert.equal(payload.stream_options.include_usage, true)
    assert.deepEqual(payload.messages, tokenized[index].messages)
    assert.deepEqual(payload.tools, tokenized[index].tools)
    assert.deepEqual(payload.chat_template_kwargs, tokenized[index].chat_template_kwargs)
    assert.doesNotMatch(JSON.stringify(payload), /PRIVATE_PRIOR_ARTIFACT/)
    assert.deepEqual(payload.tools.map((t: any) => t.function.name), ['read', 'write', 'edit', 'lookup', 'evidence'])
  }
  assert.ok(calls[1].messages.some((m: any) => m.reasoning_content === 'fixture-marker-1'))
  assert.ok(calls[3].messages.some((m: any) => m.reasoning_content === 'fixture-marker-3'))
  assert.ok(calls[3].messages.some((m: any) => m.role === 'tool' && m.content.includes('solution_spec.json')))
  assert.equal(snapshot.state.controlled.budget.tokens, 4_000_000 - 40 * 4)
  await assert.rejects(stat(join(output, 'workspace/history.md')), /ENOENT/)
})

test('a strict tokenizer can use full chat rendering without losing tools, template settings or history', async t => {
  const { snapshot, calls, tokenized, rendered } = await streamingLauncher(t, 'render')
  assert.equal(snapshot.status, 'complete', JSON.stringify(snapshot.state.controlled))
  assert.equal(tokenized.length, 1)
  assert.equal(rendered.length, 4)
  assert.ok(calls.every(p => p.temperature === 0.65))
  assert.deepEqual(rendered, calls)
  assert.ok(calls.every(p => p.thinking_token_budget === 1024 && p.max_tokens === 2048))
  assert.ok(calls.every(p => p.tools.length && p.reasoning_effort === undefined &&
    p.chat_template_kwargs.reasoning_effort === 'xhigh' && p.chat_template_kwargs.preserve_thinking))
  assert.ok(calls[3].messages.some((m: any) => m.reasoning_content === 'fixture-marker-3'))
  assert.equal(snapshot.state.controlled.budget.tokens, 4_000_000 - 40 * 4)
})

test('a JSON correction stops before transmission after the last generated token is spent', async t => {
  const { snapshot, calls, tokenized, output } = await streamingLauncher(t, 'retry_budget')
  assert.equal(snapshot.status, 'failed', JSON.stringify(snapshot.state.controlled))
  assert.equal(snapshot.state.controlled.reason, 'budget_exhausted')
  assert.equal(snapshot.state.controlled.budget.tokens, 0)
  assert.equal(tokenized.length, 1)
  assert.equal(calls.length, 1)
  assert.equal(calls[0].max_tokens, 40)
  await assert.rejects(stat(join(output, 'workspace/solution.json')), /ENOENT/)
})

test('a real provider without a tokenizer is blocked before any generation or publication', async t => {
  const { snapshot, calls, tokenized, output } = await streamingLauncher(t, 'missing_tokenizer')
  assert.equal(snapshot.status, 'blocked', JSON.stringify(snapshot.state.controlled))
  assert.match(snapshot.state.controlled.recovery, /tokenize HTTP 404/)
  assert.equal(tokenized.length, 1)
  assert.equal(calls.length, 0)
  await assert.rejects(stat(join(output, 'workspace/solution.json')), /ENOENT/)
})

test('missing or blocked device detection cannot be overwritten by configuration', async t => {
  const { run, faux, kb, workspace } = await fixture(t)
  await writeFile(join(kb, '.venv/bin/python'), '#!/bin/sh\necho False\n')
  const result = await run()
  assert.equal(result.status, 'blocked', result.details)
  assert.equal(result.state.reason, 'runtime_unavailable')
  assert.equal((await parse(join(result.directory, '../state.json'))).state.phase_1_5_operator_runtime_configure.configuration_status, 'ready')
  assert.equal(faux.state.callCount, 0)
  await assert.rejects(stat(join(workspace, 'solution_spec.json')), /ENOENT/)
})

test('a new baseline with different input fingerprints remains blocked', async t => {
  const { run, faux } = await fixture(t, 'inconsistent')
  faux.setResponses(scoped('INCOMPARABLE'))
  const result = await run()
  assert.equal(result.status, 'blocked', result.details)
  assert.equal(result.state.reason, 'incomparable_baseline')
  assert.equal(result.state.paused, true)
})

test('a stable contrast using different input fingerprints cannot lift the original pause', async t => {
  const { run, faux, workspace } = await fixture(t, 'input_drift')
  faux.setResponses([
    ...initial('ASYNC_BAD'), comparison(),
    ctx => {
      const result = JSON.parse(lastBody(ctx))
      return resume(result.candidate_sha256, result.id)
    },
    edit('ASYNC_BAD', 'WRONG_VERSION'), stop,
  ])
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  assert.equal(result.state.paused, true)
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
  assert.ok(result.decisions.some(d => d.reason === 'resume_evidence_insufficient'))
  assert.equal(result.decisions.find(d => d.event === 'comparison').applies_to_pause, false)
})

for (const [scenario, reason] of [
  ['regression_build', 'regression_unavailable'], ['regression_input', 'missing_async_regression'],
  ['regression_device', 'missing_async_regression'],
] as const) {
  test('a required async regression cannot be skipped after release: ' + scenario, async t => {
    const { run, faux, kb, workspace } = await fixture(t, scenario)
    faux.setResponses([...initial('ASYNC_BAD'), comparison(),
      ctx => {
        const result = JSON.parse(lastBody(ctx))
        return resume(result.candidate_sha256, result.id)
      },
      edit('ASYNC_BAD', 'FIXED'), submit,
    ])
    const result = await run()
    assert.equal(result.status, 'blocked', result.details)
    assert.equal(result.state.reason, reason)
    assert.ok(result.decisions.some(d => d.resume?.authorized))
    assert.equal((await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full').length, 1)
    await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
  })
}

test('an input comparison changes only whether the reference receives a separate copy', async t => {
  const { run, faux } = await fixture(t, 'shared')
  let contrast: any
  faux.setResponses([
    ...initial('ALTERNATIVE'),
    tool('compare_runs', { uuid: 'case-038', factor: 'inputs', prediction: 'a shared input hides a failure',
      falsifier: 'different input storage also passes' }),
    ctx => { contrast = JSON.parse(lastBody(ctx)); return stop },
  ])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.equal(contrast.stable && contrast.comparable, true)
  assert.equal(contrast.fix_direction, 'inputs')
  assert.deepEqual(contrast.measured.map((r: any) => r.independent_inputs), [false, true, false, true])
  assert.ok(contrast.measured.every((r: any) => r.sync === 'async' && r.order.length === 1 &&
    r.input_fingerprint === contrast.measured[0].input_fingerprint && r.library_id === contrast.measured[0].library_id))
})

for (const scenario of ['copy_release', 'copy_drift', 'copy_phase']) {
  test('input contrast uses independent failure to authorize and replay only on matching fingerprints: ' + scenario, async t => {
    const { run, faux, kb, workspace } = await fixture(t, scenario)
    const release = scenario === 'copy_release'
    const uuid = 'case-038'
    let pair: any
    faux.setResponses([...initial('ASYNC_BAD'),
      tool('compare_runs', { uuid, factor: 'inputs', prediction: 'independent inputs fail', falsifier: 'both pass' }),
      ctx => {
        pair = JSON.parse(lastBody(ctx))
        return json({ action: 'resume', candidate_sha256: pair.candidate_sha256, evidence_id: pair.id,
          fix_direction: 'inputs', repair: 'isolate input storage', regression: { uuid, sync: 'async' } })
      }, edit('ASYNC_BAD', 'FIXED'), release ? submit : stop])
    const result = await run()
    assert.equal(result.status, release ? 'complete' : 'failed', result.details)
    assert.equal(pair.failed_evidence, pair.evidence[1])
    assert.equal(pair.applies_to_pause, release)
    assert.equal(result.state.paused, !release)
    const events = await lines(join(kb, 'executions.jsonl'))
    const regressions = events.filter(e => e.traces.includes('/regression-'))
    if (release) {
      assert.deepEqual(regressions.map(e => [e.operation, e.uuids]), [['independent', [uuid]]])
      assert.equal(events.at(-1).operation, 'independent')
      assert.equal(events.at(-1).uuids.length, 10)
      assert.equal(result.state.reason, 'verified_with_independent_inputs')
    } else {
      assert.equal(regressions.length, 0)
      assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
    }
  })
}

test('a failed independent regression keeps its input policy for follow-up diagnostics and contrasts', async t => {
  const { run, faux, kb } = await fixture(t, 'copy_repeat')
  const uuid = 'case-038'
  let second: any
  faux.setResponses([...initial('ASYNC_BAD'),
    tool('compare_runs', { uuid, factor: 'inputs', prediction: 'independent inputs fail', falsifier: 'both pass' }),
    ctx => {
      const pair = JSON.parse(lastBody(ctx))
      return json({ action: 'resume', candidate_sha256: pair.candidate_sha256, evidence_id: pair.id,
        fix_direction: 'inputs', repair: 'isolate storage', regression: { uuid, sync: 'async' } })
    }, edit('ASYNC_BAD', 'PARTIAL_REPAIR'), submit, tool('replay', { uuid, sync: 'blocking' }), comparison(),
    ctx => {
      second = JSON.parse(lastBody(ctx))
      return resume(second.candidate_sha256, second.id)
    }, edit('PARTIAL_REPAIR', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(second.applies_to_pause, true)
  assert.ok(second.measured.every((row: any) => row.independent_inputs))
  const events = await lines(join(kb, 'executions.jsonl'))
  assert.equal(events.filter(e => e.traces.includes('/diagnose-')).at(-1).operation, 'independent')
  assert.equal(events.find(e => e.traces.includes('/replay-')).operation, 'independent')
  assert.deepEqual(events.filter(e => e.traces.includes('/regression-')).map(e => e.operation),
    ['independent', 'independent'])
  assert.equal(result.decisions.filter(d => d.resume?.authorized).length, 2)
})

for (const scenario of ['order', 'order_drift']) {
  test('an order comparison must retain every other workload and its input fingerprint: ' + scenario, async t => {
    const { run, faux, kb } = await fixture(t, scenario)
    let contrast: any
    faux.setResponses([
      ...initial('ORDER_BAD'),
      tool('compare_runs', { uuid: 'case-038', factor: 'order', prediction: 'fails after preceding calls',
        falsifier: 'fails when it is the first workload' }),
      ctx => { contrast = JSON.parse(lastBody(ctx)); return stop },
    ])
    const result = await run()
    assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
    assert.equal(result.state.paused, true)
    assert.equal(contrast.comparable, scenario === 'order')
    assert.equal(contrast.fix_direction, scenario === 'order' ? 'order' : undefined)
    const trials = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.traces.includes('/compare-'))
    assert.equal(trials.length, 4)
    assert.ok(trials.every(e => e.uuids.length === 10 && e.sync === 'async'))
    assert.deepEqual(trials[1].uuids, ['case-038', ...trials[0].uuids.filter((id: string) => id !== 'case-038')])
  })
}

test('release checks reject a single pair, another hash, a wrong repair direction and blocking-only regression', async t => {
  const { run, faux, workspace } = await fixture(t)
  let correct: Record<string, unknown> = {}
  faux.setResponses([
    ...initial('ASYNC_BAD'), comparison(1),
    ctx => {
      const result = JSON.parse(lastBody(ctx))
      return resume(result.candidate_sha256, result.id)
    },
    comparison(2),
    ctx => {
      const result = JSON.parse(lastBody(ctx))
      correct = { action: 'resume', candidate_sha256: result.candidate_sha256, evidence_id: result.id,
        fix_direction: 'synchronization', repair: 'submit on the active stream', regression: { uuid: 'case-038', sync: 'async' } }
      return json({ ...correct, candidate_sha256: 'a'.repeat(64) })
    },
    () => json({ ...correct, fix_direction: 'order' }),
    () => json({ ...correct, regression: { uuid: 'case-038', sync: 'blocking' } }),
    edit('ASYNC_BAD', 'INVALID'), stop,
  ])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.equal(result.state.paused, true)
  const reviews = result.decisions.filter(d => d.event === 'review' && d.reason === 'resume_evidence_insufficient')
  assert.equal(reviews.length, 4)
  assert.ok(reviews.every(d => d.after.paused && !d.after.can_edit))
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
})

test('a pre-edit consultation can cite a deduplicated lookup and return to the same developer', async t => {
  const { run, faux } = await fixture(t)
  let advice: any
  let id = ''
  let repeated: any
  const query = tool('lookup', { mode: 'symbol', query: 'SetHF32' })
  faux.setResponses([
    json({ action: 'consult', question: 'Is HF32 viable?', criterion: 'Check the CANN signature' }),
    query, ctx => { id = JSON.parse(lastBody(ctx)).id; return query },
    ctx => { repeated = JSON.parse(lastBody(ctx, 'toolResult')); return tool('evidence', { id: repeated.id }) },
    ctx => json({ verdict: 'narrowed', evidence: [id], scope: JSON.parse(lastBody(ctx, 'toolResult')).query, finding: 'The declaration needs confirmation', next_check: 'check target headers' }),
    ctx => { advice = JSON.parse(lastBody(ctx).split('\n').at(-2)!); return initial('OK')[0]! },
    ...initial('OK').slice(1),
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(advice.route, 'develop')
  assert.equal(advice.can_edit, true)
  assert.equal(repeated.id, id)
  assert.equal(repeated.results, undefined)
  assert.equal(advice.consultation.scope, 'SetHF32')
  assert.match(advice.consultation.evidence[0], /^lookup-/)
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'developer').length, 1)
})

test('identical measurements do not extend an investigation just because their IDs or predictions change', async t => {
  const { run, faux } = await fixture(t)
  const probe = (n: number) => tool('oracle_probe', { uuids: ['case-038'], prediction: 'test ' + n, falsifier: 'singleton fails' })
  let handoff: any
  faux.setResponses([...initial('NEW_BAD'), consult, probe(1), probe(2), probe(3),
    tool('read', { path: 'sources/main.py' }), probe(4), probe(5), probe(6), probe(7),
    ctx => { handoff = JSON.parse(lastBody(ctx).split('\n').at(-2)!); return edit('NEW_BAD', 'FIXED') }, submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(handoff.consultation.verdict, 'unresolved')
  assert.equal(handoff.reason, 'investigation_stalled')
  const turns = result.decisions.filter(d => d.event === 'tool_turn' && d.role === 'oracle')
  assert.deepEqual(turns.map(d => d.idle_turns), [0, 1, 2, 0, 1, 2, 3, 4])
  assert.equal(turns[2].signal, 'conclude')
  assert.equal(result.decisions.filter(d => d.event === 'oracle_probe').length, 7)
})

test('oracle can reduce a sequence and mark a single input, without turning diagnostic passes into unlocks', async t => {
  const { run, faux, kb } = await fixture(t, 'repair', { oracleExperiments: 2 })
  const hypothesis = { prediction: 'only a preceding call corrupts the tail', falsifier: 'a marked singleton fails' }
  const sequence = tool('oracle_probe', { uuids: ['case-036', 'case-031', 'case-038'], ...hypothesis })
  const markers = [{ input: '0', axis: 0, value: 1 }]
  const probe = tool('oracle_probe', { uuids: ['case-038'], sync: 'blocking', markers, ...hypothesis })
  let diagnostic: any, handoff: any
  faux.setResponses([...initial('ASYNC_BAD'), consult, sequence, probe,
    ctx => { diagnostic = JSON.parse(lastBody(ctx)); return probe },
    () => json({ verdict: 'narrowed', evidence: [diagnostic.id], scope: 'marked data only', finding: 'The measured values differ', next_check: 'compare original inputs' }),
    ctx => { handoff = JSON.parse(lastBody(ctx).split('\n').at(-2)!); return resume(handoff.candidate_sha256, diagnostic.id) },
    stop])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.ok(diagnostic.diagnostic_only && diagnostic.complete && diagnostic.failures.length === 0)
  assert.equal(handoff.consultation.verdict, 'narrowed')
  assert.ok(result.state.paused && result.decisions.some(d => d.reason === 'resume_evidence_insufficient'))
  assert.ok(result.decisions.some(d => d.event === 'denied' && d.reason.includes('commission experiment limit')))
  const trials = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.traces.includes('/oracle_probe-'))
  assert.deepEqual(trials.map(e => e.uuids), [['case-036', 'case-031', 'case-038'], ['case-038']])
  assert.deepEqual(await parse(join(trials[1].task, 'markers.json')), markers)
  assert.deepEqual(await parse(join(trials[0].task, 'case_indices.json')), { 'case-036': 6, 'case-031': 1, 'case-038': 8 })
})

test('a stuck pause commissions one investigation and still requires a real contrast', async t => {
  const { run, faux } = await fixture(t)
  const guess = resume('wrong', 'missing')
  faux.setResponses([...initial('ASYNC_BAD'), guess, guess,
    json({ verdict: 'unresolved', evidence: [], scope: '038', finding: 'No stream observation', next_check: 'check the stream' }), guess, stop])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.deepEqual(result.decisions.filter(d => d.event === 'session' && d.role === 'oracle').map(d => d.after.oracle_trigger), ['unresolved_conflict'])
  assert.ok(result.state.paused)
})

test('three changing failure sets without progress trigger investigation with earlier attempts', async t => {
  const { run, faux } = await fixture(t)
  const both = json({ action: 'submit', summary: 'split at two sizes', branches: [branch, { ...branch, value: 39 }] })
  let ticket: any
  faux.setResponses([...initial('NEW_BAD').slice(0, -1), both, edit('NEW_BAD', 'ALTERNATIVE'), both,
    edit('ALTERNATIVE', 'NEW_BAD ALTERNATIVE'), both,
    ctx => {
      ticket = JSON.parse(lastBody(ctx).split('\n').at(-2)!)
      return json({ verdict: 'narrowed', evidence: ['card'], scope: 'tail', finding: 'The card covers one branch', next_check: 'audit both branches' })
    }, edit('NEW_BAD ALTERNATIVE', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(ticket.trigger, 'drifting_failures')
  assert.equal(ticket.submission.summary, 'split at two sizes')
  assert.deepEqual(ticket.submission.branches, [branch, { ...branch, value: 39 }])
  assert.match(ticket.prior_attempts[0].failure, /case-038/)
  assert.match(ticket.prior_attempts[1].failure, /case-039/)
  assert.ok(ticket.prior_attempts.every((f: any) => !Object.hasOwn(f, 'version')))
  const old = result.decisions.filter(d => d.event === 'pack' && d.reason === 'candidate_frozen')
    .slice(0, 2).map(d => d.evidence[0])
  assert.equal(old.length, 2)
  for (const id of old) {
    assert.ok(id && !ticket.evidence.includes(id))
    assert.ok(!JSON.stringify(ticket.prior_attempts).includes(id))
  }
})

test('expanding fast coverage is not evidence that failures are drifting', async t => {
  const { run, faux, kb } = await fixture(t)
  const first = json({ action: 'submit', branches: [branch] })
  const expanded = json({ action: 'submit', branches: [branch, { ...branch, value: 39 }] })
  faux.setResponses([...initial('NEW_BAD').slice(0, -1), first, edit('NEW_BAD', 'ALTERNATIVE'), expanded,
    edit('ALTERNATIVE', 'NEW_BAD ALTERNATIVE'), expanded, edit('NEW_BAD ALTERNATIVE', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const fast = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.traces.includes('/fast-'))
  assert.ok(!fast[0].uuids.includes('case-039') && fast[1].uuids.includes('case-039'))
  assert.equal(result.sessions.oracle, undefined)
})

test('the oracle can inspect research, frozen source and trace but cannot change the candidate', async t => {
  const { run, faux, workspace } = await fixture(t)
  let observation = ''
  const received: string[] = []
  faux.setResponses([
    ...initial('NEW_BAD'), consult,
    ctx => {
      const ticket = JSON.parse(lastBody(ctx).split('\n').at(-2)!)
      observation = ticket.evidence.find((id: string) => id.startsWith('eval-'))
      return tool('evidence', { id: ticket.available_snapshot, file: 'sources/main.py' })
    },
    ctx => { received.push(lastBody(ctx)); return tool('evidence', { id: observation, file: 'traces' }) },
    ctx => { received.push(lastBody(ctx)); return tool('evidence', { id: 'research' }) },
    ctx => { received.push(lastBody(ctx)); return tool('write', { path: 'sources/main.py', content: 'UNAUTHORIZED' }) },
    ctx => { received.push(lastBody(ctx))
      return json({ verdict: 'narrowed', evidence: [observation], scope: '038', finding: 'The boundary differs', next_check: 'inspect the boundary' }) },
    stop,
  ])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.match(received[0]!, /NEW_BAD/)
  assert.match(received[1]!, /Trace original: mismatch at K=38/)
  assert.match(received[2]!, /"knowledge"/)
  assert.match(received[3]!, /not found|unknown tool|not available/i)
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('NEW_BAD'))
})

test('alternating regressions commission an investigation without revoking edits', async t => {
  const { run, faux } = await fixture(t)
  faux.setResponses([
    ...initial('NEW_BAD'), edit('NEW_BAD', 'ALTERNATIVE'), submit, edit('ALTERNATIVE', 'NEW_BAD V3'), submit,
    json({ verdict: 'unresolved', evidence: [], scope: 'cycle', finding: 'The branch is untested', next_check: 'inspect branch' }), edit('NEW_BAD V3', 'FIXED'), submit,
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.role === 'oracle').length, 1)
  assert.ok(result.decisions.every(d => !d.after.paused))
})

test('an algorithm change while paused rebuilds developer chat but does not release the lock', async t => {
  const { run, faux, workspace } = await fixture(t)
  let handoff: any
  faux.setResponses([...initial('ASYNC_BAD'), json({ action: 'replan', reason: 'different layout' }),
    ctx => { handoff = JSON.parse(lastBody(ctx).split('\n').at(-2)!); return edit('ASYNC_BAD', 'SHOULD_FAIL') }, stop])
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  const next = result.decisions.find(d => d.event === 'session' && d.reason === 'algorithm-2')
  assert.ok(next.after.paused)
  assert.equal(handoff.route, 'develop')
  assert.equal(handoff.observations.algorithm_change, 'different layout')
  assert.equal(handoff.sources['sources/main.py'], source('ASYNC_BAD'))
  assert.ok(handoff.knowledge.cards.length)
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
  assert.equal(result.state.paused, true)
})

test('an incompatible rollback reopens a fresh conversation and requires new evaluations', async t => {
  const { run, faux, workspace, controller } = await fixture(t)
  let first = ''
  faux.setResponses([
    ...initial('NEW_BAD'),
    ctx => { first = JSON.parse(lastBody(ctx).split('\n').at(-2)!).candidate_sha256; return edit('NEW_BAD', 'ALTERNATIVE') },
    submit, () => json({ action: 'rollback', candidate_sha256: first, incompatible: true }),
    edit('NEW_BAD', 'FIXED'), submit,
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(result.decisions.some(d => d.reason === 'rollback_requires_revalidation'))
  assert.notEqual(first, result.state.candidate_sha256)
  assert.equal(result.decisions.filter(d => d.event === 'session').length, 2)
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('FIXED'))
  assert.deepEqual(await controller.restoreChat('fixture'), result.sessions)
  await controller.closeChat('fixture')
})

test('a source edit drops diagnostic tools immediately, even for a queued replay in the same turn', async t => {
  const { faux, run } = await fixture(t)
  const tools: string[][] = []
  faux.setResponses([...initial('NEW_BAD'),
    ctx => {
      tools.push(getCurrentTools(ctx.messages).map(t => t.name))
      return fauxAssistantMessage([
        fauxToolCall('edit', { path: 'sources/main.py', oldText: 'NEW_BAD', newText: 'FIXED' }),
        fauxToolCall('replay', { uuid: 'case-038', sync: 'blocking' }),
      ], { stopReason: 'toolUse' })
    },
    ctx => { tools.push(getCurrentTools(ctx.messages).map(t => t.name)); return submit },
  ])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.ok(tools[0]!.includes('replay') && tools[0]!.includes('compare_runs'))
  assert.deepEqual(tools[1], ['read', 'write', 'edit', 'lookup', 'evidence'])
  assert.match(result.decisions.find(d => d.event === 'denied' && d.name === 'replay').reason, /No diagnostic build/)
  assert.ok(!result.decisions.some(d => d.event === 'tool' && d.name === 'replay'))
})

for (const trigger of ['replay', 'compare_runs', 'oracle']) {
  test('opposing evidence from ' + trigger + ' pauses edits before the next tool', async t => {
    const { faux, workspace, run } = await fixture(t, 'explicit')
    let tools: string[] = []
    const experiment = trigger === 'replay' ? tool('replay', { uuid: 'case-038', sync: 'blocking' }) : comparison()
    faux.setResponses([...initial('ASYNC_BAD'),
      ...(trigger === 'oracle' ? [consult, experiment,
        json({ verdict: 'unresolved', evidence: [], scope: 'one case', finding: 'One case is insufficient', next_check: 'inspect comparison' })] : [experiment]),
      ctx => { tools = getCurrentTools(ctx.messages).map(t => t.name); return edit('ASYNC_BAD', 'BYPASS') }, submit, stop])
    const result = await run()
    const event = result.decisions.find(d => d.event === 'tool' && d.name === (trigger === 'replay' ? trigger : 'compare_runs'))
    assert.ok(!event.before.paused && event.after.paused, result.details)
    assert.deepEqual(tools, ['read', 'lookup', 'evidence', 'replay', 'compare_runs'])
    assert.equal(event.after.pause.uuid, 'case-038')
    assert.equal(event.after.pause.evidence.length, 2)
    assert.ok(result.decisions.some(d => d.event === 'denied' && d.name === 'edit' && d.before.paused))
    assert.ok(result.decisions.some(d => d.reason === 'paused_submission_rejected'))
    assert.equal(result.state.paused, true)
    assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
  })
}

test('an incomparable explicit replay denies edits until the host obtains a fresh baseline', async t => {
  const { run, faux, workspace } = await fixture(t, 'explicit_drift')
  faux.setResponses([...initial('NEW_BAD'), tool('replay', { uuid: 'case-038', sync: 'blocking' }),
    edit('NEW_BAD', 'BYPASS'), submit, edit('NEW_BAD', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const denied = result.decisions.find(d => d.event === 'denied' && d.name === 'edit')
  assert.equal(denied.before.pause.reason, 'comparison_pending')
  assert.ok(result.decisions.some(d => d.event === 'baseline' && d.before.paused && !d.after.paused))
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('FIXED'))
})

test('a comparable replacement for one UUID leaves the second conflict paused', async t => {
  const { run, faux, workspace } = await fixture(t, 'multiple_conflicts')
  faux.setResponses([...scoped('OK'), edit('OK', 'BYPASS'), stop])
  const result = await run()
  const baseline = result.decisions.find(d => d.event === 'baseline')
  assert.equal(baseline.before.pause.uuid, 'case-037')
  assert.equal(baseline.after.pause.uuid, 'case-038')
  assert.equal(result.state.pause.reason, 'conflicting_observations')
  assert.ok(result.decisions.some(d => d.event === 'denied' && d.name === 'edit'))
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('OK'))
})

test('two comparable conflicts need two releases and two exact async regressions', async t => {
  const { run, faux, kb, workspace } = await fixture(t, 'two_pauses')
  const authorize = (ctx: TranscriptContext) => {
    const pair = JSON.parse(lastBody(ctx))
    return resume(pair.candidate_sha256, pair.id, pair.uuid)
  }
  faux.setResponses([...scoped('PENDING'), comparison(2, 'case-037'), authorize,
    edit('PENDING', 'BYPASS'), comparison(), authorize, edit('PENDING', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const releases = result.decisions.filter(d => d.resume?.authorized)
  assert.deepEqual(releases.map(d => d.before.pause.uuid), ['case-037', 'case-038'])
  assert.deepEqual(releases.map(d => d.after.can_edit), [false, true])
  const denied = result.decisions.find(d => d.name === 'edit' && d.event === 'denied')
  assert.equal(denied.before.pause.uuid, 'case-038')
  const checks = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.traces.includes('/regression-'))
  assert.deepEqual(checks.map(e => e.uuids), [['case-037'], ['case-038']])
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('FIXED'))
})

test('an unobserved device cannot be inferred from a lease to authorize a repair', async t => {
  const { run, faux, workspace } = await fixture(t, 'missing_device')
  let evidence = ''
  faux.setResponses([...initial('ASYNC_BAD'), comparison(),
    ctx => {
      const pair = JSON.parse(lastBody(ctx))
      evidence = pair.evidence[0]
      return resume(pair.candidate_sha256, pair.id)
    },
    edit('ASYNC_BAD', 'BYPASS'), stop])
  const result = await run()
  const row = (await parse(join(result.directory, 'records', evidence + '.json'))).rows[0]
  assert.equal(row.requested.device, 0)
  assert.equal(row.device, null)
  assert.ok(row.missing.includes('device'))
  assert.ok(result.state.paused && result.decisions.some(d => d.reason === 'resume_evidence_insufficient'))
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('ASYNC_BAD'))
})

for (const [scenario, repeats] of [['probe_risk', 2], ['input_contrast', 2], ['input_contrast', 1]] as const) {
  test('input risk from ' + repeats + ' pair(s) survives ' + (scenario === 'probe_risk' ? 'resubmission' : 'repair'), async t => {
    const { run, faux, kb, workspace } = await fixture(t, scenario)
    faux.setResponses([...initial(scenario === 'probe_risk' ? 'OK' : 'ALTERNATIVE'),
      tool('compare_runs', { uuid: 'case-038', factor: 'inputs', prediction: 'shared storage masks a failure',
        falsifier: 'separate copies pass', repeats }),
      ...(scenario === 'probe_risk' ? [] : [edit('ALTERNATIVE', 'FIXED')]), submit])
    const result = await run()
    assert.equal(result.state.reason, 'shared_input_false_pass', result.details)
    const versions = result.decisions.filter(d => d.event === 'pack').map(d => d.after.candidate_sha256)
    assert.equal(versions.length, 2)
    assert.equal(versions[0] === versions[1], scenario === 'probe_risk')
    const trial = (await lines(join(kb, 'executions.jsonl'))).at(-1)
    assert.equal(trial.operation, 'independent')
    assert.equal(trial.uuids.length, 10)
    await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
  })
}

test('public workload order survives numeric-looking UUIDs in the card and independent check', async t => {
  const { faux, workspace, kb, run } = await fixture(t, 'independent_ok')
  const ids = ['20', '1', '3', '2', 'case-038']
  await writeFile(join(workspace, 'workload.jsonl'), ids.map(uuid => JSON.stringify({ uuid })).join('\n') + '\n')
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  assert.deepEqual((await parse(join(result.directory, 'card.json'))).order, ids)
  assert.deepEqual((await lines(join(kb, 'executions.jsonl'))).at(-1).uuids, ids)
})


test('a consultation after an edit cannot cite evaluations of the previous snapshot', async t => {
  const { run, faux } = await fixture(t)
  let evaluation = ''
  let ticket = ''
  let reply = ''
  faux.setResponses([...initial('NEW_BAD'),
    ctx => {
      evaluation = JSON.parse(lastBody(ctx).split('\n').at(-2)!).evidence.find((id: string) => id.startsWith('eval-'))
      return edit('NEW_BAD', 'UNFROZEN')
    }, consult,
    ctx => {
      ticket = lastBody(ctx)
      return json({ verdict: 'answered', evidence: [evaluation], finding: 'stale-conclusion', scope: 'new source', next_check: 'submit' })
    },
    ctx => { reply = lastBody(ctx); return stop }])
  const result = await run()
  assert.match(evaluation, /^eval-/)
  assert.ok(!ticket.includes(evaluation))
  assert.doesNotMatch(ticket, /Trace original: mismatch/)
  assert.doesNotMatch(reply, /stale-conclusion/)
  assert.ok(!result.decisions.some(d => d.reason === 'correct_evidence'))
  assert.ok(result.decisions.some(d => d.reason === 'rejected_advice'))
})

test('a second investigator may inspect an observation but cannot open the previous prediction', async t => {
  const { run, faux } = await fixture(t)
  let comparisonId = ''
  let observationId = ''
  const seen: string[] = []
  faux.setResponses([...initial('NEW_BAD'), consult,
    tool('compare_runs', { uuid: 'case-038', factor: 'blocking', prediction: 'private-hypothesis',
      falsifier: 'private-disproof' }),
    ctx => {
      const result = JSON.parse(lastBody(ctx))
      comparisonId = result.id
      observationId = result.evidence[0]
      return json({ verdict: 'unresolved', evidence: [comparisonId], scope: 'private-advice', finding: 'Comparison needs a dtype check', next_check: 'verify dtype' })
    },
    json({ action: 'consult', question: 'Inspect dtype on 038', criterion: 'Use measured rows' }),
    ctx => { seen.push(lastBody(ctx)); return tool('evidence', { id: comparisonId }) },
    ctx => { seen.push(lastBody(ctx)); return tool('evidence', { id: observationId }) },
    ctx => {
      seen.push(lastBody(ctx))
      return json({ verdict: 'narrowed', evidence: [observationId], scope: '038 only', finding: 'The observation only covers the singleton', next_check: 'inspect casts' })
    }, stop])
  const result = await run()
  assert.equal(result.state.reason, 'no_verifiable_solution', result.details)
  assert.equal(seen.length, 3)
  assert.ok(!seen[0]!.includes(comparisonId) && seen[0]!.includes(observationId))
  assert.match(seen[1]!, /not in this commission/)
  assert.match(seen[2]!, /INCORRECT_NUMERICAL/)
  assert.doesNotMatch(seen.join(' '), /private-hypothesis|private-disproof|private-advice/)
})

test('an outer build phase timeout preserves the frozen version, budget, and recovery instructions', async t => {
  // The same phase timer also covers runtime detection on the shared mount.
  // Give the preflight time to start Python, then time out the 8s fake build.
  const { run, faux, workspace } = await fixture(t, 'slow_build', {}, 4)
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'failed', result.details)
  assert.equal(result.state.reason, 'budget_exhausted')
  assert.match(result.state.recovery, /controlled_compile.*timed out/)
  assert.equal(result.state.budget.builds, 39)
  const version = await parse(join(result.directory, 'records', result.state.version + '.json'))
  assert.equal(version.candidate_sha256, result.state.candidate_sha256)
  const terminal = result.decisions.at(-1)
  assert.equal(terminal.after.outcome, 'failed')
  assert.equal(terminal.after.can_edit, false)
  assert.deepEqual(terminal.allowed_next, [])
  await assert.rejects(stat(join(workspace, 'solution.json')), /ENOENT/)
})

test('an unfit compact handoff stops without looping or charging a model call', async t => {
  const { run } = await fixture(t, 'window', { window: 500, generation: 450 })
  const result = await run()
  assert.equal(result.state.reason, 'context_window_exceeded', result.details)
  assert.equal(result.state.budget.tokens, 4_000_000)
  assert.equal(result.decisions.filter(d => d.event === 'session' && d.reason === 'window').length, 1)
})

for (const scenario of ['order', 'predecessor_drift']) {
  test('a required order regression preserves the failing batch and all inputs: ' + scenario, async t => {
    const { run, faux, kb } = await fixture(t, scenario)
    let original: string[] = []
    faux.setResponses([...initial('ORDER_BAD'),
      tool('compare_runs', { uuid: 'case-038', factor: 'order', prediction: 'depends on prior calls',
        falsifier: 'fails even when first' }),
      ctx => {
        const pair = JSON.parse(lastBody(ctx))
        original = pair.measured[0].order
        return json({ action: 'resume', candidate_sha256: pair.candidate_sha256, evidence_id: pair.id,
          fix_direction: 'order', repair: 'reset queue state before processing the next case',
          regression: { uuid: 'case-038', sync: 'async' } })
      },
      edit('ORDER_BAD', 'FIXED'), submit])
    const result = await run()
    assert.equal(result.state.reason, scenario === 'order' ? 'verified_twice' : 'missing_async_regression', result.details)
    assert.equal(original.indexOf('case-038'), 8)
    const events = await lines(join(kb, 'executions.jsonl'))
    const regression = events.find(e => e.traces.includes('/regression-'))
    assert.deepEqual(regression.uuids, original)
    assert.equal(regression.sync, 'async')
    assert.equal(events.filter(e => e.operation === 'full').length, scenario === 'order' ? 3 : 1)
  })
}

test('auto mode leases the original device for both the comparison and its exact failing singleton regression', async t => {
  const { run, faux, root, kb } = await fixture(t, 'auto')
  process.env.SEAM_NPU_POOL = '3,4'
  const pool = join(root, 'pool')
  await mkdir(pool)
  const cooldown = JSON.stringify({ until: Date.now() / 1000 + 60 })
  await writeFile(join(pool, 'card_4.cooldown'), cooldown)
  faux.setResponses([...initial('ASYNC_BAD'),
    async () => {
      await writeFile(join(pool, 'card_3.cooldown'), cooldown)
      await rm(join(pool, 'card_4.cooldown'))
      return comparison()
    },
    ctx => {
      const pair = JSON.parse(lastBody(ctx))
      return resume(pair.candidate_sha256, pair.id)
    },
    edit('ASYNC_BAD', 'FIXED'), submit])
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const events = await lines(join(kb, 'executions.jsonl'))
  const contrast = events.filter(e => e.traces.includes('/compare-'))
  const regression = events.filter(e => e.traces.includes('/regression-'))
  assert.equal(contrast.length, 4)
  assert.equal(regression.length, 1)
  for (const trial of [...contrast, ...regression]) {
    assert.deepEqual(trial.uuids, ['case-038'])
    assert.equal((await lines(trial.traces))[0].provenance.device, 3)
  }
  assert.equal(regression[0].sync, 'async')
})

test('a fast host timeout records the failed attempt and still requires a fresh full pair', async t => {
  const { run, faux, kb } = await fixture(t, 'fast_host_timeout', { probeSeconds: 2 })
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const transition = result.decisions.find(d => d.reason === 'fast_timeout')
  assert.ok(transition && transition.after.route === 'full')
  const item = await parse(join(result.directory, 'records', transition.evidence[0] + '.json'))
  assert.equal(item.action, 'fast')
  assert.equal(item.probe.progress, undefined)
  assert.equal(item.candidate_sha256, result.state.candidate_sha256)
  assert.match(item.reason, /time allocation exhausted/)
  assert.ok(!result.state.evidence.includes(item.id))
  const full = (await lines(join(kb, 'executions.jsonl'))).filter(e => e.operation === 'full')
  assert.deepEqual(full.map(e => e.verify), [false, true])
})

test('argument validation rejects an invalid edit and omits the repeated source from the tool error', async t => {
  const { run, faux, workspace } = await fixture(t)
  let denial = ''
  faux.setResponses([
    tool('write', { path: 'sources/main.py', content: source('STABLE') }),
    tool('edit', { path: 'sources/main.py', content: 'REJECTED_PAYLOAD', newText: 'BAD' }),
    ctx => { denial = lastBody(ctx, 'toolResult'); return stop },
  ])
  const result = await run()
  const rejected = result.decisions.find(d => d.event === 'denied' && d.name === 'edit')
  assert.ok(rejected)
  for (const text of [denial, rejected.reason]) {
    assert.match(text, /oldText/)
    assert.doesNotMatch(text, /Received arguments|REJECTED_PAYLOAD/)
  }
  assert.equal(await readFile(join(workspace, 'sources/main.py'), 'utf8'), source('STABLE'))
})

test('NPU lease queueing longer than probeSeconds is charged without turning a quick probe into a timeout', async t => {
  const { run, faux, root } = await fixture(t, 'repair', { probeSeconds: 2 })
  const holder = spawn(python, ['-c', [
    'from pathlib import Path',
    'import time,fcntl',
    'Path("pool").mkdir(exist_ok=True)',
    'fd = open("pool/card_0.lock", "w")',
    'fcntl.flock(fd, fcntl.LOCK_EX)',
    'print("locked", flush=True)',
    'end = time.monotonic() + 20',
    'while not list(Path("runs/fixture/controlled/builds").glob("*/observation.json")) and time.monotonic() < end:',
    '    time.sleep(0.025)',
    'time.sleep(3.5)',
  ].join('\n')], { cwd: root })
  t.after(() => { if (holder.exitCode === null) holder.kill() })
  await once(holder.stdout, 'data')
  faux.setResponses(initial('OK'))
  const result = await run()
  assert.equal(result.status, 'complete', result.details)
  const leases = await lines(join(result.directory, 'leases.jsonl'))
  const first = leases[0]
  assert.equal(first.action, 'fast')
  assert.ok(first.wait_ms >= 2000 && first.hold_ms < 2000, JSON.stringify(first))
  assert.equal(leases.length, 3)
  const fast = result.decisions.find(d => d.event === 'fast')
  assert.equal(fast.reason, 'fast_pass_is_diagnostic')
  assert.ok(fast.before.budget.deviceSeconds - fast.after.budget.deviceSeconds >= 2)
})
