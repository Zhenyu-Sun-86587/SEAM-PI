import type { AgentOptions } from '@earendil-works/pi-agent-core'
import { createAssistantMessageEventStream, type AssistantMessage } from '@earendil-works/pi-ai'
import type { PiModel } from '../pi-agent.js'
import type { Data } from '../types.js'
import { controlledPayload } from './provider.js'

export const defaults = {
  tokens: 4_000_000, builds: 40, deviceSeconds: 14_400, wallSeconds: 21_600,
  window: 262_144, generation: 131_072, thinkingTokens: null as number | null, repairTokens: 0,
  oracleTokens: null as number | null, oracleExperiments: null as number | null,
  compileSeconds: 600, probeSeconds: 120, fullSeconds: 2400,
}
export type Limits = typeof defaults
export type Charge = 'compile' | 'probe' | 'full' | 'verify' | 'independent'
export class Exhausted extends Error {}
export class AttemptTimeout extends Exhausted {}

interface Pending {
  role: string
  input: number
  generation: number
  thinkingTokensRequested?: number
  session?: string
  source: string
  window: number
}

export class TaskBudget {
  readonly limits: Limits
  private readonly start = performance.now()
  private used = { tokens: 0, builds: 0, deviceSeconds: 0 }
  private commission = { tokens: 0, experiments: 0 }
  private pending?: Pending
  constructor(options: Partial<Limits> = {}) {
    for (const [key, value] of Object.entries(options)) {
      if (value === null && (key === 'oracleTokens' || key === 'oracleExperiments' || key === 'thinkingTokens')) continue
      if (!Object.hasOwn(defaults, key) || value === null || !Number.isSafeInteger(value) || value < 0) throw new Error(`Invalid Controlled budget: ${key}`)
    }
    this.limits = { ...defaults, ...options }
    if (!this.limits.generation || !this.limits.probeSeconds || !this.limits.fullSeconds ||
        !this.limits.compileSeconds || !this.limits.window || this.limits.window > 262144 ||
        this.limits.generation > 131072) throw new Error('Invalid Controlled request limits')
  }
  beginCommission() { this.commission = { tokens: 0, experiments: 0 } }
  modelWallReserve(oracle: boolean) {
    const { compileSeconds, fullSeconds, probeSeconds } = this.limits
    return fullSeconds + (oracle ? compileSeconds + probeSeconds + fullSeconds : 0)
  }
  checkUsage(oracle: boolean) {
    const left = this.remaining()
    if (left.tokens < 0 || (oracle && left.oracleTokens < 0)) {
      throw new Exhausted('controlled_token_budget_exhausted')
    }
  }
  remaining() {
    const l = this.limits
    const tokens = l.tokens - this.used.tokens
    const available = tokens - l.repairTokens
    return {
      tokens, builds: l.builds - this.used.builds,
      deviceSeconds: Math.floor(l.deviceSeconds - this.used.deviceSeconds),
      wallSeconds: Math.floor(l.wallSeconds - (performance.now() - this.start) / 1000),
      oracleTokens: l.oracleTokens === null ? available : Math.min(available, l.oracleTokens - this.commission.tokens),
      oracleExperiments: l.oracleExperiments === null ? null : l.oracleExperiments - this.commission.experiments,
      reserved: { tokensForRepair: l.repairTokens, buildsForVerification: 1, secondsForVerification: l.fullSeconds },
    }
  }
  signal(signal: AbortSignal, reserve = 0): AbortSignal {
    const seconds = this.remaining().wallSeconds - reserve
    if (seconds <= 0) throw new Exhausted('wall time exhausted')
    return AbortSignal.any([signal, AbortSignal.timeout(Math.min(seconds * 1000, 2147483647))])
  }
  async measure<T>(action: Charge, count: number, oracle: boolean, signal: AbortSignal,
                   run: (seconds: number, signal: AbortSignal, onLease: (waiting: boolean) => void) => Promise<T>,
                   options: { investigation?: boolean; verificationProbes?: number; repairProbes?: number } = {}): Promise<T> {
    const { compileSeconds, fullSeconds, probeSeconds } = this.limits
    const seconds = action === 'compile' ? compileSeconds : action === 'probe' || action === 'independent' ? probeSeconds : fullSeconds
    const build = ['compile', 'full', 'verify'].includes(action)
    const final = ['verify', 'independent'].includes(action)
    const remain = this.remaining()
    const repair = oracle || options.investigation
    const independent = action === 'independent' ? 0 : (options.verificationProbes ?? 0) * probeSeconds
    const repairSeconds = fullSeconds + (1 + (options.repairProbes ?? 0)) * probeSeconds
    const reserved = (final ? 0 : fullSeconds) + (repair ? repairSeconds : 0) + independent
    const wall = reserved + (repair ? compileSeconds : 0)
    if (oracle && remain.oracleExperiments !== null && count > remain.oracleExperiments) throw new Exhausted('commission experiment limit')
    if (remain.builds < Number(build) + (final ? 0 : 1) + (repair ? 2 : 0)) throw new Exhausted('build budget or verification reserve')
    if (remain.wallSeconds < wall + count * seconds) throw new Exhausted('wall time or verification reserve')
    if (action !== 'compile' && remain.deviceSeconds < reserved + count * seconds) throw new Exhausted('device time or verification reserve')
    const started = performance.now()
    const finishBy = started + count * seconds * 1000
    // Queueing is charged to wall and device budgets. Keep the
    // verification reserves intact. Only the per-attempt clock pauses.
    const latest = started + Math.min(remain.wallSeconds - wall, remain.deviceSeconds - reserved) * 1000
    const deadline = new AbortController()
    let timer: NodeJS.Timeout | undefined
    let queued: number | undefined
    const arm = (until: number) => {
      clearTimeout(timer)
      timer = setTimeout(() => deadline.abort(), Math.min(Math.max(0, until - performance.now()), 2147483647))
      timer.unref()
    }
    const lease = (waiting: boolean) => {
      if (deadline.signal.aborted || action === 'compile') return
      if (waiting) {
        queued = performance.now()
        arm(latest)
      } else if (queued !== undefined) {
        arm(Math.min(latest, finishBy + (performance.now() - queued)))
        queued = undefined
      }
    }
    arm(finishBy)
    if (build) this.used.builds++
    if (oracle) this.commission.experiments += count
    try {
      return await run(seconds, AbortSignal.any([signal, deadline.signal]), lease)
    } catch (error) {
      if (queued !== undefined) {
        if (build) this.used.builds--
        if (oracle) this.commission.experiments -= count
        if (deadline.signal.aborted && !signal.aborted) throw new Exhausted('NPU lease wait exhausted the available wall or device budget')
      }
      if (deadline.signal.aborted && !signal.aborted) throw new AttemptTimeout(`${action} time allocation exhausted`)
      throw error
    } finally {
      clearTimeout(timer)
      if (action !== 'compile') this.used.deviceSeconds += (performance.now() - started) / 1000
    }
  }
  private reserve(role: string, input: number, window: number, limit: number, source: string, session?: string) {
    if (!Number.isSafeInteger(input) || input <= 0 || !Number.isSafeInteger(window) || window <= 0) {
      throw new Error('Invalid provider token count or model window')
    }
    // Let Pi recognize a preflight overflow just as it would a provider rejection.
    if (input >= window) throw new Error('controlled_context_full: context window exceeded')
    const generation = Math.min(limit, window - input)
    this.pending = { role, input, generation, session, source, window }
    return generation
  }
  /** Count the final provider request including tools and retained reasoning on every turn. */
  stream(role: string, spec: PiModel): AgentOptions['streamFn'] {
    return async (model, context, options) => {
      const window = Math.min(this.limits.window, model.contextWindow || 262144)
      try {
        const remain = this.remaining()
        const oracle = role === 'oracle'
        let generation = Math.min(this.limits.generation, model.maxTokens, oracle ? remain.oracleTokens : remain.tokens)
        if (generation <= 0) throw new Exhausted('controlled_token_budget_exhausted')
        if (remain.wallSeconds <= this.modelWallReserve(oracle)) throw new Exhausted('controlled_wall_budget_exhausted')
        if (!spec.countPayload) {
          if (!spec.countTranscript && !model.api.startsWith('faux:')) {
            throw new Error('Controlled requires a provider token counter (countPayload or countTranscript)')
          }
          // Embedded providers supply a counter for their own transcript. The
          // fallback is for Pi's faux provider, whose usage is also estimated.
          const tokens = spec.countTranscript
            ? await spec.countTranscript(context)
            : Math.ceil(JSON.stringify(context.messages).length / 4)
          generation = this.reserve(role, tokens, window, generation, spec.countTranscript ? 'transcript' : 'estimated', options?.sessionId)
        }
        return await spec.streamFn(model, context, {
          ...options, maxRetries: 0, maxTokens: generation, reasoning: 'xhigh',
          onPayload: async (raw, target) => {
            const replacement = await options?.onPayload?.(raw, target)
            const body = replacement === undefined ? raw : replacement
            const request = (max: number) => controlledPayload(body, max, spec.effortField, this.limits.thinkingTokens)
            let payload = request(generation)
            if (spec.countPayload) {
              const count = await spec.countPayload(payload, options?.signal)
              const max = this.reserve(role, count.tokens, Math.min(window, count.window ?? window), generation, count.source, options?.sessionId)
              if (max < generation) payload = request(max)
            }
            if (this.pending && typeof payload.thinking_token_budget === 'number') {
              this.pending.thinkingTokensRequested = payload.thinking_token_budget
            }
            return payload
          },
        })
      } catch (error) {
        const stream = createAssistantMessageEventStream()
        stream.push({ type: 'error', reason: 'error', error: {
          role: 'assistant', content: [], provider: model.provider, api: model.api, model: model.id,
          stopReason: 'error', timestamp: Date.now(), errorMessage: String(error),
          usage: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, totalTokens: 0, cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 } },
        } })
        stream.end()
        return stream
      }
    }
  }
  settle(message: AssistantMessage): Data | undefined {
    const reservation = this.pending
    this.pending = undefined
    if (!reservation) return
    const usage = message.usage
    const count = (n: number) => Number.isSafeInteger(n) && n > 0 ? n : 0
    const reported = count(usage.input) + count(usage.cacheRead) + count(usage.cacheWrite)
    const output = count(usage.output)
    // Chat Completions already includes reasoning in output. Replayed context only consumes window space.
    const spent = output || reservation.generation
    this.used.tokens += spent
    if (reservation.role === 'oracle') this.commission.tokens += spent
    return { ...reservation, reported, output, spent, stopReason: message.stopReason,
      usageMissing: !reported || !output, combinedGenerationLimit: true,
      // A request field is not evidence that the server enforced it.
      separateThinkingLimitSupported: reservation.thinkingTokensRequested === undefined ? false : null }
  }
}
