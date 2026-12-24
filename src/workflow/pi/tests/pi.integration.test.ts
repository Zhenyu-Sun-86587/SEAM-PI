import assert from 'node:assert/strict'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { fileURLToPath } from 'node:url'
import { createFauxCore, fauxAssistantMessage, fauxToolCall, getCurrentTools } from '@earendil-works/pi-ai'
import { SessionManager } from '@earendil-works/pi-coding-agent'
import { stringify } from 'yaml'
import { createWorkflowTool, SeamController, type ControllerConfig } from '../src/plugin.js'
import { buildWorkflowPackage } from '../src/workflow-package.js'
import type { Data, Phase } from '../src/types.js'

const repository = fileURLToPath(new URL('../../../../', import.meta.url))
const phase = (id: string, agent = 'engineer'): Phase => ({
  id, agent, prompt_template: 'phase_2_operator_analysis',
  input_mapping: { definition_path: '', workload_path: '', runtime_report: {}, runtime_configuration: {} },
})

async function fixture(t: TestContext, phases: Phase[] = [phase('analysis')]) {
  const root = await mkdtemp(join(tmpdir(), 'seam-pi-'))
  const yaml = join(root, 'test.yaml')
  const faux = createFauxCore({})
  const model = { model: faux.getModel(), streamFn: faux.streamSimple }
  await writeFile(yaml, stringify({ name: 'fixture', version: 1, agents: { engineer: {}, fixer: {} }, phases }))
  const config: ControllerConfig = {
    repository, runRoot: join(root, 'runs'), python: process.env.SEAM_TEST_PYTHON ?? 'python3', workflows: { fixture: yaml },
    roleTools: { engineer: ['read'], fixer: [] }, roleModels: { engineer: model, fixer: model },
    defaultTimeoutSeconds: 20, maxPromptBytes: 200000,
  }
  const controller = new SeamController(config)
  t.after(async () => { await controller.dispose(); await rm(root, { recursive: true, force: true }) })
  const request = { runId: 'test', workflow: 'fixture', workspace: root, context: { OPERATOR_TASK_DIR: root } }
  async function run(runId = request.runId) {
    await controller.run({ ...request, runId })
    const result = await controller.wait(runId, 20000)
    assert.ok(result.status !== 'starting' && result.status !== 'running')
    assert.equal(result.executionEngine, 'seam-pi')
    return result
  }
  return { root, yaml, config, faux, run, controller, request }
}

test('Pi corrects JSON in the original session; truncation cannot pass as valid JSON', async t => {
  const { faux, run } = await fixture(t)
  faux.setResponses([
    fauxAssistantMessage('not JSON'),
    ({ messages }) => {
      assert.equal(messages.filter(m => m.role === 'user').length, 2)
      return fauxAssistantMessage('```json\n{"corrected":true}\n```')
    },
    fauxAssistantMessage('{"looks_valid": true}', { stopReason: 'length' }),
  ])
  const result = await run()
  assert.equal(result.status, 'complete', JSON.stringify(result))
  assert.equal((result.state.analysis as Data).corrected, true)
  const truncated = await run('truncated')
  assert.equal(truncated.status, 'failed')
  assert.equal((truncated.state.analysis as Data).failure_kind, 'runtime_turn_failed')
  assert.equal(faux.state.callCount, 3)
})

test('Pi executes real tools, isolates roles and restores JSONL in a fresh controller without replay', async t => {
  assert.equal(import.meta.resolve('@earendil-works/pi-agent-core'), new URL('../agent-core/dist/index.js', import.meta.url).href)
  const { root, config, faux, run, controller } = await fixture(t, [phase('analysis'), phase('repair', 'fixer'), phase('report')])
  await writeFile(join(root, 'probe.txt'), 'fixture evidence')
  faux.setResponses([
    ({ messages }) => {
      assert.deepEqual(getCurrentTools(messages).map(tool => tool.name), ['read'])
      return fauxAssistantMessage(fauxToolCall('read', { path: 'probe.txt' }), { stopReason: 'toolUse' })
    },
    ({ messages }) => {
      assert.equal(messages.at(-1)?.role, 'toolResult')
      assert.match(JSON.stringify(messages.at(-1)), /fixture evidence/)
      return fauxAssistantMessage('{"ok":1}')
    },
    ({ messages }) => {
      assert.deepEqual(getCurrentTools(messages), [])
      assert.ok(!messages.some(m => m.role === 'toolResult'))
      return fauxAssistantMessage('{"fixed":true}')
    },
    ({ messages }) => {
      assert.ok(messages.some(m => m.role === 'toolResult'))
      return fauxAssistantMessage('{"ok":2}')
    },
  ])
  const result = await run()
  assert.equal(result.status, 'complete', JSON.stringify(result))
  assert.equal((result.state.report as Data).ok, 2)
  assert.notEqual(result.sessions.engineer, result.sessions.fixer)
  const dir = join(config.runRoot, 'test')
  const saved = JSON.parse(await readFile(join(dir, 'state.json'), 'utf8'))
  assert.deepEqual(saved.sessions, result.sessions)
  const file = SessionManager.findById(root, result.sessions.engineer!, join(dir, 'sessions'))
  assert.ok(file)
  assert.equal(SessionManager.open(file).buildSessionContext().messages.filter(m => m.role === 'user').length, 2)
  await controller.dispose()
  const cold = new SeamController(config)
  t.after(() => cold.dispose())
  const tool = createWorkflowTool(cold)
  const restored = await tool.execute('open', { action: 'restore_chat', runId: 'test' })
  assert.deepEqual(restored.details.sessions, result.sessions)
  await assert.rejects(cold.restoreChat('test'), /already owned/)
  await tool.execute('close', { action: 'close_chat', runId: 'test' })
  assert.equal(faux.state.callCount, 4)
})

test('cancellation aborts the in-flight Pi request and releases the workspace', { timeout: 15000 }, async t => {
  const { controller, request, faux, run } = await fixture(t)
  let entered!: () => void
  const ready = new Promise<void>(resolve => { entered = resolve })
  let cancelled = false
  faux.setResponses([async (_, options) => {
    entered()
    await new Promise<void>(resolve => options!.signal!.addEventListener('abort', () => { cancelled = true; resolve() }, { once: true }))
    return fauxAssistantMessage('{}')
  }, fauxAssistantMessage('{}')])
  await controller.run(request)
  await ready
  assert.equal((await controller.wait('test', 5)).status, 'running')
  assert.equal((await controller.cancel('test')).status, 'cancelled')
  assert.ok(cancelled)
  assert.equal((await run('after')).status, 'complete')
})

for (const mode of ['explicit package', 'cached YAML']) {
  test(`${mode}: reuse after removing YAML runs a real Python builtin without model calls`, async t => {
    const { root, config, yaml, faux, run } = await fixture(t, [{ id: 'validate', type: 'builtin', operation: 'operator_task_validate' }])
    await writeFile(join(root, 'definition.json'), JSON.stringify({ name: 'smoke', reference: 'def run(value):\n    return value\n' }))
    await writeFile(join(root, 'workload.jsonl'), '{"shape":[16]}\n')
    if (mode === 'explicit package') {
      const bundle = await buildWorkflowPackage(yaml, join(root, 'packages'), repository)
      config.workflows = {}
      config.workflowPackages = { fixture: bundle.directory }
      await rm(yaml)
    }
    const first = await run('first')
    if (mode === 'cached YAML') await rm(yaml)
    const second = await run('second')
    assert.equal(first.status, 'complete', JSON.stringify(first))
    assert.equal(second.status, 'complete')
    assert.equal((second.state.validate as Data).validation_passed, true)
    assert.ok(first.workflowPackageId)
    assert.equal(first.workflowPackageId, second.workflowPackageId)
    assert.equal(faux.state.callCount, 0)
  })
}
