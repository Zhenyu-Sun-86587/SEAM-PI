import { access, lstat, mkdir, readFile, writeFile } from 'node:fs/promises'
import { dirname, resolve, sep } from 'node:path'
import { Agent, type AgentOptions, type AgentTool, type AgentState } from '@earendil-works/pi-agent-core'
import { contentText, type AssistantMessage, type Model, type TranscriptContext } from '@earendil-works/pi-ai'
import { streamSimple } from '@earendil-works/pi-ai/api/openai-completions'
import { createEditTool, createFindTool, createGrepTool, createReadTool, createWriteTool, type SessionManager } from '@earendil-works/pi-coding-agent'
import { Type } from 'typebox'
import { LocalExecutionBackend, type ContainerExecutionBackend } from './execution-backend.js'
import type { Data } from './types.js'

export interface PiModel extends Pick<AgentOptions, 'streamFn' | 'getApiKey'> {
  model: AgentState['model']
  countPayload?(payload: Data, signal?: AbortSignal): Promise<{ tokens: number; window?: number; source: string }>
  countTranscript?(context: TranscriptContext): Promise<number>
}

export function environmentModel(controlled = false): PiModel {
  const { SEAM_PROVIDER: provider, SEAM_MODEL: id, SEAM_BASE_URL: baseUrl, SEAM_API_KEY_ENV: key } = process.env
  if (!provider || !id || !baseUrl || !key) throw new Error('Set SEAM_PROVIDER, SEAM_MODEL, SEAM_BASE_URL and SEAM_API_KEY_ENV')
  const model: Model<'openai-completions'> = {
    id, name: id, provider, baseUrl, api: 'openai-completions', reasoning: controlled, input: ['text'],
    contextWindow: 262144, maxTokens: controlled ? 131072 : 16384, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    ...(controlled ? { thinkingLevelMap: { xhigh: 'xhigh' } } : {}),
    compat: { supportsStore: false, supportsDeveloperRole: false, maxTokensField: 'max_tokens',
      ...(controlled ? { supportsReasoningEffort: true, requiresThinkingAsText: false, thinkingFormat: 'qwen-chat-template' as const } : {}) },
  }
  const countPayload: PiModel['countPayload'] = async (payload, signal) => {
    const { messages, tools, chat_template_kwargs } = payload
    const endpoint = baseUrl.replace(/\/v1\/?$/, '').replace(/\/$/, '') + '/tokenize'
    const response = await fetch(endpoint, {
      method: 'POST', signal, redirect: 'error',
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${process.env[key]}` },
      body: JSON.stringify({ model: id, messages, tools, chat_template_kwargs, add_generation_prompt: true }),
    })
    if (!response.ok) throw new Error(`Controlled token counting unavailable: /tokenize HTTP ${response.status}`)
    const count = await response.json() as { count: number; max_model_len?: number }
    if (!Number.isSafeInteger(count.count) || count.count <= 0) throw new Error('Controlled /tokenize returned no token count')
    return { tokens: count.count, window: count.max_model_len, source: 'provider_tokenizer' }
  }
  return {
    model, streamFn: (_, context, options) => streamSimple(model, context, options),
    ...(controlled ? { countPayload } : {}),
    getApiKey: () => {
      const value = process.env[key]
      if (!value) throw new Error(`Missing API key in ${key}`)
      return value
    },
  }
}

export const lookupTools = ['read', 'find', 'grep']
export const operatorTools = [...lookupTools, 'write', 'edit', 'bash', 'subagent']

type BashPolicy =
  | { mode: 'bwrap' }
  | { mode: 'container'; backend: ContainerExecutionBackend }

function bashTool(workspace: string, policy: BashPolicy) {
  const { mode } = policy
  const backend = mode === 'container' ? policy.backend : new LocalExecutionBackend()
  const defaultTimeoutMs = 120_000
  const parameters = Type.Object({
    command: Type.String({ minLength: 1 }), workdir: Type.Optional(Type.String()),
    timeoutMs: Type.Optional(Type.Integer({ minimum: 1, maximum: 2_147_483_647 })),
  })
  return {
    name: 'bash', label: 'Bash', description: `Run a shell command in the task workspace. Default timeout: ${defaultTimeoutMs} ms.`, parameters,
    async execute(_id, args, signal = new AbortController().signal) {
      const cwd = resolve(workspace, args.workdir ?? '.')
      const timeoutMs = args.timeoutMs ?? defaultTimeoutMs
      const command = mode === 'container' ? args.command : [
        'bwrap', '--die-with-parent', '--unshare-pid', '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev',
        '--tmpfs', '/tmp', '--setenv', 'TMPDIR', '/tmp', '--bind', workspace, workspace, '--chdir', cwd, 'bash', '-c', args.command,
      ]
      const result = await backend.run(command, { cwd, signal, timeoutMs })
      const output = Buffer.from(`${result.stdout}${result.stderr ? `\nSTDERR:\n${result.stderr}` : ''}`)
      const text = `Exit code: ${result.exit_code}\n${output.subarray(0, 65536).toString()}${output.length > 65536 ? '\n[output truncated at 64 KiB]' : ''}`
      return { content: [{ type: 'text', text }], details: { exitCode: result.exit_code }, isError: result.exit_code !== 0 }
    },
  } satisfies AgentTool<typeof parameters>
}

function workspaceWrites(workspace: string) {
  async function check(path: string): Promise<void> {
    if (path === workspace) return
    if (!path.startsWith(workspace + sep)) throw new Error('Write outside the task workspace')
    await check(dirname(path))
    try {
      const stat = await lstat(path)
      if (stat.isSymbolicLink() || (stat.isFile() && stat.nlink > 1)) throw new Error('Cannot write through a linked path')
    } catch (error) { if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error }
  }
  return {
    async mkdir(path: string) { await check(path); await mkdir(path, { recursive: true }) },
    async writeFile(path: string, content: string) { await check(path); await writeFile(path, content) },
  }
}

export interface ControlledAgent {
  tools: AgentTool[]
  streamFn: AgentOptions['streamFn']
  onUsage(message: AssistantMessage): Promise<void>
}

export function createPiAgent(model: PiModel, workspace: string, allow: readonly string[], bash: BashPolicy = { mode: 'bwrap' }, session?: SessionManager, controlled?: ControlledAgent): Agent {
  const operations = workspaceWrites(workspace)
  const parameters = Type.Object({ prompt: Type.String({ minLength: 1 }) })
  const subagent = {
    name: 'subagent', label: 'Lookup', description: 'Ask a separate read-only agent to investigate one question in this workspace. It receives only your prompt.', parameters,
    async execute(_id, { prompt }, signal) {
      const child = createPiAgent(model, workspace, lookupTools.filter(tool => allow.includes(tool)))
      const text = await promptAgent(child, prompt, signal)
      return { content: [{ type: 'text', text }], details: undefined }
    },
  } satisfies AgentTool<typeof parameters>
  const tools = controlled ? controlled.tools.filter(tool => allow.includes(tool.name)) : allow.map(name => {
    switch (name) {
      case 'read': return createReadTool(workspace)
      case 'find': return createFindTool(workspace)
      case 'grep': return createGrepTool(workspace)
      case 'write': return createWriteTool(workspace, { operations })
      case 'edit': return createEditTool(workspace, { operations: { access, readFile, writeFile: operations.writeFile } })
      case 'bash': return bashTool(workspace, bash)
      case 'subagent': return subagent
      default: throw new Error(`Unsupported Pi tool: ${name}`)
    }
  })
  const agent = new Agent({
    initialState: { model: model.model, tools, messages: session?.buildSessionContext().messages, thinkingLevel: controlled ? 'xhigh' : 'off' },
    streamFn: controlled?.streamFn ?? model.streamFn, getApiKey: model.getApiKey, sessionId: session?.getSessionId(), toolExecution: 'sequential',
  })
  if (controlled) agent.subscribe(async event => {
    if (event.type === 'message_end' && event.message.role === 'assistant') await controlled.onUsage(event.message)
  })
  if (session) agent.subscribe(event => {
    if (event.type !== 'message_end') return
    const { message } = event
    if (message.role === 'user' || message.role === 'assistant' || message.role === 'toolResult') session.appendMessage(message)
  })
  return agent
}

export async function promptAgent(agent: Agent, prompt: string, signal?: AbortSignal): Promise<string> {
  signal?.throwIfAborted()
  const cancel = () => agent.abort()
  signal?.addEventListener('abort', cancel, { once: true })
  try {
    const start = agent.state.messages.length
    await agent.prompt(prompt)
    signal?.throwIfAborted()
    const last = agent.state.messages.at(-1)
    if (agent.state.messages.length <= start || last?.role !== 'assistant') throw new Error('Pi returned no assistant message')
    if (last.stopReason !== 'stop') throw new Error(last.errorMessage || `Pi turn ended: ${last.stopReason}`)
    return contentText(last.content, '')
  } finally { signal?.removeEventListener('abort', cancel) }
}
