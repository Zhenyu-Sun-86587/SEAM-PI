import assert from 'node:assert/strict'
import { execFile } from 'node:child_process'
import { createServer } from 'node:http'
import { test, type TestContext } from 'node:test'
import { promisify } from 'node:util'
import { createAssistantMessageEventStream, createFauxCore, fauxAssistantMessage, normalizeContext } from '@earendil-works/pi-ai'
import { TaskBudget } from '../src/controlled/budget.js'
import { controlledPayload, effortField, providerCounter } from '../src/controlled/provider.js'
import type { Data } from '../src/types.js'

test('one oracle can use the full shared generation budget across long prompts and more than twelve trials', async () => {
  const budget = new TaskBudget({ tokens: 160000 })
  const model = createFauxCore({ models: [{ id: 'qwen', contextWindow: 262144, maxTokens: 131072 }] }).getModel()
  const sent: unknown[] = []
  const stream = budget.stream('oracle', {
    model,
    countPayload: async () => ({ tokens: sent.length ? 200000 : 100000, window: 260000, source: 'fixture' }),
    streamFn: async (target, _, options) => {
      const payload = await options!.onPayload!({}, target) as Data
      sent.push(payload.max_tokens)
      return createAssistantMessageEventStream()
    },
  })
  budget.beginCommission()
  await budget.measure('probe', 14, true, new AbortController().signal, async () => {})
  for (const output of [90000, 55000, 15000]) {
    await stream(model, normalizeContext({ messages: [] }))
    const message = fauxAssistantMessage('result')
    message.usage = { ...message.usage, input: 100000, cacheRead: sent.length > 1 ? 100000 : 0, output }
    budget.settle(message)
  }
  assert.deepEqual(sent, [131072, 60000, 15000])
  assert.equal(budget.remaining().tokens, 0)
  assert.equal(budget.remaining().oracleTokens, 0)
})

for (const replace of [false, true]) {
  test('Controlled chains the payload hook before counting a ' + (replace ? 'replacement' : 'mutation'), async () => {
    const budget = new TaskBudget({ generation: 100 })
    const { getModel } = createFauxCore({ models: [{ id: 'test', contextWindow: 1024 }] })
    const model = getModel()
    const events: string[] = []
    let counted: Data | undefined
    let sent: unknown
    const stream = budget.stream('developer', {
      model, effortField: 'top-level',
      streamFn: async (target, _, options) => {
        const raw = { model: target.id, chat_template_kwargs: { preserve_thinking: false } }
        sent = await options!.onPayload!(raw, target)
        events.push('send')
        return createAssistantMessageEventStream()
      },
      countPayload: async payload => {
        events.push('count')
        counted = structuredClone(payload)
        return { tokens: 9, source: 'fixture' }
      },
    })
    await stream(model, normalizeContext({ messages: [] }), {
      onPayload: async (payload, target) => {
        events.push('hook')
        assert.equal(target.id, model.id)
        const change = { model: model.id, messages: [{ role: 'user', content: 'updated' }], max_tokens: 9999,
          chat_template_kwargs: { style: 'concise', enable_thinking: false, reasoning_effort: 'low' } }
        if (replace) return Object.freeze(change)
        Object.assign(payload as Data, change)
      },
    })
    assert.deepEqual(events, ['hook', 'count', 'send'])
    assert.deepEqual(sent, counted)
    assert.deepEqual(counted, { model: model.id, messages: [{ role: 'user', content: 'updated' }],
      max_tokens: 100, reasoning_effort: 'xhigh',
      chat_template_kwargs: { style: 'concise', enable_thinking: true, preserve_thinking: true } })
  })
}

test('Qwen effort placement is explicit and invalid profiles fail early', () => {
  const template = { enable_thinking: true, preserve_thinking: true }
  assert.deepEqual(controlledPayload({}, 8), { reasoning_effort: 'xhigh', max_tokens: 8, chat_template_kwargs: template })
  assert.deepEqual(controlledPayload({ reasoning_effort: 'high' }, 8, 'template'), {
    max_tokens: 8, chat_template_kwargs: { ...template, reasoning_effort: 'xhigh' } })
  assert.deepEqual(controlledPayload({}, 8, 'both'), {
    reasoning_effort: 'xhigh', max_tokens: 8, chat_template_kwargs: { ...template, reasoning_effort: 'xhigh' } })
  assert.throws(() => effortField('other'), /SEAM_CONTROLLED_EFFORT_FIELD/)
  assert.throws(() => providerCounter('unused', () => 'unused', 'unknown'), /SEAM_CONTROLLED_TOKENIZER/)
  assert.throws(() => controlledPayload({ chat_template_kwargs: 'bad' }, 4), /chat_template_kwargs/)
})

async function listen(t: TestContext, server: ReturnType<typeof createServer>) {
  await new Promise<void>(resolve => server.listen(0, '127.0.0.1', resolve))
  t.after(() => { server.closeAllConnections(); server.close() })
  const address = server.address()
  assert.ok(address && typeof address === 'object')
  return 'http://127.0.0.1:' + address.port + '/v1'
}

test('switching to render keeps the previously measured model window', async t => {
  const routes: string[] = []
  const url = await listen(t, createServer((req, res) => {
    routes.push(req.url!)
    if (routes.length === 1) return res.end(JSON.stringify({ count: 2, max_model_len: 512 }))
    if (req.url === '/tokenize') { res.writeHead(400); return res.end() }
    res.end(JSON.stringify({ token_ids: [1, 2, 3] }))
  }))
  const count = providerCounter(url, () => 'fixture', 'auto')
  assert.equal((await count({ messages: [] })).window, 512)
  const measured = await count({ messages: [], tools: [{ name: 'ping' }] })
  assert.deepEqual(measured, { tokens: 3, source: 'provider_render', window: 512 })
  assert.deepEqual(routes, ['/tokenize', '/tokenize', '/v1/chat/completions/render'])
})

test('malformed counts, server errors and authentication errors never trigger a weaker counter', async t => {
  const routes: string[] = []
  const replies = [[200, { count: 0 }], [200, { count: 2, tokens: [1] }], [200, { tokens: ['1'] }],
    [200, { count: 3, max_model_len: -1 }], [401, {}], [429, {}], [503, {}], [400, {}]] as const
  const url = await listen(t, createServer((req, res) => {
    const [code, body] = replies[routes.length]!
    routes.push(req.url!)
    res.writeHead(code, { 'Content-Type': 'application/json' })
    res.end(JSON.stringify(body))
  }))
  for (const [status] of replies) {
    const count = providerCounter(url, () => 'fixture', status === 400 ? 'tokenize' : 'auto')
    await assert.rejects(count({ messages: [], tools: [] }), /token|window/i)
  }
  assert.deepEqual(routes, replies.map(() => '/tokenize'))
})

for (const scenario of ['ok', 'mismatch', 'incompatible']) {
  test('model preflight checks the real Pi wire request and prompt usage: ' + scenario, async t => {
    const requests: { url: string; body: any }[] = []
    const url = await listen(t, createServer(async (req, res) => {
      let data = ''
      for await (const chunk of req) data += chunk
      requests.push({ url: req.url!, body: JSON.parse(data) })
      if (scenario === 'incompatible') {
        res.writeHead(400)
        return res.end('PRIVATE_SERVER_BODY')
      }
      if (req.url === '/tokenize') return res.end(JSON.stringify({ tokens: [1, 2, 3], max_model_len: 512 }))
      if (req.url !== '/v1/chat/completions') { res.writeHead(404); return res.end() }
      res.writeHead(200, { 'Content-Type': 'text/event-stream' })
      const emit = (body: unknown) => res.write('data: ' + JSON.stringify(body) + '\n\n')
      emit({ choices: [{ index: 0, delta: { role: 'assistant', reasoning_content: 'PRIVATE_SERVER_BODY' } }] })
      emit({ choices: [{ index: 0, delta: { content: 'OK' }, finish_reason: 'stop' }] })
      const prompt_tokens = scenario === 'ok' ? 3 : 4
      emit({ choices: [], usage: { prompt_tokens, completion_tokens: 2, total_tokens: prompt_tokens + 2 } })
      res.end('data: [DONE]\n\n')
    }))
    const command = await promisify(execFile)(process.execPath, ['--import', 'tsx', 'scripts/check-controlled-model.ts'], {
      env: { ...process.env, SEAM_BASE_URL: url, SEAM_MODEL: 'test-qwen', SEAM_API_KEY_ENV: 'FIXTURE_KEY',
        FIXTURE_KEY: 'PRIVATE_TEST_SECRET', SEAM_CONTROLLED_EFFORT_FIELD: 'top-level', SEAM_CONTROLLED_TOKENIZER: 'auto' },
      timeout: 15000,
    }).catch(error => error)
    assert.doesNotMatch(command.stdout + command.stderr, /PRIVATE_/)
    assert.equal(command.code ?? 0, scenario === 'ok' ? 0 : 1, command.stderr)
    const outcome = JSON.parse(command.stdout || command.stderr)
    assert.equal(outcome.ok, scenario === 'ok')
    if (scenario === 'incompatible') {
      assert.deepEqual(requests.map(r => r.url), ['/tokenize', '/v1/chat/completions/render'])
      assert.match(outcome.error, /tokenize HTTP 400.*render HTTP 400/)
      return
    }
    assert.equal(outcome.counted, 3)
    assert.equal(outcome.thinking_received, true)
    assert.deepEqual(requests.map(r => r.url), ['/tokenize', '/v1/chat/completions'])
    const chat = requests[1]!.body
    assert.equal(chat.max_tokens, 128)
    assert.equal(chat.tools[0].function.name, 'ping')
    assert.equal(chat.reasoning_effort, 'xhigh')
    assert.equal(chat.chat_template_kwargs.reasoning_effort, undefined)
    for (const key of ['messages', 'tools', 'chat_template_kwargs']) assert.deepEqual(chat[key], requests[0]!.body[key])
  })
}
