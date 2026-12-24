import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { mkdir, mkdtemp, readFile, rm, symlink, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { test, type TestContext } from 'node:test'
import { createFauxCore, fauxAssistantMessage, fauxToolCall, getCurrentTools } from '@earendil-works/pi-ai'
import { createPiAgent } from '../src/shared/pi-agent.js'
import { PiRuntime } from '../src/workflow/pi-runtime.js'
import type { Execution } from '../src/workflow/types.js'

async function fixture(t: TestContext) {
  const dir = await mkdtemp(join(tmpdir(), 'seam-runtime-'))
  t.after(() => rm(dir, { recursive: true, force: true }))
  const workspace = join(dir, 'workspace')
  await mkdir(workspace)
  const faux = createFauxCore({})
  const model = { model: faux.getModel(), streamFn: faux.streamSimple }
  const options = {
    workspace, sessionDir: join(dir, 'sessions'), roleTools: { role: [] }, roleModels: { role: model }, render: async () => 'test',
  }
  const execution: Execution = {
    runId: 'fixture', workspace, phase: { id: 'phase', agent: 'role' }, input: {}, signal: new AbortController().signal,
    scope: { context: {}, state: {}, globals: {}, loop_state: {}, loop_vars: {}, loop_history: [], step_outputs: {} },
  }
  return { dir, workspace, options, execution, faux, model }
}

test('a checkpoint failure rolls back the identity and releases the role for retry', async t => {
  const { options, execution, faux } = await fixture(t)
  let fail = true
  const runtime = new PiRuntime({ ...options, onSessions: async () => { if (fail) throw new Error('checkpoint unavailable') } })
  t.after(() => runtime.dispose())
  await assert.rejects(runtime.execute(execution), /checkpoint unavailable/)
  assert.deepEqual(runtime.sessions(), {})
  assert.equal(faux.state.callCount, 0)
  fail = false
  faux.setResponses([fauxAssistantMessage('{}')])
  assert.equal((await runtime.execute(execution)).status, 'success')
})

test('a real Pi JSONL append error cannot pass the phase', async t => {
  const { options, execution, faux } = await fixture(t)
  const runtime = new PiRuntime(options)
  t.after(() => runtime.dispose())
  faux.setResponses([async () => {
    await rm(options.sessionDir, { recursive: true })
    await writeFile(options.sessionDir, 'not a directory')
    return fauxAssistantMessage('{"ok":true}')
  }])
  const result = await runtime.execute(execution)
  assert.equal(result.status, 'failure')
  assert.match(String(result.output.reason), /ENOTDIR/)
})

test('cold restore rejects the correct session ID with a different workspace', async t => {
  const { options, execution, faux, dir } = await fixture(t)
  const runtime = new PiRuntime(options)
  faux.setResponses([fauxAssistantMessage('{}')])
  await runtime.execute(execution)
  await runtime.dispose()
  assert.ok(runtime.sessions().role)
  const cold = new PiRuntime({ ...options, workspace: dir, resumeSessions: runtime.sessions() })
  await assert.rejects(cold.restore(execution.signal), /does not match/)
})

test('ephemeral calls keep no reusable chat or prior messages', async t => {
  const { options, execution, faux } = await fixture(t)
  const runtime = new PiRuntime({ ...options, lifecycle: { role: 'ephemeral' } })
  t.after(() => runtime.dispose())
  faux.setResponses([fauxAssistantMessage('{}'), ({ messages }) => {
    assert.equal(messages.filter(m => m.role === 'user').length, 1)
    return fauxAssistantMessage('{}')
  }])
  for (let i = 0; i < 2; i++) {
    assert.equal((await runtime.execute(execution)).status, 'success')
    assert.deepEqual(runtime.sessions(), {})
  }
})

test('a lookup subagent receives only the parent’s permitted read tools', async t => {
  const { workspace, model, faux } = await fixture(t)
  const agent = createPiAgent(model, workspace, ['subagent', 'read', 'write', 'bash'])
  faux.setResponses([({ messages }) => {
    assert.deepEqual(getCurrentTools(messages).map(tool => tool.name), ['read'])
    return fauxAssistantMessage('found')
  }])
  const result = await agent.state.tools[0]!.execute('lookup', { prompt: 'search' })
  assert.deepEqual(result.content, [{ type: 'text', text: 'found' }])
})

test('Pi writes inside the workspace but rejects parent and symlink writes', async t => {
  const { workspace, model, dir } = await fixture(t)
  const tool = createPiAgent(model, workspace, ['write']).state.tools[0]!
  await tool.execute('ok', { path: 'nested/note', content: 'ok' })
  assert.equal(await readFile(join(workspace, 'nested/note'), 'utf8'), 'ok')
  await symlink(dir, join(workspace, 'link'))
  for (const path of ['../outside', 'link/outside']) {
    await assert.rejects(tool.execute('bad', { path, content: 'bad' }), /outside|linked path/)
  }
})

test('local workflow bash can write a workspace under /tmp but cannot modify its host sibling', async t => {
  if (spawnSync('bwrap', ['--version']).error) return t.skip('bubblewrap not installed')
  const { dir, workspace, options, faux, execution } = await fixture(t)
  await writeFile(join(dir, 'outside'), 'original')
  const runtime = new PiRuntime({ ...options, roleTools: { role: ['bash'] } })
  t.after(() => runtime.dispose())
  faux.setResponses([
    fauxAssistantMessage(fauxToolCall('bash', { command: 'printf ok > inside; printf bad > ../outside' }), { stopReason: 'toolUse' }),
    fauxAssistantMessage('{}'),
  ])
  const result = await runtime.execute(execution)
  assert.equal(result.status, 'success', JSON.stringify(result))
  assert.equal(await readFile(join(workspace, 'inside'), 'utf8'), 'ok', JSON.stringify(result))
  assert.equal(await readFile(join(dir, 'outside'), 'utf8'), 'original')
})
