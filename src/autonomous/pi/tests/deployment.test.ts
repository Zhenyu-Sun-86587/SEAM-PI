import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { once } from 'node:events'
import { mkdtemp, readdir, rm, writeFile } from 'node:fs/promises'
import { createServer } from 'node:http'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'

test('built autonomous Pi CLI streams tool calls, uses host bash and restricts diagnostics', async t => {
  assert.equal(import.meta.resolve('@earendil-works/pi-agent-core'), new URL('../agent-core/dist/index.js', import.meta.url).href)
  const cwd = await mkdtemp(join(tmpdir(), 'seam-cli-'))
  t.after(() => rm(cwd, { recursive: true, force: true }))
  await writeFile(join(cwd, 'prompt'), 'Inspect input')
  await writeFile(join(cwd, 'input'), 'real tool result')
  const requests: { model: string; tools: { function: { name: string } }[]; messages: { content: string }[] }[] = []
  const server = createServer(async (req, res) => {
    if (req.url !== '/v1/chat/completions' || req.headers.authorization !== 'Bearer local-test') {
      res.writeHead(400).end()
      return
    }
    let body = ''
    for await (const chunk of req) body += chunk
    requests.push(JSON.parse(body))
    const call = [
      { name: 'read', arguments: '{"path":"input"}' },
      { name: 'bash', arguments: JSON.stringify({ command: 'printf %s "$TMPDIR"' }) },
      { name: 'subagent', arguments: '{"prompt":"Look up the input"}' },
    ][requests.length - 1]
    const delta = call
      ? { tool_calls: [{ index: 0, id: `call_${requests.length}`, type: 'function', function: call }] }
      : { content: '{"ok":true}' }
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    for (const choice of [{ index: 0, delta: { role: 'assistant', ...delta }, finish_reason: null },
      { index: 0, delta: {}, finish_reason: call ? 'tool_calls' : 'stop' }]) {
      res.write(`data: ${JSON.stringify({ id: 'test', object: 'chat.completion.chunk', model: 'fixture', choices: [choice] })}\n\n`)
    }
    res.end('data: [DONE]\n\n')
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  t.after(() => { server.close() })
  const address = server.address()
  assert.ok(address && typeof address === 'object')
  const entry = fileURLToPath(new URL('../dist/agent.js', import.meta.url))
  const run = (mode: string, key = 'local-test') => promisify(execFile)(process.execPath, [entry, mode, 'prompt'], {
    cwd, timeout: 15000, env: {
      ...process.env, TMPDIR: cwd, SEAM_BASE_URL: `http://127.0.0.1:${address.port}/v1`, SEAM_PROVIDER: 'local', SEAM_MODEL: 'fixture',
      SEAM_API_KEY_ENV: 'FIXTURE_KEY', FIXTURE_KEY: key, NO_PROXY: '127.0.0.1', no_proxy: '127.0.0.1',
    },
  })
  for (const mode of ['operator', 'diagnose', 'triage']) {
    const { stdout } = await run(mode)
    assert.deepEqual(JSON.parse(stdout), { ok: true })
    const request = requests.at(-1)!
    assert.equal(request.model, 'fixture')
    assert.deepEqual(request.tools.map(tool => tool.function.name), mode === 'operator'
      ? ['read', 'find', 'grep', 'write', 'edit', 'bash', 'subagent'] : ['read', 'find', 'grep'])
  }
  assert.match(JSON.stringify(requests[1]!.messages.at(-1)), /real tool result/)
  assert.ok(JSON.stringify(requests[2]!.messages.at(-1)).includes(cwd))
  assert.deepEqual(requests[3]!.tools.map(tool => tool.function.name), ['read', 'find', 'grep'])
  assert.match(JSON.stringify(requests[3]!.messages.at(-1)), /Look up the input/)
  assert.equal((await readdir(join(cwd, 'sessions'))).length, 1)
  await assert.rejects(run('triage', ''), { code: 1, stdout: '', stderr: /Missing API key in FIXTURE_KEY/ })
  assert.equal(requests.length, 7)
})
