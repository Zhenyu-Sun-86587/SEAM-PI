import type { Data } from '../types.js'

export type EffortField = 'top-level' | 'template' | 'both'

export function effortField(value = process.env.SEAM_CONTROLLED_EFFORT_FIELD ?? 'top-level'): EffortField {
  if (value === 'top-level' || value === 'template' || value === 'both') return value
  throw new Error('SEAM_CONTROLLED_EFFORT_FIELD must be top-level, template or both')
}

function object(value: unknown): value is Data {
  return !!value && typeof value === 'object' && !Array.isArray(value)
}

/** Apply the host limits after the caller's payload hook, preserving unrelated settings. */
export function controlledPayload(raw: unknown, generation: number, field: EffortField = 'top-level',
                                  thinkingTokens: number | null = null): Data {
  if (!object(raw) || (raw.chat_template_kwargs !== undefined && !object(raw.chat_template_kwargs))) {
    throw new Error('Invalid Controlled provider payload or chat_template_kwargs')
  }
  const template: Data = { ...raw.chat_template_kwargs, enable_thinking: true, preserve_thinking: true }
  const payload: Data = { ...raw, chat_template_kwargs: template, max_tokens: generation }
  // vLLM 0.35 aliases reasoning_content on chat but not /tokenize. Give
  // both routes the same history, keeping the legacy field for older servers.
  if (Array.isArray(raw.messages)) {
    payload.messages = raw.messages.map(m =>
      object(m) && m.role === 'assistant' && typeof m.reasoning_content === 'string' && m.reasoning == null
        ? { ...m, reasoning: m.reasoning_content } : m)
  }
  delete payload.max_completion_tokens // vLLM would prefer this over the host's max_tokens.
  delete template.thinking_token_budget
  // vLLM counts the forced reasoning end marker against generation, not the thinking budget.
  if (thinkingTokens === null) delete payload.thinking_token_budget
  else payload.thinking_token_budget = Math.min(thinkingTokens, generation - 1)
  if (field === 'top-level') delete template.reasoning_effort
  else template.reasoning_effort = 'xhigh'
  if (field === 'template') delete payload.reasoning_effort
  else payload.reasoning_effort = 'xhigh'
  return payload
}

function tokenCount(body: unknown, render: boolean) {
  if (!object(body)) throw new Error('Invalid Controlled tokenizer response')
  const ids = render ? body.token_ids : body.tokens ?? body.input_ids
  if (ids !== undefined && (!Array.isArray(ids) || !ids.length ||
      !ids.every(token => Number.isSafeInteger(token) && token >= 0))) {
    throw new Error('Invalid Controlled tokenizer token IDs')
  }
  const tokens = render || body.count === undefined ? ids?.length : body.count
  if (typeof tokens !== 'number' || !Number.isSafeInteger(tokens) || tokens <= 0 ||
      (ids && ids.length !== tokens)) throw new Error('Missing or inconsistent Controlled token count')
  const window = body.max_model_len
  if (window !== undefined && (typeof window !== 'number' || !Number.isSafeInteger(window) || window <= 0)) {
    throw new Error('Invalid Controlled tokenizer model window')
  }
  return { tokens, window, source: render ? 'provider_render' : 'provider_tokenizer' }
}

/** Both endpoints render the full chat, including the tool schema. Neither generates tokens. */
export function providerCounter(baseUrl: string, getKey: () => string,
                                mode = process.env.SEAM_CONTROLLED_TOKENIZER ?? 'auto') {
  if (!['auto', 'tokenize', 'render'].includes(mode)) {
    throw new Error('SEAM_CONTROLLED_TOKENIZER must be auto, tokenize or render')
  }
  const base = baseUrl.replace(/\/+$/, '')
  const tokenizer = base.replace(/\/v1$/, '') + '/tokenize'
  let useRender = mode === 'render'
  let modelWindow: number | undefined
  const readCount = async (response: Response, render: boolean) => {
    const count = tokenCount(await response.json(), render)
    // A render-only response may omit the context bound learned earlier.
    if (count.window !== undefined) modelWindow = Math.min(modelWindow ?? count.window, count.window)
    return { ...count, window: modelWindow }
  }
  return async (payload: Data, signal?: AbortSignal) => {
    const post = (url: string, request: Data) => fetch(url, {
      method: 'POST', signal, redirect: 'error',
      headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + getKey() },
      body: JSON.stringify(request),
    })
    const errors: string[] = []
    if (!useRender) {
      const { model, messages, tools, chat_template_kwargs, add_generation_prompt = true } = payload
      const response = await post(tokenizer, { model, messages, tools, chat_template_kwargs, add_generation_prompt })
      if (response.ok) return readCount(response, false)
      await response.body?.cancel()
      errors.push('/tokenize HTTP ' + response.status)
      if (mode !== 'auto' || ![400, 404, 405, 422].includes(response.status)) {
        throw new Error('Controlled token counting unavailable: ' + errors[0] + ' (messages, tools, chat_template_kwargs)')
      }
    }
    // A strict /tokenize can reject tools or template fields. Send the actual
    // chat request to the same server's render endpoint without dropping them.
    const response = await post(base + '/chat/completions/render', payload)
    if (!response.ok) {
      await response.body?.cancel()
      errors.push('/chat/completions/render HTTP ' + response.status)
      throw new Error('Controlled token counting unavailable: ' + errors.join(', ') +
        '. Check tools and chat_template_kwargs with npm run check:controlled-model')
    }
    const count = await readCount(response, true)
    useRender = true
    return count
  }
}
