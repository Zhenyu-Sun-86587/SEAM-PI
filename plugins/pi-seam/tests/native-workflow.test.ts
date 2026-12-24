import assert from 'node:assert/strict'
import { mkdtemp, readFile, readdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { threadId } from 'node:worker_threads'
import { parse } from 'yaml'
import { WorkflowEngine, type EngineOptions } from '../src/workflow/engine.js'
import { NativeWorkflow } from '../src/workflow/native-workflow.js'
import { compileWorkflow, generateWorkflow } from '../src/workflow/workflow-compiler.js'
import { checkOperatorWorkflow } from '../src/workflow/preflight.js'
import { RunStore } from '../src/workflow/store.js'
import type { Data, Handler, Result, Runtime, Workflow } from '../src/workflow/types.js'

const success = (output: Data = {}): Result => ({ status: 'success', output })
const normalize = (value: unknown) => JSON.parse(JSON.stringify(value))

async function workspace(context: { after(callback: () => Promise<void>): void }) {
  const root = await mkdtemp(join(tmpdir(), 'seam-native-'))
  context.after(() => rm(root, { recursive: true, force: true }))
  return root
}

async function evidence(store: RunStore, name: string) {
  const file = (await readdir(store.directory)).find(file => file.endsWith(`-${name}.json`))
  assert.ok(file, `Missing ${name} evidence`)
  return JSON.parse(await readFile(join(store.directory, file), 'utf8'))
}

async function compare(context: { after(callback: () => Promise<void>): void }, workflow: Workflow, execute: Handler, globals: Data = {}, validate?: EngineOptions['validate']) {
  const root = await workspace(context)
  const make = (runId: string) => {
    const calls: string[] = []
    let disposed = 0
    const handler: Handler = async execution => { calls.push(execution.phase.id); return execute(execution) }
    const runtime: Runtime = { execute: handler, sessions: () => ({}), dispose: async () => { disposed++ } }
    const options: EngineOptions = { workflow, runtime, validate, handlers: { builtin: handler }, store: new RunStore(join(root, 'runs'), runId), workspace: root, context: globals, defaultTimeoutSeconds: 2 }
    return { options, calls, disposed: () => disposed }
  }
  const legacy = make('legacy')
  const native = make('native')
  const before = await new WorkflowEngine(legacy.options).run()
  const after = await new NativeWorkflow(native.options).run()
  assert.equal(after.status, before.status, JSON.stringify(after))
  assert.equal(after.terminal, before.terminal)
  assert.deepEqual(normalize(after.state), normalize(before.state))
  assert.deepEqual(native.calls, legacy.calls)
  assert.equal(native.disposed(), 1)
  assert.equal(after.executionEngine, 'seam-pi')
  assert.equal(after.currentPhase, before.currentPhase)
  const { store } = native.options
  assert.deepEqual(await store.read(), normalize(after))
  assert.equal((await evidence(store, 'workflow-script')).engine, 'seam-pi')
  assert.equal((await evidence(store, 'workflow-run')).runId, after.runId)
  const result = await evidence(store, 'workflow-result')
  assert.equal(result.stopReason, 'completed')
  assert.ok(result.threadId > 0 && result.threadId !== threadId)
  assert.ok(result.operations > native.calls.length)
  return { before, after, native, root }
}

test('KernelBench resolves inputs across both repair paths and completes even if reporting fails', async context => {
  const workflow = parse(await readFile(new URL('../../../src/workflow/npu_kernelbench_custom_op.yaml', import.meta.url), 'utf8')) as Workflow
  const unresolved: string[] = []
  const { native, after } = await compare(context, workflow, async execution => {
    const { phase, scope, input } = execution
    for (const [key, value] of Object.entries({ ...scope.loop_vars, ...input })) {
      if (value == null) unresolved.push(`${phase.id}.${key}`)
    }
    const iteration = scope.loop_state.iteration
    if (phase.id === 'phase_4_operator_report') return { status: 'failure', output: {} }
    switch (execution.phase.operation) {
      case 'operator_task_validate': return success({ operator_task_dir: '/task', operator_name: 'fixture', level: 'level4', solution_type: 'ascendc', definition_path: '/task/definition.json', workload_path: '/task/workload.jsonl' })
      case 'operator_runtime_detect': return { status: 'failure', output: { runtime_status: 'blocked' } }
      case 'operator_runtime_configure': return success({ environment_file: '/runtime.env', configured: true })
      case 'operator_artifact_initialize': return success({ initialized: true, errors: [] })
      case 'operator_artifact_pack': return success({ packed: true })
      case 'operator_artifact_validate': return success({ rebuild_required: execution.scope.loop_state.iteration === 1, candidate_evaluable: true, solution_ready: true })
      case 'operator_kernelbench_eval': return success({
        operation: phase.operation, operator_passed: iteration === 3, evaluation_status: 'completed',
        workload_pass_rate: iteration === 2 ? 0.9 : 1, evaluation_valid: true,
        expected_workloads: 10, total_workloads: iteration === 1 ? 4 : 10,
        trace_complete: iteration !== 1, not_run_count: iteration === 1 ? 6 : 0,
        feedback_path: `/out/${iteration}/feedback.json`, diagnostic_artifacts_path: '/out/diagnostics.json',
      })
      default: return success({ repair_role: iteration === 1 ? 'operator_environment_fixer' : 'operator_fixer' })
    }
  }, {
    OPERATOR_TASK_DIR: '/task', KERNELBENCH_ROOT: '/kernelbench', OPERATOR_OUTPUT_DIR: '/out',
    OPERATOR_SOLUTION_PATH: '/task/solution.json', OPERATOR_CONSTRAINTS: 'policy',
    TARGET_SOC: 'Ascend910B3', OPERATOR_LEVEL: 'level4', SOLUTION_TYPE: 'ascendc',
  })
  assert.deepEqual(unresolved, [])
  assert.deepEqual(native.calls.filter(id => /^(prepare_|fix_|pack_repaired|evaluate_)/.test(id)), [
    'prepare_operator', 'evaluate_operator', 'fix_operator_environment',
    'evaluate_operator', 'fix_operator', 'pack_repaired_operator', 'evaluate_operator',
  ])
  assert.equal(native.calls.at(-1), 'phase_4_operator_report')
  assert.equal(after.status, 'complete')
  const loop = after.state.phase_3_custom_op_prepare as Data
  assert.equal(loop.feedback_path, '/out/3/feedback.json')
  const history = loop.history as { key_fields: Data }[]
  assert.deepEqual(history.map(({ key_fields: fields }) => [
    fields.workload_pass_rate, fields.not_run_count, fields.trace_complete, fields.operator_passed,
  ]), [[1, 6, false, false], [0.9, 0, true, false], [1, 0, true, true]])
})

test('a blocked candidate cannot inherit a previous evaluation or its feedback', async context => {
  const workflow: Workflow = {
    name: 'blocked', version: 1, terminals: { failed: '' },
    phases: [{ id: 'repair', type: 'loop', sub_workflow: 'repair', transitions: { on_failure: 'failed' } }],
    sub_workflows: { repair: { max_iterations: 2, phases: [
      { id: 'evaluate_operator', type: 'builtin', operation: 'operator_kernelbench_eval' },
    ] } },
  }
  const { after } = await compare(context, workflow, async ({ scope }) => scope.loop_state.iteration === 1
    ? success({ operator_passed: false, workload_pass_rate: 1, trace_complete: false, feedback_path: '/first/feedback.json' })
    : { status: 'failure', output: { evaluation_status: 'blocked', operator_passed: false } })
  const loop = after.state.repair as Data
  assert.equal(loop.evaluation_status, 'blocked')
  assert.equal(loop.feedback_path, undefined)
  assert.equal(loop.workload_pass_rate, undefined)
  const history = loop.history as { key_fields: Data }[]
  assert.deepEqual(history.map(entry => entry.key_fields.feedback_path), ['/first/feedback.json', undefined])
})

test('native worker stops on structured stagnation and preserves the same loop history', async context => {
  const workflow: Workflow = { name: 'stagnation', version: 1, terminals: { complete: '', failed: '' }, phases: [{ id: 'repair', type: 'loop', sub_workflow: 'repair', transitions: { on_success: 'complete', on_stagnation: 'failed' } }], sub_workflows: { repair: { max_iterations: 8, stagnation_threshold: 2, phases: [{ id: 'evaluate_operator', type: 'builtin', operation: 'operator_kernelbench_eval' }] } } }
  await compare(context, workflow, async () => success({ operator_passed: false, operation: 'operator_kernelbench_eval', error: 'unchanged evidence' }))
})

test('native dispatch, conditions, failure terminal and aliases match the old scheduler', async context => {
  const workflow: Workflow = { name: 'dispatch', version: 1, terminals: { blocked: '' }, phases: [{ id: 'choose', type: 'dispatch', route_field: '${context.ROLE}', routes: { fixer: 'fix' } }, { id: 'skip', type: 'builtin', operation: 'operator_trace_summary' }, { id: 'fix', type: 'builtin', operation: 'operator_trace_summary', output_as: 'fixed', transitions: { on_failure: 'blocked' } }] }
  const result = await compare(context, workflow, async () => ({ status: 'failure', output: { error: 'fixture' } }), { ROLE: 'fixer' })
  assert.equal(result.after.status, 'blocked')
  assert.deepEqual(result.native.calls, ['fix'])
})

test('the worker routes on the corrected host validation result and preserves retry evidence', async context => {
  const workflow: Workflow = { name: 'validation', version: 1, agents: { analyst: {} }, phases: [
    { id: 'check', agent: 'analyst', validator: 'operator_analysis' },
    { id: 'repair', type: 'builtin', operation: 'operator_trace_summary', condition: '${check.needs_repair}' },
  ] }
  const { native, after } = await compare(context, workflow, async execution => success({ needs_repair: !execution.correction }), {},
    async (_, result) => result.output.needs_repair ? { status: 'failure', output: { validation_errors: ['retry'] } } : result)
  assert.equal(after.status, 'complete')
  assert.deepEqual(native.calls, ['check', 'check'])
  assert.equal((after.state.repair as Data).framework_execution_status, 'skipped')
  assert.equal((await evidence(native.options.store, 'check-validation-retry')).attempt, 1)
})

test('fixed compiler rejects unsupported policies and duplicate RPC phase identities', async () => {
  const workflow: Workflow = { name: 'invalid', version: 1, phases: [{ id: 'same', type: 'builtin', operation: 'operator_trace_summary' }] }
  await assert.rejects(compileWorkflow({ ...workflow, invented: true }), /unknown field/)
  await assert.rejects(compileWorkflow({ ...workflow, sub_workflows: { duplicate: { max_iterations: 1, phases: workflow.phases } } }), /globally unique/)
  assert.throws(() => checkOperatorWorkflow({ ...workflow, sub_workflows: { duplicate: { max_iterations: 1, phases: workflow.phases } } }), /globally unique/)
})

test('native worker maps complete state and preserves scalar input types without host globals', async context => {
  const workflow: Workflow = { name: 'mapping', version: 1, phases: [
    { id: 'seed', type: 'builtin', operation: 'operator_trace_summary' },
    { id: 'consume', type: 'builtin', operation: 'operator_trace_summary', input_mapping: { previous: '${state.*}', enabled: '${seed.enabled}', count: '${seed.count}' } },
  ] }
  const result = await compare(context, workflow, async execution => {
    if (execution.phase.id === 'seed') return success({ enabled: false, count: 0, nested: { values: [1, 2] } })
    assert.equal(execution.input.enabled, false)
    assert.equal(execution.input.count, 0)
    assert.deepEqual(((execution.input.previous as Data).seed as Data).nested, { values: [1, 2] })
    return success({ mapped: true })
  })
  assert.equal(result.after.status, 'complete', JSON.stringify(result.after))
})

test('native lifecycle hooks persist startup state and write final summary without changing routing', async context => {
  const root = await workspace(context)
  const store = new RunStore(root, 'hooks')
  const workflow: Workflow = { name: 'hooks', version: 1, hooks: { workflow_start: [{ operation: 'noop', save_as: 'startup' }], workflow_end: [{ operation: 'write_summary', critical: true }] }, phases: [{ id: 'done', type: 'builtin', operation: 'operator_trace_summary' }] }
  const runtime: Runtime = { execute: async () => success(), sessions: () => ({}), dispose: async () => {} }
  const runner = new NativeWorkflow({ workflow, runtime, handlers: { builtin: async execution => {
    assert.ok((execution.scope.state.hooks as Data).workflow_start)
    return success({ checked: true })
  } }, store, workspace: root, context: {}, defaultTimeoutSeconds: 2 })
  const result = await runner.run()
  assert.equal(result.status, 'complete', JSON.stringify(result))
  assert.equal(result.currentPhase, 'done')
  assert.equal(result.executionEngine, 'seam-pi')
  assert.ok((result.state.hooks as Data).workflow_start)
  assert.ok((result.state.hooks as Data).workflow_end)
  const summary = JSON.parse(await readFile(join(store.directory, 'summary.json'), 'utf8'))
  assert.deepEqual(summary.state.done, result.state.done)
  assert.equal(summary.state.done.checked, true)
})

test('native worker reaches max iterations without inventing a successful terminal', async context => {
  const workflow: Workflow = { name: 'limit', version: 1, terminals: { complete: '', failed: '' }, phases: [{ id: 'repair', type: 'loop', input_mapping: { OPERATOR_TASK_DIR: '/task' }, sub_workflow: 'repair', transitions: { on_success: 'complete', on_failure: 'failed' } }], sub_workflows: { repair: { max_iterations: 2, stagnation_threshold: 9, phases: [{ id: 'evaluate_operator', type: 'builtin', operation: 'operator_kernelbench_eval' }] } } }
  const result = await compare(context, workflow, async execution => success({ operator_passed: false, error: `round ${execution.scope.loop_state.iteration}` }))
  assert.equal(result.after.status, 'failed')
  assert.equal((result.after.state.repair as Data).loop_status, 'max_iterations')
  assert.equal(result.native.calls.length, 2)
})

test('native loop routes environment repair without invoking the code fixer', async context => {
  const workflow: Workflow = {
    name: 'environment', version: 1,
    agents: { operator_fixer: {}, operator_environment_fixer: {} },
    phases: [{ id: 'repair', type: 'loop', sub_workflow: 'repair' }],
    sub_workflows: { repair: {
      max_iterations: 1,
      stop_conditions: [{ condition: '$.operator_passed == true', status: 'success' }],
      phases: [
        { id: 'classify', type: 'builtin', operation: 'operator_evaluation_classify' },
        { id: 'choose', type: 'dispatch', route_field: '${classify.repair_role}', routes: { operator_environment_fixer: 'environment_fix', operator_fixer: 'code_fix' } },
        { id: 'code_fix', type: 'llm', agent: 'operator_fixer' },
        { id: 'environment_fix', type: 'llm', agent: 'operator_environment_fixer' },
        { id: 'evaluate_operator', type: 'builtin', operation: 'operator_kernelbench_eval' },
      ],
    } },
  }
  const result = await compare(context, workflow, async execution => success(execution.phase.id === 'classify' ? { repair_role: 'operator_environment_fixer' } : execution.phase.id === 'evaluate_operator' ? { operator_passed: true } : {}))
  assert.equal(result.after.status, 'complete')
  assert.deepEqual(result.native.calls, ['classify', 'environment_fix', 'evaluate_operator'])
})

test('critical native end hook cannot leave an otherwise complete run successful', async context => {
  const root = await workspace(context)
  const runtime: Runtime = { execute: async () => success(), sessions: () => ({}), dispose: async () => {} }
  const workflow: Workflow = { name: 'critical', version: 1, hooks: { workflow_end: [{ operation: 'snapshot_project', params: { project_dir: join(root, 'missing') }, critical: true }] }, phases: [{ id: 'done', type: 'builtin', operation: 'operator_trace_summary' }] }
  const runner = new NativeWorkflow({ workflow, runtime, handlers: { builtin: async () => success() }, store: new RunStore(root, 'critical'), workspace: root, context: {}, defaultTimeoutSeconds: 2 })
  const result = await runner.run()
  assert.equal(result.status, 'failed')
  assert.match(result.error ?? '', /Critical workflow_end hook failed/)
})

test('native phase timeout cancels domain work and returns only after cleanup', async context => {
  const root = await workspace(context)
  let cleaned = false
  const workflow: Workflow = { name: 'deadline', version: 1, phases: [{ id: 'wait', type: 'builtin', operation: 'operator_trace_summary', timeout: 0.02 }] }
  const runtime: Runtime = { execute: async () => success(), sessions: () => ({}), dispose: async () => {} }
  const execute: Handler = async execution => {
    await new Promise<void>((_resolve, reject) => execution.signal.addEventListener('abort', () => { setTimeout(() => { cleaned = true; reject(execution.signal.reason) }, 30) }, { once: true }))
    return success()
  }
  const runner = new NativeWorkflow({ workflow, runtime, handlers: { builtin: execute }, store: new RunStore(root, 'timeout'), workspace: root, context: {}, defaultTimeoutSeconds: 2 })
  const result = await runner.run()
  assert.equal(result.status, 'failed', JSON.stringify(result))
  assert.equal((result.state.wait as Data).failure_kind, 'phase_timeout')
  assert.equal(cleaned, true)
})

test('workflow cancellation drains host operations before disposing the runtime and releasing the store', async context => {
  const root = await workspace(context)
  let entered!: () => void
  const ready = new Promise<void>(resolve => { entered = resolve })
  let cleaned = false
  const execute: Handler = async execution => {
    entered()
    await new Promise<void>((_resolve, reject) => execution.signal.addEventListener('abort', () => { setTimeout(() => { cleaned = true; reject(execution.signal.reason) }, 150) }, { once: true }))
    return success()
  }
  const runtime: Runtime = { execute, sessions: () => ({}), dispose: async () => { assert.ok(cleaned) } }
  const store = new RunStore(root, 'cancel')
  const workflow: Workflow = { name: 'cancel', version: 1, phases: [{ id: 'wait', type: 'builtin', operation: 'operator_trace_summary' }] }
  const runner = new NativeWorkflow({ workflow, runtime, handlers: { builtin: execute }, store, workspace: root, context: {}, defaultTimeoutSeconds: 2 })
  const done = runner.run()
  await ready
  assert.equal(runner.status()?.currentPhase, 'wait')
  runner.cancel()
  const result = await done
  assert.equal(result.status, 'cancelled', JSON.stringify(result))
  assert.equal((await evidence(store, 'workflow-result')).stopReason, 'cancelled')
  assert.equal(cleaned, true)
  assert.ok(!(await readdir(store.directory)).includes('lock'))
})

test('concurrent runs execute the supplied package in separate workers with private host operations', async context => {
  const root = await workspace(context)
  const workflow: Workflow = { name: 'shared', version: 1, phases: [{ id: 'read', type: 'builtin', operation: 'operator_trace_summary', input_mapping: { owner: '${context.owner}' } }] }
  const bundle = { ...await generateWorkflow(workflow), id: 'shared-package' }
  bundle.script = `if (typeof process !== 'undefined' || typeof require !== 'undefined') throw new Error('Unexpected Node globals');
    args.context.owner += ':compiled';\n${bundle.script}`
  const run = async (runId: string) => {
    const store = new RunStore(root, runId)
    const execute: Handler = async execution => success({ host: runId, runId: execution.runId, owner: execution.input.owner })
    const runtime: Runtime = { execute, sessions: () => ({ role: runId }), dispose: async () => {} }
    const runner = new NativeWorkflow({ workflow, runtime, handlers: { builtin: execute }, store, workspace: root, context: { owner: runId }, defaultTimeoutSeconds: 2 }, bundle)
    const result = await runner.run()
    assert.equal(result.status, 'complete', JSON.stringify(result))
    assert.equal(result.workflowPackageId, bundle.id)
    assert.equal(result.sessions.role, runId)
    assert.equal(result.context.owner, runId)
    assert.deepEqual(result.state.read, { host: runId, runId, owner: `${runId}:compiled`, framework_execution_status: 'success' })
    assert.equal((await evidence(store, 'workflow-script')).script, bundle.script)
    return (await evidence(store, 'workflow-result')).threadId
  }
  const [first, second] = await Promise.all([run('first'), run('second')])
  assert.notEqual(first, second)
})

test('invalid worker operations fail without executing a host phase or retaining its store', async context => {
  const root = await workspace(context)
  const workflow: Workflow = { name: 'invalid', version: 1, phases: [{ id: 'known', type: 'builtin', operation: 'operator_trace_summary' }] }
  const bundle = await generateWorkflow(workflow)
  bundle.script = `await rpc({ action: 'step', phaseId: 'unknown', scope: {}, input: {} })`
  let calls = 0
  const execute: Handler = async () => { calls++; return success() }
  const runtime: Runtime = { execute, sessions: () => ({}), dispose: async () => {} }
  const store = new RunStore(root, 'unknown')
  const runner = new NativeWorkflow({ workflow, runtime, handlers: { builtin: execute }, store, workspace: root, context: {}, defaultTimeoutSeconds: 2 }, bundle)
  const result = await runner.run()
  assert.equal(result.status, 'failed')
  assert.match(result.error ?? '', /Unknown leaf phase/)
  assert.equal(calls, 0)
  assert.equal((await evidence(store, 'workflow-result')).stopReason, 'failed')
  assert.ok(!(await readdir(store.directory)).includes('lock'))
})
