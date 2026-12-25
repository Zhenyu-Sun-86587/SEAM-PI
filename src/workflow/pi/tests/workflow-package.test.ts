import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import test from 'node:test'
import { parse, stringify } from 'yaml'
import { buildWorkflowPackage, loadWorkflowPackage, verifyPackageBindings } from '../src/workflow-package.js'
import { generateWorkflow } from '../src/workflow-compiler.js'
import { executePhase } from '../src/phase-executor.js'
import type { Data, Execution, Workflow } from '../src/types.js'

const workflow: Workflow = { name: 'compiled', version: 1, phases: [{ id: 'validate', type: 'builtin', operation: 'operator_task_validate', input_mapping: { task: '${context.task}' } }] }

test('Controlled cannot bypass host publication or host dispatch', async () => {
  const definition = parse(await readFile(new URL('../../npu_kernelbench_controlled.yaml', import.meta.url), 'utf8')) as Workflow
  for (const [id, fields] of [
    ['controlled_route', { route_field: '${state.response.action}' }],
    ['controlled_finish', { condition: 'false' }],
    ['controlled_finish', { transitions: { on_success: 'complete', on_failure: 'complete' } }],
    ['controlled_develop', { transitions: { on_success: 'complete', on_failure: 'controlled_review' } }],
  ] as const) {
    const invalid = structuredClone(definition)
    Object.assign(invalid.phases.find(phase => phase.id === id)!, fields)
    await assert.rejects(generateWorkflow(invalid), /Controlled|route|transition/, id)
  }
  await assert.rejects(generateWorkflow({ ...definition, name: 'other' }), /outside its host/)
})

test('packages are deterministic, independent of YAML at runtime, and detect corruption', async context => {
  const root = await mkdtemp(join(tmpdir(), 'seam-package-'))
  context.after(() => rm(root, { recursive: true, force: true }))
  const yaml = join(root, 'src/workflow/fixture.yaml')
  await mkdir(dirname(yaml), { recursive: true })
  await writeFile(yaml, stringify(workflow))
  const bundle = await buildWorkflowPackage(yaml, join(root, 'packages'), root)
  const again = await buildWorkflowPackage(yaml, join(root, 'packages'), root)
  assert.equal(again.id, bundle.id)
  assert.equal(again.directory, bundle.directory)
  assert.ok(bundle.script.includes('case "validate":'))
  assert.ok(!bundle.script.includes('args.workflow'))
  assert.equal(bundle.sourceMap[0]?.yamlPath, 'phases[0]')
  assert.ok(bundle.sourceMap[0]!.endLine >= bundle.sourceMap[0]!.startLine)
  await rm(yaml)
  const loaded = await loadWorkflowPackage(bundle.directory, root)
  assert.deepEqual(loaded.stages.validate, workflow.phases[0])
  await writeFile(join(bundle.directory, 'workflow.js'), 'return {status: "complete"}')
  await assert.rejects(loadWorkflowPackage(bundle.directory), /integrity mismatch/)
})

test('first KB lookup preserves a compiled package until the index changes', async context => {
  const root = await mkdtemp(join(tmpdir(), 'seam-kb-'))
  context.after(() => rm(root, { recursive: true, force: true }))
  const index = join(root, 'knowledge/ascendc_8.3rc1/index')
  await mkdir(index, { recursive: true })
  await writeFile(join(index, 'snapshot.json'), 'bundled')
  const yaml = join(root, 'workflow.yaml')
  await writeFile(yaml, stringify(workflow))
  const bundle = await buildWorkflowPackage(yaml, join(root, 'packages'), root)
  await writeFile(join(index, 'manifest.json'), 'bundled')
  await verifyPackageBindings(bundle, root)
  await writeFile(join(index, 'manifest.json'), 'rebuilt')
  await assert.rejects(verifyPackageBindings(bundle, root), /dependencies changed/)
})

test('workflow packages track their own Pi loop and lockfile, independent of the autonomous installation', async context => {
  const root = await mkdtemp(join(tmpdir(), 'seam-bindings-'))
  context.after(() => rm(root, { recursive: true, force: true }))
  const dependencies = [
    'src/workflow/bridge.py', 'src/workflow/prompts/analyze.md', 'src/workflow/validators/check.py',
    'src/eval/kernel_eval.py', 'src/core/operator_solution.py', '.skills/local/SKILL.md', '.memory/skills/promoted/SKILL.md',
    'src/scripts/query_kb.py', 'knowledge/ascendc_8.3rc1/index/manifest.json', 'knowledge/ascendc_8.3rc1/cards/fallback.md',
    'src/workflow/controlled/device.py', 'src/workflow/pi/src/controlled/task.ts',
    'src/workflow/pi/src/pi-agent.ts', 'src/workflow/pi/src/pi-runtime.ts', 'src/workflow/pi/dist/workflow-worker.js',
    'src/workflow/pi/agent-core/src/agent-loop.ts', 'src/workflow/pi/agent-core/dist/agent-loop.js',
    'src/workflow/pi/package.json', 'src/workflow/pi/package-lock.json', 'src/workflow/pi/agent-core/package.json',
  ]
  const unrelated = [
    'src/autonomous/pi_readonly_agent.py', 'src/autonomous/pi/src/agent.ts', 'src/autonomous/pi/dist/agent.js',
    'src/autonomous/pi/agent-core/src/agent-loop.ts', 'src/autonomous/pi/package-lock.json',
    'src/workflow/pi/node_modules/example/package.json', 'src/workflow/pi/tests/fixture.json',
  ]
  for (const file of [...dependencies, ...unrelated]) {
    await mkdir(dirname(join(root, file)), { recursive: true })
    await writeFile(join(root, file), 'original')
  }
  const yaml = join(root, 'workflow.yaml')
  await writeFile(yaml, stringify(workflow))
  const bundle = await buildWorkflowPackage(yaml, join(root, 'packages'), root)
  for (const file of unrelated) await writeFile(join(root, file), 'changed')
  await verifyPackageBindings(bundle, root)
  for (const file of dependencies) {
    await writeFile(join(root, file), 'changed')
    await assert.rejects(verifyPackageBindings(bundle, root), /dependencies changed/, file)
    await writeFile(join(root, file), 'original')
  }
})

test('compiler rejects invalid schemas and emits stage-specific source ranges', async () => {
  await assert.rejects(generateWorkflow({ ...workflow, phases: [{ ...workflow.phases[0]!, input_schema: { type: 'invented' } }] }), /schema|type/)
  const compiled = await generateWorkflow(workflow)
  const entry = compiled.sourceMap[0]!
  const source = compiled.script.split('\n').slice(entry.startLine - 1, entry.endLine).join('\n')
  assert.match(source, /async function step_0/)
  assert.match(source, /runtime.leaf\("validate"/)
})

function execution(type = 'builtin'): Execution {
  return {
    runId: 'contract', workspace: '/task', signal: new AbortController().signal,
    phase: { id: 'contract', type, operation: 'operator_task_validate', input_schema: { type: 'object', required: ['count'], properties: { count: { type: 'integer' } }, additionalProperties: false }, output_schema: { type: 'object', required: ['passed'], properties: { passed: { type: 'boolean' } }, additionalProperties: false } },
    input: { count: 0 },
    scope: { context: {}, globals: {}, state: {}, loop_vars: {}, loop_state: {}, loop_history: [], step_outputs: {} },
  }
}

test('input contract blocks side effects; builtin output errors are not retried or published as success', async () => {
  let calls = 0
  const handler = async () => { calls++; return { status: 'success' as const, output: { passed: 'yes' } } }
  const invalid = execution()
  invalid.input = { count: '0' }
  const rejected = await executePhase(invalid, handler, undefined, async () => {}, 1)
  assert.equal(rejected.output.failure_kind, 'input_contract_failed')
  assert.equal(calls, 0)
  const result = await executePhase(execution(), handler, undefined, async () => {}, 1)
  assert.equal(result.status, 'failure')
  assert.equal(result.output.failure_kind, 'output_contract_failed')
  assert.equal(calls, 1)
})

test('LLM output contracts allow bounded same-phase correction and revalidate validator output', async () => {
  const request = execution('llm')
  let calls = 0
  const artifacts: string[] = []
  const result = await executePhase(request, async current => {
    calls++
    if (calls > 1) assert.ok(current.correction)
    return { status: 'success', output: { passed: calls > 1 ? true : 'yes' } }
  }, undefined, async name => { artifacts.push(name) }, 1)
  assert.equal(result.status, 'success')
  assert.equal(calls, 2)
  assert.deepEqual(artifacts, ['contract-parse-retry'])
  request.phase.validator = 'fixture'
  const invalidated = await executePhase(request, async () => ({ status: 'success', output: { passed: true } }), async () => ({ status: 'success', output: { passed: 1 } as Data }), async () => {}, 1)
  assert.equal(invalidated.status, 'failure')
})
