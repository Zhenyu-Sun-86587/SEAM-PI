/** One synthetic, bounded request through the same Pi transport and counter as Controlled. */
import { normalizeContext } from '@earendil-works/pi-ai'
import { environmentModel } from '../src/pi-agent.js'
import { TaskBudget } from '../src/controlled/budget.js'

async function check() {
  const env = process.env
  env.SEAM_PROVIDER ??= 'local-qwen'
  env.SEAM_MODEL ??= 'qwen3.8-27b'
  env.SEAM_BASE_URL ??= 'http://127.0.0.1:8002/v1'
  env.SEAM_API_KEY_ENV ??= 'LOCAL_QWEN_KEY'
  const endpoint = new URL(env.SEAM_BASE_URL)
  const key = env.SEAM_API_KEY_ENV
  if (!/^[A-Za-z_][A-Za-z_0-9]*$/.test(key) || !['http:', 'https:'].includes(endpoint.protocol) ||
      endpoint.username || endpoint.password || endpoint.search || endpoint.hash) throw new Error('Invalid model endpoint or key variable')
  if (!env[key] && ['localhost', '127.0.0.1', '[::1]'].includes(endpoint.hostname)) env[key] = 'EMPTY'
  const spec = environmentModel(true)
  const thinking = env.SEAM_CONTROLLED_THINKING_TOKENS?.trim()
  const budget = new TaskBudget({ generation: 128, thinkingTokens: thinking ? Number(thinking) : null })
  const context = normalizeContext({
    messages: [{ role: 'user', content: 'Reply with OK. Do not call any tools.', timestamp: Date.now() }],
    tools: [{ name: 'ping', description: 'Protocol check only', parameters: { type: 'object', properties: {} } }],
  })
  const apiKey = await spec.getApiKey!(spec.model.provider)
  let status: number | undefined
  const stream = await budget.stream('developer', spec)(spec.model, context, {
    apiKey, signal: AbortSignal.timeout(60000), onResponse: response => { status = response.status },
  })
  const message = await stream.result()
  const usage = budget.settle(message)
  if (message.stopReason === 'error' || message.stopReason === 'aborted' || !usage) {
    // Print no server response bodies, prompts, credentials or model content.
    const error = message.errorMessage ?? ''
    const counters = error.match(/\/(?:tokenize|chat\/completions\/render) HTTP \d{3}/g)
    if (counters) throw new Error(counters.join(', ') + '. Check SEAM_CONTROLLED_TOKENIZER and SEAM_CONTROLLED_EFFORT_FIELD')
    if (status) throw new Error('Chat Completions HTTP ' + status + '. Check SEAM_CONTROLLED_EFFORT_FIELD and streaming support' +
      (thinking ? ', and server reasoning configuration for thinking_token_budget' : ''))
    if (error.includes('controlled_context_full')) throw new Error('Insufficient context window')
    throw new Error('Unable to count or stream. Check the endpoint, tokenizer response, model ID and key variable')
  }
  const ok = usage.input === usage.reported && !usage.usageMissing
  console.log(JSON.stringify({ ok, model: spec.model.id, effort_field: spec.effortField, counter: usage.source,
    window: usage.window, counted: usage.input, prompt_tokens: usage.reported, completion_tokens: usage.output,
    max_tokens: usage.generation, thinking_token_budget_requested: usage.thinkingTokensRequested,
    thinking_received: message.content.some(part => part.type === 'thinking'), stop_reason: message.stopReason }))
  if (!ok) process.exitCode = 1
}

check().catch(error => {
  console.error(JSON.stringify({ ok: false, error: error instanceof Error ? error.message : 'Model check failed' }))
  process.exitCode = 1
})
