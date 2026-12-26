import { randomUUID } from 'node:crypto'
import { appendFile, mkdir, readFile, writeFile } from 'node:fs/promises'
import { join, relative } from 'node:path'
import type { ControlledAgent, PiModel } from '../pi-agent.js'
import type { Data, Execution, Handler, Result } from '../types.js'
import { controlledOperations, type DomainBridge } from '../bridge.js'
import { AttemptTimeout, Exhausted, TaskBudget, type Limits } from './budget.js'
import { bad, belongsTo, caseDelta, comparable, compare, covers, failedSignature, fullPass, matchesRegression, mismatchedInputs, valid,
  type Observation, type Regression, type Row, type Trial, type Version, type Comparison } from './evidence.js'
import { ToolProgress } from './progress.js'
import { declaredSourcesReady, pageText, readFileIn, restrictedTools, roleTools, sourceInventory, sourcePath, workspaceTool } from './tools.js'

type Route = 'init' | 'develop' | 'oracle' | 'pack' | 'compile' | 'fast' | 'full' | 'verify' |
  'diagnose' | 'baseline' | 'independent' | 'finish'
type Terminal = 'complete' | 'failed' | 'blocked'
interface Pause {
  version: string
  candidate_sha256: string
  uuid: string
  evidence: [failed: string, passed: string]
  reason: 'comparison_pending' | 'conflicting_observations'
  rejected?: number
}
interface Conflict { failed: Observation; other: Observation; uuid: string }
function opposition(a: Observation, b: Observation, uuid: string): Conflict | undefined {
  const left = a.rows.find(r => r.uuid === uuid)
  const right = b.rows.find(r => r.uuid === uuid)
  if (!left || !right || (left.status === 'PASSED') === (right.status === 'PASSED')) return
  return left.status === 'PASSED' ? { failed: b, other: a, uuid } : { failed: a, other: b, uuid }
}
interface Commission {
  id: string; question: string; criterion: string; version?: string; evidence: string[]
  trigger: string
  correction?: { response: Data; reason: string; invalid: string[] }
}
interface ProbeResponse { records: Observation[]; selection?: Data; unsupported?: string }
interface Failure {
  signature: string
  version: Version
  record: Observation
  details: Set<string>
  algorithm: number
  madeProgress: boolean
}
const clip = (data: unknown, limit = 4000) => JSON.stringify(data ?? null).slice(0, limit)
const string = (value: unknown) => typeof value === 'string' ? value.trim() : ''
const list = (value: unknown) => Array.isArray(value) ? value : []
const short = (record: Observation) => ({
  id: record.id, kind: record.kind, status: record.status, exit_code: record.exit_code,
  summary: record.summary, diagnostic: record.diagnostic, stderr: record.stderr,
  failures: record.rows && bad(record).slice(0, 4), selection: record.selection, error_lookup: record.error_lookup,
})

/** One instance per leased run. Only the host changes routes, permissions or acceptance. */
export class ControlledTask {
  private readonly root: string
  private readonly budget: TaskBudget
  private execution!: Execution
  private route: Route = 'init'
  private outcome?: Terminal
  private reason = 'start'
  private recovery?: string
  private sessions: Record<string, string> = {}
  private readonly fresh = new Set<string>()
  private readonly compactOnRebuild = new Set<string>()
  private algorithm = 1
  private draft = 0
  private card!: Data
  private scaffold!: Data
  private ids: string[] = []
  private readonly evidence = new Map<string, unknown>()
  private readonly lookups = new Map<string, string>()
  // New repair steps reset idle turns. Only a new Pi session resets which
  // immutable cards and declarations have already reached this role.
  private readonly suppliedKnowledge = new Map<string, Set<string>>()
  private readonly versions = new Map<string, Version>()
  private readonly comparisons = new Map<string, Comparison>()
  private readonly observations = new Map<string, Observation>()
  private readonly currentCases = new Map<string, Observation>()
  private readonly lastCases = new Map<string, Row>()
  private priorCases = new Map<string, Row>()
  private readonly counterexamples = new Set<string>()
  private readonly commissions = new Set<string>()
  private readonly repaired = new Set<string>()
  private readonly settledFixes = new Set<string>()
  private readonly excluded = new Set<string>()
  private readonly newExclusions = new Set<string>()
  private readonly failures: Failure[] = []
  private current?: Version
  private previous?: Version
  private compiled?: Observation
  private fast?: Observation
  private primary?: Observation
  private verification?: Observation
  private retriedEvaluation = false
  private retriedDeveloperLength = false
  private firstFullTimeout?: string
  private readonly timedOutImplementations = new Map<string, string[]>()
  private independentCheck?: Observation
  private inputBaseline?: Observation
  private best?: { version: Version; evaluation: string; passed: number; total: number }
  private pause?: Pause
  private readonly conflicts: Conflict[] = []
  private pending?: { result: Observation; uuid: string; conflicting?: Observation; reason: string }
  private commission?: Commission
  private consultation?: Data
  private submission?: Data
  private progress!: ToolProgress
  toolStop?: string
  private report: Data = {}
  private refs: string[] = []
  private readonly regressions = new Map<string, Regression>()
  private readonly regressionChecks = new Map<string, Observation>()
  private readonly riskyCandidates = new Set<string>()
  private observedRisk?: string
  private risk = false
  private published?: string
  private serial = 0
  private readonly started = performance.now()
  constructor(private readonly runId: string, private readonly workspace: string, directory: string,
              private readonly bridge: DomainBridge, limits?: Partial<Limits>) {
    this.root = join(directory, 'controlled')
    this.budget = new TaskBudget(limits)
  }
  private state() {
    return { route: this.route, version: this.current?.id, candidate_sha256: this.current?.candidate_sha256,
      paused: !!this.pause, pause: this.pause,
      pending_conflicts: this.conflicts.length ? this.conflicts.map(c => ({ uuid: c.uuid, evidence: [c.failed.id, c.other.id] })) : undefined,
      input_risk: this.risk, input_risk_evidence: this.observedRisk,
      can_edit: !this.pause && this.route === 'develop', outcome: this.outcome,
      commission: this.commission?.id, oracle_trigger: this.commission?.trigger, budget: this.budget.remaining() }
  }
  private async log(event: string, before: Data, details: Data = {}) {
    const after = this.state()
    const entry = { seq: ++this.serial, run_id: this.runId, event, reason: this.reason, before, after,
      elapsed_ms: Math.round(performance.now() - this.started),
      sessions: this.sessions, evidence: this.refs, allowed_next: this.outcome ? [] : [this.route],
      budget: after.budget, ...details }
    await appendFile(join(this.root, 'decisions.jsonl'), JSON.stringify(entry) + '\n', { mode: 0o600 })
  }
  private go(route: Route, reason: string, refs = this.refs) {
    this.route = route
    this.reason = reason
    this.refs = refs
  }
  private stop(outcome: Exclude<Terminal, 'complete'>, reason: string, recovery?: string) {
    this.revokePass()
    this.outcome = outcome
    this.recovery = recovery
    this.go('finish', reason)
  }
  private async save(id: string, value: unknown) {
    this.evidence.set(id, value)
    await writeFile(join(this.root, 'records', id + '.json'), JSON.stringify(value, null, 2), { flag: 'wx', mode: 0o600 })
  }
  private async call<T>(operation: string, input: Data, signal = this.execution.signal, onLease?: (waiting: boolean) => void): Promise<T> {
    if (['pack', 'publish', 'rollback', 'verify'].includes(operation) && this.pause) throw new Error('Official writes paused')
    const { scope } = this.execution
    const state = { phase_1_5_operator_runtime_configure: scope.state.phase_1_5_operator_runtime_configure }
    const execution = { ...this.execution, signal, scope: { ...scope, state } }
    return await this.bridge.controlled(execution, operation, input, onLease) as T
  }
  private requireVersion() {
    if (!this.current) throw new Error('No current frozen version')
    return this.current
  }
  private revokePass() {
    this.primary = this.verification = this.independentCheck = this.inputBaseline = undefined
  }
  private invalidate() {
    if (this.current) this.previous = this.current
    this.current = this.compiled = this.fast = undefined
    this.revokePass()
    this.retriedEvaluation = false
    this.firstFullTimeout = undefined
    this.currentCases.clear()
    this.regressionChecks.clear()
    this.consultation = undefined
    this.refs = []
    this.report = {}
    this.excluded.clear()
    this.risk = !!this.observedRisk
  }
  private async init() {
    const state = this.execution.scope.state
    const p0 = state.phase_0_operator_env_detect as Data
    const p1 = state.phase_1_operator_runtime_detect as Data | undefined
    const config = state.phase_1_5_operator_runtime_configure as Data | undefined
    if (p0?.framework_execution_status !== 'success' || !p0.validation_passed) {
      return this.stop('blocked', 'invalid_task', clip(p0))
    }
    if (p1?.framework_execution_status !== 'success' || !['ready', 'warning'].includes(String(p1.runtime_status))
        || p1.npu_available !== true || !Number.isSafeInteger(p1.device_count) || Number(p1.device_count) < 1
        || p1.kernelbench_available !== true || list(p1.blocking_issues).length
        || config?.framework_execution_status !== 'success' || config.configuration_status !== 'ready' ||
        list(config.remaining_blocking_issues).length || !config.environment_file) {
      this.refs = ['phase_1_operator_runtime_detect', 'phase_1_5_operator_runtime_configure']
      return this.stop('blocked', 'runtime_unavailable', clip({ issues: p1?.blocking_issues, error: p1?.error, config: config?.error }))
    }
    this.card = JSON.parse(await readFile(join(this.root, 'card.json'), 'utf8'))
    this.ids = this.card.order as string[]
    this.scaffold = await this.call<Data>('scaffold', {})
    this.evidence.set('card', this.card)
    this.evidence.set('research', JSON.parse(await readFile(join(this.root, 'research.json'), 'utf8')))
    this.evidence.set('environment', p1)
    this.go('develop', 'task_ready', ['card', 'research', 'environment'])
  }
  get correcting() { return !!this.commission?.correction }
  private get diagnosticBuild() { return !!this.current && this.compiled?.status === 'completed' && !!this.compiled.build_id }
  private unavailable(role: string, name: string) {
    if (this.correcting) return 'Return the corrected evidence IDs without tools.'
    if (role === 'developer' && name === 'submit' && !this.pause) {
      return 'Submit by replying with the final JSON object {"action":"submit","summary":"...","branches":[]}. Do not call a tool.'
    }
    if (['write', 'edit'].includes(name) && this.pause) return 'Official edits paused. Resolve the conflicting observations first.'
    if (['replay', 'oracle_probe', 'compare_runs'].includes(name)) {
      if (!this.diagnosticBuild) return 'No diagnostic build. Inspect source or compiler evidence instead.'
      const left = this.budget.remaining().oracleExperiments
      if (role === 'oracle' && left !== null && left < (name === 'compare_runs' ? 2 : 1)) return 'Reached the commission experiment limit.'
    }
  }
  activeTools(role: string) { return roleTools[role]!.filter(name => !this.unavailable(role, name)) }
  agent(role: string, model: PiModel): ControlledAgent {
    return {
      limits: this.budget.limits,
      tools: restrictedTools(role, (name, args, signal) => this.tool(role, name, args, signal)),
      toolError: name => this.unavailable(role, name),
      onDenied: (name, reason) => this.log('denied', this.state(), { role, name, reason }),
      afterTools: async () => {
        if (this.correcting) {
          this.toolStop = 'invalid_evidence_correction'
          return
        }
        const ready = this.progress.checkSources && await declaredSourcesReady(this.workspace)
        const { oracleTokens, thinkingTokens } = this.budget.limits
        const commission = role === 'oracle' && oracleTokens !== null && thinkingTokens !== null
          ? { tokensLeft: this.budget.remaining().oracleTokens, thinkingTokens } : undefined
        const { hint, ...turn } = this.progress.finish(role === 'oracle', !!this.pause, ready, commission)
        await this.log('tool_turn', this.state(), { role, ...turn })
        this.toolStop = turn.stop
        const final = turn.signal === 'request_decision' || turn.signal === 'request_finding'
        if (!this.toolStop) return { tools: final ? [] : this.activeTools(role), hint }
      },
      streamFn: this.budget.stream(role, model),
      onUsage: async (message, compaction) => {
        const before = this.state()
        const request = this.budget.settle(message)
        if (!compaction) this.progress.addGeneration(Number(request?.spent ?? 0))
        await this.log('model_request', before, { role, request, compaction, error: message.errorMessage })
        const left = this.budget.remaining()
        return role === 'oracle' ? left.oracleTokens : left.tokens
      },
    }
  }
  begin(execution: Execution) {
    if (execution.phase.id !== 'controlled_' + this.route || !['develop', 'oracle'].includes(this.route)) {
      throw new Error('Unexpected Controlled model phase')
    }
    const oracle = this.route === 'oracle'
    const reserve = this.budget.modelWallReserve(oracle) +
      (this.verificationProbes() + (oracle ? this.repairProbes() : 0)) * this.budget.limits.probeSeconds
    const signal = this.budget.signal(execution.signal, reserve)
    if (!execution.correction) this.progress = new ToolProgress()
    this.toolStop = undefined
    this.execution = { ...execution, signal }
    return this.execution
  }
  sessionKey(role: string) { return role === 'oracle' ? this.commission!.id : 'algorithm-' + this.algorithm }
  async sessionChanged(role: string, id: string, reason: string) {
    const before = this.state()
    const previous = this.sessions[role]
    this.sessions[role] = id
    if (id !== previous) this.suppliedKnowledge.set(role, new Set())
    this.fresh.add(role)
    if (reason === 'window') this.compactOnRebuild.add(role)
    await this.log('session', before, { role, previous, reason })
  }
  async render(execution: Execution) {
    const role = execution.phase.agent!
    let brief: Data
    const fresh = this.fresh.delete(role)
    if (role === 'oracle') {
      const ticket = this.commission!
      if (ticket.correction) {
        const { reason, invalid } = ticket.correction
        return 'Correct the previous verdict once. Return the full JSON object. Cite only supporting IDs from allowed; ' +
          'put paths in finding. If none support it, return unresolved with evidence=[].\n' +
          JSON.stringify({ reason, invalid, allowed: ticket.evidence })
      }
      const { summary, branches } = this.submission ?? {}
      brief = { ...ticket, facts: this.report, excluded: [...this.excluded], scope: 'this commission only',
        submission: this.current && { summary, branches }, pause: this.pause,
        source_files: await sourceInventory(this.workspace), diagnostic_build: this.diagnosticBuild,
        // Historical summaries guide the investigation but are not evidence about this build.
        prior_attempts: this.failures.filter(f => f.version !== this.current).slice(-4).map(f => ({
          stage: f.record.kind, failure: f.signature.slice(0, 600),
          changes: f.version.changes.slice(0, 1200),
        })),
        available_snapshot: this.current?.id, budget: this.budget.remaining(), task: this.card.name }
    } else {
      const files = await sourceInventory(this.workspace)
      const sources: Record<string, string> = {}
      let space = Math.min(24000, Math.floor(this.budget.limits.window / 3))
      if (fresh) for (const file of files) {
        if (space <= 0) break
        sources[file] = (await readFileIn(this.workspace, file)).slice(0, space)
        space -= sources[file]!.length
      }
      const { cases, order, ...contract } = this.card
      const data = this.evidence.get('research') as Data
      brief = { run_id: this.runId, ...this.state(), reason: this.reason, evidence: this.refs,
        task: this.card.name, source_files: files, sources, submission: this.submission,
        diagnostic_build: this.diagnosticBuild,
        counterexamples: [...this.counterexamples], excluded: [...this.excluded],
        regressions: [...this.regressions.values()].map(({ uuid, direction, trial, comparison }) => {
          const { seed, input_fingerprint, input_source, device, sync, independent_inputs } = trial.rows.find(r => r.uuid === uuid)!
          return { uuid, direction, comparison, trial: trial.id, order: trial.order, sync,
            independent_inputs, seed, input_fingerprint, input_source, device }
        }),
        observations: this.report, consultation: this.consultation, decisions_pending: this.reason,
        ...(fresh ? {
          scaffold: this.draft === 0 ? this.scaffold : undefined,
          specification: contract, workloads: order, first_case: (cases as Data)[this.ids[0]!],
          reference_sample: data.reference, knowledge: data.knowledge,
          environment: (this.evidence.get('environment') as Data).target,
          originals: ['card', 'research', 'environment'],
        } : {}),
      }
    }
    const compact = this.compactOnRebuild.delete(role)
    if (compact) {
      // Preserve the full role-specific handoff behind the same evidence ACL.
      // Clipping limits previews only. The provider counts the final request.
      const original = 'brief-' + randomUUID()
      await this.save(original, structuredClone(brief))
      if (role === 'oracle') this.commission!.evidence.push(original)
      const { window, generation } = this.budget.limits
      const limit = Math.max(256, Math.min(4096, Math.floor((window - generation) / 8)))
      const essential = ['pause', 'paused', 'budget', 'version', 'candidate_sha256', 'reason', 'scope', 'knowledge']
      for (const [key, value] of Object.entries(brief)) {
        if (value === undefined || essential.includes(key)) continue
        const text = JSON.stringify(value)
        if (text.length > limit) brief[key] = { preview: text.slice(0, limit), truncated: true }
      }
      brief.original_brief = original
      brief.retrieval = 'Use evidence with original_brief and offset for the full handoff. Read files in pages.'
    }
    if (brief.knowledge) {
      // Budget each group separately so a long header cannot crowd out all guidance.
      const preview = { ...brief.knowledge as Data }
      for (const group of ['declarations', 'cards']) {
        let room = Math.floor(this.budget.limits.window / (compact ? 32 : 4))
        const items = list(preview[group])
        const shown = items.filter(item => {
          const size = JSON.stringify(item).length
          if (size > room) return false
          room -= size
          return true
        })
        preview[group] = shown
        this.progress.knowledge(shown, this.suppliedKnowledge.get(role)!, true)
        if (shown.length < items.length) preview[group + '_omitted'] = items.length - shown.length
      }
      brief.knowledge = preview
    }
    return this.bridge.render({ ...execution, input: { brief } })
  }
  private async original(role: string, args: Data) {
    const id = string(args.id)
    if (role === 'oracle' && !this.commission?.evidence.includes(id)) throw new Error('Evidence not in this commission')
    if (!this.evidence.has(id)) throw new Error('Unknown evidence ID')
    const value = this.evidence.get(id) as Data
    const file = string(args.file)
    if (!file) return pageText(JSON.stringify(value, null, 2), args)
    if (id === 'card' || id === 'research') {
      // A card's source_path identifies reviewed excerpts, never a filesystem capability.
      const research = this.evidence.get('research') as Data
      const cards = list((research.knowledge as Data).cards).filter((entry: Data) => entry.source_path === file)
      if (cards.length) return pageText(JSON.stringify({ cards }, null, 2), args)
    }
    const version = this.versions.get(id)
    if (version && sourcePath(file)) return pageText(await readFileIn(version.snapshot, file), args)
    const paths = value.artifacts as Record<string, string> | undefined
    if (!paths || !Object.hasOwn(paths, file)) throw new Error('Unknown evidence file. Omit file to read the record. Use an exact artifact key or a supplied card source_path.')
    return pageText(await readFileIn(this.root, relative(this.root, paths[file]!)), args)
  }
  private authorize(role: string, name: string, signal: AbortSignal) {
    signal.throwIfAborted()
    this.execution.signal.throwIfAborted()
    this.budget.checkUsage(role === 'oracle')
    if (this.outcome || !roleTools[role]?.includes(name) || this.execution.phase.agent !== role ||
        this.execution.phase.id !== 'controlled_' + this.route) throw new Error('Tool outside authorized role')
    // An earlier call in the same sequential batch can invalidate the build or pause edits.
    const reason = this.unavailable(role, name)
    if (reason) throw new Error(reason)
  }
  private async tool(role: string, name: string, args: Data, signal: AbortSignal) {
    const started = performance.now()
    const before = this.state()
    const argsSummary: Data = { role, name, path: args.path, uuid: args.uuid, id: args.id, file: args.file, offset: args.offset }
    const authorize = () => this.authorize(role, name, signal)
    try {
      authorize()
      let result: unknown
      if (['read', 'edit', 'write'].includes(name)) {
        const { text, changed, substantive } = await workspaceTool(this.workspace, name, args, authorize)
        // Even whitespace invalidates a frozen build, but it cannot renew a stalled investigation.
        if (changed) this.invalidate()
        if (name === 'write' && changed === false && string(args.content)) this.progress.unchangedWrite = true
        if (substantive) {
          this.draft++
          this.progress.edited = true
        }
        Object.assign(argsSummary, { changed, substantive })
        result = text
      } else if (name === 'evidence') result = await this.original(role, args)
      else if (name === 'lookup') {
        const query = string(args.query).slice(0, 240)
        const key = JSON.stringify([this.sessions[role], args.mode, query])
        const previous = this.lookups.get(key)
        Object.assign(argsSummary, { mode: args.mode, query, repeated: !!previous, id: previous, new_items: 0 })
        if (previous) result = { id: previous, note: 'Already supplied. Use evidence with this id to reread.' }
        else {
          const id = 'lookup-' + randomUUID()
          const answer = await this.call<Data>('lookup', args, signal)
          await this.save(id, answer)
          this.lookups.set(key, id)
          if (role === 'oracle') this.commission!.evidence.push(id)
          argsSummary.id = id
          argsSummary.new_items = this.progress.knowledge(
            [...list(answer.results), ...list(answer.symbols), ...list(answer.fallback_cards)],
            this.suppliedKnowledge.get(role)!,
          )
          result = { id, ...answer }
        }
      } else if (name === 'compare_runs' || name === 'replay' || name === 'oracle_probe') {
        result = await this.experiment(role, name, args, signal)
      } else throw new Error('Tool unavailable')
      if ((name === 'read' || name === 'evidence') && string(result) && !string(args.id).startsWith('lookup-')) {
        const key = name === 'evidence' && args.id === 'card' && args.file ? 'research' : args.path ?? args.id
        this.progress.note(name, key, args.file, args.offset ?? 0)
      }
      argsSummary.returned_bytes = Buffer.byteLength(typeof result === 'string' ? result : JSON.stringify(result))
      await this.log('tool', before, { ...argsSummary, duration_ms: Math.round(performance.now() - started) })
      return result
    } catch (error) {
      await this.log('denied', before, { ...argsSummary, duration_ms: Math.round(performance.now() - started), reason: String(error) })
      throw error
    }
  }
  private repairProbes() {
    const count = (failed: Observation | undefined, uuid: string) =>
      failed?.rows.find(row => row.uuid === uuid)?.sync === 'blocking' ? 2 : 1
    return this.regressions.size + this.conflicts.reduce((sum, c) => sum + count(c.failed, c.uuid), 0) +
      (this.pause ? count(this.observations.get(this.pause.evidence[0]!), this.pause.uuid) : 0)
  }
  private verificationProbes() {
    if (!this.risk) return 0
    // Reserve a same-device baseline for cases without a measured seed and fingerprint.
    const known = new Set<string>()
    for (const run of [this.primary, this.verification]) {
      for (const row of run?.rows ?? []) if (row.seed !== null && row.input_fingerprint) known.add(row.uuid)
    }
    return known.size === this.ids.length ? 1 : 2
  }
  private async probes(kind: string, params: Data, count = 1, oracle = false, signal = this.execution.signal) {
    const version = this.requireVersion()
    const response = await this.budget.measure(kind === 'independent' ? 'independent' : 'probe', count, oracle, signal,
      (timeout, deadline, lease) => this.call<ProbeResponse>(kind, { ...params, timeout, version }, deadline, lease),
      { investigation: kind === 'compare' || kind === 'replay', verificationProbes: this.verificationProbes(),
        repairProbes: this.repairProbes() })
    for (const record of response.records) {
      await this.record(record)
      if (['compare', 'replay', 'oracle_probe'].includes(kind) && valid(record)) {
        this.progress.note('measurement', record.rows.map(r => [r.uuid, r.device, r.sync, r.independent_inputs,
          r.input_fingerprint, r.status, r.phase, r.error_details]))
      }
    }
    return response
  }
  private async experiment(role: string, name: string, args: Data, signal: AbortSignal) {
    const version = this.requireVersion()
    const uuids = name === 'oracle_probe' ? args.uuids as string[] : [string(args.uuid)]
    const uuid = uuids.at(-1)!
    const priorRefs = this.refs
    if (uuids.some(id => !this.ids.includes(id))) throw new Error('Unknown workload UUID')
    if (role === 'oracle' && this.commission?.version !== version.id) throw new Error('Stale commission')
    const reference = this.pause?.uuid === uuid ? this.observations.get(this.pause.evidence[0]!) : this.currentCases.get(uuid)
    const original = reference?.rows.find(r => r.uuid === uuid)
    const required_device = original?.device
    const independent = original?.independent_inputs ?? false
    if (name === 'replay') {
      const response = await this.probes('replay', {
        required_device, trials: [{ uuids: [uuid], sync: args.sync, independent }],
      }, 1, false, signal)
      this.observe(response.records, true)
      this.refs = [...new Set([...priorRefs, ...response.records.map(r => r.id)])]
      return response.records.map(record => ({ ...short(record), pause: this.pause }))
    }
    if (!string(args.prediction) || !string(args.falsifier)) throw new Error('Prediction and falsifier are required')
    if (name === 'oracle_probe') {
      if (args.markers && uuids.length !== 1) throw new Error('Use markers with one UUID only')
      const trial = { uuids, sync: args.sync ?? 'async', independent: true, markers: args.markers }
      const id = 'probe-' + randomUUID()
      await this.log('prediction', this.state(), { role, id, ...args, trials: 1 })
      const { records: [record], unsupported } = await this.probes(name, { required_device, trials: [trial] }, 1, true, signal)
      if (!record) throw new Error(unsupported || 'No probe for this version')
      this.commission!.evidence.push(record.id)
      await this.log('oracle_probe', this.state(), { role, id, evidence: [record.id] })
      return { ...short(record), diagnostic_only: true, complete: valid(record), order: record.order }
    }
    const trials: Trial[] = []
    const factor = string(args.factor)
    const id = 'comparison-' + randomUUID()
    const repeats = Number(args.repeats ?? 2)
    const order = reference && reference.order.indexOf(uuid) > 0 ? reference.order : this.ids
    if (factor === 'order' && order.indexOf(uuid) < 1) throw new Error('No preceding workload in public order')
    const movedFirst = factor === 'order' ? [uuid, ...order.filter(id => id !== uuid)] : [uuid]
    for (let i = 0; i < repeats; i++) {
      trials.push({ uuids: factor === 'order' ? order : [uuid], sync: 'async',
        independent: factor !== 'inputs' && independent },
      { uuids: movedFirst, sync: factor === 'blocking' ? 'blocking' : 'async', independent: factor === 'inputs' || independent })
    }
    await this.log('prediction', this.state(), { role, id, ...args, trials: trials.length })
    const response = await this.probes('compare', { trials, required_device }, trials.length, role === 'oracle', signal)
    const result = compare(id, version, args, trials, response.records)
    this.observe(response.records, true)
    if (this.pause) result.applies_to_pause = this.matchesPause(result, this.pause)
    this.comparisons.set(id, result)
    if (result.stable) this.progress.note('contrast', uuid, factor, result.fix_direction)
    if (result.eliminated && result.applies_to_pause !== false && !this.excluded.has(result.eliminated)) {
      this.excluded.add(result.eliminated)
      this.newExclusions.add(result.eliminated)
    }
    this.refs = [...new Set([...priorRefs, id])]
    if (role === 'oracle') this.commission!.evidence.push(id, ...result.evidence)
    await this.save(id, result)
    await this.log('comparison', this.state(), { role, id, stable: result.stable,
      applies_to_pause: result.applies_to_pause, eliminated: result.eliminated })
    return { ...result, pause: this.pause }
  }
  private noteInputRisk(id: string) {
    // Evidence of actual aliasing survives resubmission, rollback and repairs.
    this.observedRisk ??= id
    this.risk = true
  }
  private async record(record: Observation) {
    if (record.mode === 'probe' && record.rows.some(r => r.library_id &&
        r.library_id !== this.compiled?.build_id)) record.status = 'library_mismatch'
    await this.save(record.id, record)
    if (!belongsTo(this.requireVersion(), record)) throw new Error('Evaluation is not for the current frozen candidate')
    // A reduced sequence or marked input is evidence for this commission only.
    if (record.kind === 'oracle_probe') return
    this.observations.set(record.id, record)
    if (record.input_risk || record.kind === 'compare' && valid(record) && bad(record).some(r => r.independent_inputs)) {
      this.noteInputRisk(record.id)
    }
    this.refs = [record.id]
  }
  private delegate(question: string, criterion: string, key: string, trigger: string) {
    if (!question || !criterion || this.commissions.has(key)) {
      this.go('develop', 'no_new_investigation', this.refs)
      return
    }
    this.commissions.add(key)
    this.budget.beginCommission()
    // A previous ticket, its answer, private handoff and predictions are never
    // delegated. Share only the current snapshot and its raw observations.
    const evidence = new Set(['card', 'research', 'environment'])
    if (this.current) {
      evidence.add(this.current.id)
      for (const ref of [...this.refs, ...(this.pause?.evidence ?? [])]) {
        for (const id of this.comparisons.get(ref)?.evidence ?? [ref]) {
          const record = this.observations.get(id)
          if (record && belongsTo(this.current, record)) evidence.add(id)
        }
      }
    }
    this.commission = { id: 'commission-' + randomUUID(), question, criterion, trigger, version: this.current?.id,
      evidence: [...evidence] }
    this.go('oracle', 'independent_investigation')
  }
  private async review() {
    const response = this.execution.scope.state.response as Data
    if (response.framework_execution_status !== 'success') {
      const reason = string(response.reason) || string(response.error) || string(response.failure_kind)
      const left = this.budget.remaining()
      const truncated = response.failure_kind === 'generation_truncated'
      const overflow = response.failure_kind === 'context_window_exceeded'
      const exhausted = /controlled_\w+_budget_exhausted|wall time|TimeoutError/.test(reason) || response.failure_kind === 'phase_timeout' ||
        (truncated && (this.route === 'oracle' ? left.oracleTokens : left.tokens) <= 0)
      if (this.route === 'oracle' && (this.toolStop || this.correcting || exhausted || truncated || overflow)) {
        const outcome = exhausted ? 'commission_budget_exhausted' : this.correcting ? 'rejected_advice' : String(response.failure_kind)
        return this.returnAdvice(response, outcome, { reason })
      }
      if (response.failure_kind === 'development_stalled') {
        const key = 'stalled:' + this.draft
        if (this.commissions.has(key)) return this.stop('failed', 'development_stalled', 'No new evidence or edit after independent advice.')
        return this.delegate('What is the smallest next change that would get this draft to a useful build or test?',
          'Identify a concrete blocker in the draft or latest observations. Cite evidence and propose one check.', key, 'development_stalled')
      }
      if (overflow) return this.stop('failed', 'context_window_exceeded', 'Increase the window for the compact handoff: ' + reason)
      if (exhausted) return this.stop('failed', 'budget_exhausted', reason)
      // Pi already rejects incomplete tool calls. A long plain response
      // after tools can end the turn without any decision. Continue once in
      // the same session, with the original permissions and budget.
      if (truncated && this.route === 'develop' && !this.pause && response.tool_activity === true &&
          !this.retriedDeveloperLength && left.tokens >= this.budget.limits.generation) {
        this.retriedDeveloperLength = true
        this.report.truncated_turn = 'Your last response reached the output limit without a decision. Prior tool results still apply. Use a small edit or write call for source changes. Keep your final JSON decision short.'
        return this.go('develop', 'retry_truncated_turn')
      }
      if (truncated) return this.stop('failed', 'generation_truncated', 'The model hit an output limit. Retry with smaller edits or a larger generation allowance.')
      const external = response.failure_kind === 'runtime_turn_failed' || response.failure_kind === 'phase_timeout'
      return this.stop(external ? 'blocked' : 'failed', external ? 'model_unavailable' : 'no_verifiable_solution', reason)
    }
    this.budget.checkUsage(this.route === 'oracle')
    if (this.route !== 'oracle' && response.action === 'consult' && this.pause?.reason !== 'comparison_pending') {
      const question = string(response.question)
      const source = this.current?.implementation_sha256 ?? this.draft
      const key = `question:${this.algorithm}:${this.route}:${source}:${this.pause?.uuid ?? ''}:${question.toLowerCase()}`
      return this.delegate(question, string(response.criterion), key, 'consult')
    }
    if (this.route === 'oracle') {
      const commission = this.commission!
      const ids = list(response.evidence)
      const invalid = ids.filter(id => !commission.evidence.includes(id))
      const stale = commission.version !== this.current?.id || invalid.some(id => this.evidence.has(id))
      const reason = stale ? 'evidence outside this commission' : invalid.length ? 'unknown evidence ID' :
        response.verdict !== 'unresolved' && !ids.length ? 'missing evidence' : undefined
      if (reason && !stale && !commission.correction && this.budget.remaining().oracleTokens > 0) {
        commission.correction = { response, reason, invalid }
        return this.go('oracle', 'correct_evidence')
      }
      return reason ? this.returnAdvice(response, 'rejected_advice', { reason, invalid }) :
        this.returnAdvice(response, 'investigation_returned')
    }
    if (this.route !== 'develop') throw new Error('Unexpected response')
    if (response.action === 'stop') return this.stop('failed', 'no_verifiable_solution', string(response.reason) || 'Review the remaining counterexamples')
    if (this.pause?.reason === 'comparison_pending') return this.go('baseline', 'need_comparable_baseline')
    if (response.action === 'replan') {
      this.algorithm++
      this.report.algorithm_change = string(response.reason)
      this.newExclusions.clear()
      return this.go('develop', 'algorithm_change')
    }
    if (response.action === 'resume') return this.resume(response)
    if (this.pause) return this.go('develop', 'paused_submission_rejected')
    if (response.action === 'rollback') {
      const target = [...this.versions.values()].find(v => v.candidate_sha256 === response.candidate_sha256)
      if (!target) return this.go('develop', 'unknown_rollback_target')
      await this.call('rollback', { version: target })
      this.draft++
      this.invalidate()
      if (response.incompatible === true) this.algorithm++
      return this.go('develop', 'rollback_requires_revalidation', [target.id])
    }
    if (response.action !== 'submit') throw new Error('Unrecognized developer action')
    this.submission = response
    this.go('pack', 'source_submitted')
  }
  private async returnAdvice(response: Data, reason: string, rejection?: Data) {
    const commission = this.commission!
    await this.save(commission.id, { commission, response, stale: !!rejection })
    this.commission = undefined
    this.consultation = rejection ? { verdict: 'unresolved', ...rejection } : response
    const refs = [...this.refs, commission.id]
    if (this.pause?.reason === 'comparison_pending') return this.go('baseline', 'need_comparable_baseline', refs)
    this.go('develop', reason, refs)
  }
  private matchesPause(comparison: Comparison, lock: Pause) {
    const original = this.observations.get(lock.evidence[0]!)
    const contrast = comparison.failed_evidence && this.observations.get(comparison.failed_evidence)
    const failed = original?.rows.find(row => row.uuid === lock.uuid)
    if (!failed || failed.status === 'PASSED' || !contrast) return false
    const reproduced = contrast.rows.find(row => row.uuid === lock.uuid)
    if (comparison.factor === 'inputs') {
      // The failing copy can differ in storage from the original. Match the
      // original input source to the arm that used the same storage policy.
      const same = this.observations.get(comparison.evidence[failed.independent_inputs ? 1 : 0]!)
        ?.rows.find(row => row.uuid === lock.uuid)
      if (!same || !comparable(failed, same)) return false
    }
    if (comparison.factor === 'order' && (!original || original.rows.length !== contrast.rows.length ||
        !original.rows.every((row, i) => comparable(row, contrast.rows[i]!) && row.sync === contrast.rows[i]!.sync))) return false
    return lock.reason === 'conflicting_observations' && comparison.version_id === this.current?.id && lock.version === this.current?.id &&
      comparison.candidate_sha256 === lock.candidate_sha256 && comparison.uuid === lock.uuid &&
      !!reproduced && comparable(failed, reproduced, comparison.factor !== 'inputs') && failed.sync === reproduced.sync &&
      failed.status === reproduced.status && failed.phase === reproduced.phase
  }
  private resume(response: Data) {
    const lock = this.pause
    const comparison = this.comparisons.get(string(response.evidence_id))
    const regression = response.regression as Data | undefined
    if (!lock || !comparison || !this.matchesPause(comparison, lock) || response.candidate_sha256 !== lock.candidate_sha256 ||
        !comparison.comparable || !comparison.stable || !comparison.eliminated ||
        !comparison.fix_direction || response.fix_direction !== comparison.fix_direction || !string(response.repair) ||
        regression?.uuid !== lock.uuid || regression?.sync !== 'async') {
      if (lock) {
        lock.rejected = (lock.rejected ?? 0) + 1
        const hasContrast = [...this.comparisons.values()].some(c => c.stable && this.matchesPause(c, lock))
        if (lock.rejected === 2 && !hasContrast) {
          return this.delegate(`What explains the conflicting outcomes for ${lock.uuid}?`,
            'Find a reproducible contrast for the paused case, or identify the missing control.',
            `conflict:${lock.version}:${lock.uuid}`, 'unresolved_conflict')
        }
      }
      return this.go('develop', 'resume_evidence_insufficient')
    }
    const failed = this.observations.get(comparison.failed_evidence!)!
    // A blocking-only failure needs both its exact replay and the promised
    // async control. An independent failure must replay with independent data.
    const required = [failed]
    if (failed.rows[0]!.sync === 'blocking') required.push(this.observations.get(comparison.evidence[0]!)!)
    for (const trial of required) {
      const key = JSON.stringify([lock.uuid, trial.rows.map(r =>
        [r.uuid, r.device, r.sync, r.independent_inputs, r.input_source, r.seed, r.input_fingerprint])])
      this.regressions.set(key, { uuid: lock.uuid, direction: comparison.fix_direction, trial, comparison: comparison.id })
    }
    this.report = { ...this.report, repair: response.repair, regression, comparison: comparison.id }
    this.release('controlled_contrast_authorized', [...lock.evidence, comparison.id])
  }
  private async pack() {
    if (this.pause) throw new Error('Paused candidate cannot be replaced')
    this.invalidate()
    const result = await this.call<{ version?: Version; error?: string; diagnostic?: Data }>('pack', { previous: this.previous })
    if (!result.version) {
      this.report = { pack_error: result.error, diagnostic: result.diagnostic }
      return this.go('develop', result.diagnostic ? 'python_syntax_error' : 'pack_rejected', [])
    }
    const version = result.version
    if (version.run_id !== this.runId) throw new Error('Wrong task snapshot')
    this.current = version
    this.priorCases = new Map(this.lastCases)
    this.versions.set(version.id, version)
    await this.save(version.id, version)
    if (this.submission?.input_risk === true || version.input_risk) this.riskyCandidates.add(version.candidate_sha256)
    this.risk = !!this.observedRisk || this.riskyCandidates.has(version.candidate_sha256)
    this.report = { changes: version.changes }
    const timeouts = this.timedOutImplementations.get(version.implementation_sha256)
    if (timeouts) {
      this.refs = timeouts
      return this.stop('failed', 'repeated_evaluation_timeout', 'This implementation already exhausted two full attempts. Change the implementation before rerunning.')
    }
    // Full Eval compiles its own copy. On the last repair, two builds can
    // still fund full plus clean verification, but not an extra diagnostic
    // build. Never omit the diagnostic library for a required regression.
    const left = this.budget.remaining()
    const lastRepair = (this.failures.length > 0 || this.timedOutImplementations.size > 0) &&
      left.builds === 1 + left.reserved.buildsForVerification &&
      !this.regressions.size && !this.risk
    this.go(lastRepair ? 'full' : 'compile', 'candidate_frozen', [version.id])
  }
  private async compile() {
    const version = this.requireVersion()
    const result = await this.budget.measure('compile', 1, false, this.execution.signal, (timeout, signal) =>
      this.call<Observation>('compile', { version, timeout }, signal), { verificationProbes: this.verificationProbes() })
    await this.record(result)
    this.compiled = result
    this.report = { changes: version.changes, ...short(result) }
    if (result.status === 'unsupported') {
      if (this.regressions.size) return this.stop('blocked', 'regression_unavailable', 'Restore the diagnostic builder')
      return this.go('full', 'diagnostic_build_unsupported')
    }
    if (result.status !== 'completed' || !result.build_id) {
      if (result.exit_code === 124) return this.stop('failed', 'budget_exhausted', 'Compiler timed out')
      return this.repair(result)
    }
    this.go('fast', 'build_succeeded')
  }
  private updateCases(result: Observation) {
    const delta = caseDelta(this.ids, result, this.priorCases)
    const neighbors = bad(result).slice(0, 4).map(failure => {
      const passing = result.rows.filter(row => row.status === 'PASSED')
      const neighbor = passing.sort((a, b) => Math.abs(a.position - failure.position) - Math.abs(b.position - failure.position))[0]
      return { failure: failure.uuid, passing: neighbor?.uuid,
        case: neighbor && (this.card.cases as Data)[neighbor.uuid] }
    })
    this.report = { changes: this.current?.changes, ...short(result), delta, neighbors }
    if (!valid(result)) return
    for (const row of result.rows) {
      const previous = this.lastCases.get(row.uuid)
      if (row.status !== 'PASSED') {
        this.counterexamples.add(row.uuid)
        this.repaired.delete(row.uuid)
        this.settledFixes.delete(row.uuid)
      } else if (this.counterexamples.has(row.uuid) && previous?.status === 'PASSED') {
        this.repaired.add(row.uuid)
      }
      this.lastCases.set(row.uuid, row)
    }
  }
  private async runFast() {
    // The representative set can reorder or omit the very predecessors that
    // caused the failure. Replay each committed trial in its own clean process.
    for (const [key, { uuid, trial, comparison }] of this.regressions) {
      const { device, sync, independent_inputs } = trial.rows[0]!
      const { records } = await this.probes('regression', {
        required_device: device, trials: [{ uuids: trial.order, sync, independent: independent_inputs }],
      })
      const check = records[0]
      this.refs = [comparison, trial.id, ...records.map(r => r.id)]
      if (!check || check.status === 'unsupported') {
        return this.stop('blocked', 'regression_unavailable', 'Restore the diagnostic runner')
      }
      if (records.length !== 1 || !matchesRegression(trial, check, this.compiled?.build_id)) {
        return this.stop('blocked', 'missing_async_regression', 'Repeat the recorded order, device, sync and inputs on the rebuilt library: ' + uuid)
      }
      this.regressionChecks.set(key, check)
      this.updateCases(check)
      this.observe([check])
      if (this.pause) return
      if (bad(check).length) return this.failure(check)
    }
    const failures = [...new Set([...this.counterexamples, ...[...this.regressions.values()].map(r => r.uuid)])]
    const passed = [...this.lastCases.values()].filter(row => row.status === 'PASSED').map(row => row.uuid)
    const branches = list(this.submission?.branches)
    let response: ProbeResponse
    const attempt = randomUUID().replaceAll('-', '')
    try {
      response = await this.probes('fast', { failures, passed, branches, attempt })
    } catch (error) {
      if (!(error instanceof AttemptTimeout) || this.execution.signal.aborted) throw error
      // A partial trace is not a verdict. The same host deadline can expire
      // before Python gets a chance to write its inconclusive observation.
      const path = `probes/fast-${attempt}/progress.json`
      const last = await readFile(join(this.root, path), 'utf8').then(s => JSON.parse(s)).catch(() => undefined)
      // A last-seen phase is a diagnostic hint only. The helper may have
      // stopped before entering evaluation, or after returning from it.
      if (this.ids.includes(last?.uuid) && ['reference', 'evaluation', 'synchronize', 'postcheck', 'recorded'].includes(last.phase)) {
        this.report.fast_timeout = { uuid: last.uuid, last_phase: last.phase, verdict: null }
      }
      const id = await this.saveTimeout('fast', error, { path, progress: this.report.fast_timeout })
      this.refs = [id]
      if (this.regressions.size) return this.stop('blocked', 'invalid_fast_evidence', error.message)
      return this.go('full', 'fast_timeout', this.refs)
    }
    const { records, selection } = response
    const result = records[0]
    if (!result || result.status === 'unsupported') {
      if (this.regressions.size) return this.stop('blocked', 'regression_unavailable', 'Restore the diagnostic runner')
      return this.go('full', 'fast_unsupported')
    }
    this.fast = result
    this.refs = [result.id, ...[...this.regressionChecks.values()].map(r => r.id)]
    this.updateCases(result)
    this.report.selection = selection
    if (!valid(result)) {
      if (this.regressions.size || result.status === 'library_mismatch') return this.stop('blocked', 'invalid_fast_evidence', 'Rebuild the diagnostic library')
      if (await this.reproduceFastFault(result)) return
      return this.go('full', 'fast_inconclusive')
    }
    this.observe([result])
    if (this.pause) return
    if (bad(result).length) return this.failure(result)
    this.go('full', 'fast_pass_is_diagnostic')
  }
  // A candidate exception can leave the stream unusable for the next reference.
  // Keep the mixed run invalid. Only a fresh, comparable failing prefix can
  // justify another edit. A successful replay never grants a pass.
  private async reproduceFastFault(result: Observation) {
    if (result.status !== 'completed' || result.exit_code !== 0 || result.kind !== 'fast' ||
        !covers(result.expected, result) || !result.rows.every((r, i) => r.uuid === result.expected[i])) return false
    const end = result.rows.findIndex(r => r.phase === 'reference')
    if (end <= 0) return false
    const prefix = result.rows.slice(0, end)
    const fault = prefix.at(-1)!
    if (fault.phase !== 'candidate' || fault.status !== 'RUNTIME_ERROR' || fault.device === null ||
        prefix.some(r => r.missing.length || r.sync !== 'async')) return false
    const { records } = await this.probes('diagnose', {
      required_device: fault.device, trials: [{ uuids: prefix.map(r => r.uuid), sync: 'async' }],
    })
    this.refs = [...this.refs, ...records.map(r => r.id)]
    const replay = records[0]
    if (!replay || !valid(replay) || replay.rows.length !== prefix.length ||
        !replay.rows.every((r, i) => comparable(r, prefix[i]!) && r.sync === prefix[i]!.sync &&
          r.status === prefix[i]!.status && r.phase === prefix[i]!.phase)) return false
    this.updateCases(replay)
    this.report.inconclusive_fast = result.id
    this.observe([replay])
    if (!this.pause) await this.failure(replay)
    return true
  }
  private failure(result: Observation) {
    const failed = bad(result)
    const missing = failed.find(r => r.status === 'INCORRECT_NUMERICAL' && !r.error_details && !r.log)
    if (missing && this.compiled?.status === 'completed') {
      this.pending = { result, uuid: missing.uuid, reason: 'missing_error_details' }
      return this.go('diagnose', 'request_coordinate_and_both_values')
    }
    this.repair(result)
  }
  private repair(record: Observation, supplement?: Observation) {
    const version = this.requireVersion()
    const signature = failedSignature(record)
    const previous = this.failures.at(-1)
    const repeated = previous?.signature === signature
    const cycle = !repeated && this.failures.at(-2)?.signature === signature
    const matching = repeated ? previous : cycle ? this.failures.at(-2) : undefined
    const changed = previous && previous.version.implementation_sha256 !== version.implementation_sha256
    const currentRows = record.rows ?? []
    const passedCompile = previous?.record.mode === 'compile' && record.mode !== 'compile'
    const advanced = passedCompile || currentRows.some(row => row.phase === 'correctness' &&
      previous?.record.rows?.some(last => last.uuid === row.uuid && ['runtime', 'candidate', 'compile'].includes(last.phase)))
    const stable = [...this.repaired].filter(id => !this.settledFixes.has(id))
    for (const id of stable) this.settledFixes.add(id)
    const eliminated = [...this.newExclusions]
    this.newExclusions.clear()
    const progress = advanced || stable.length > 0 || !!eliminated.length
    const details = new Set(currentRows.filter(r => r.error_details).map(r => r.uuid))
    for (const extra of supplement?.rows ?? []) {
      if (extra.error_details && currentRows.some(r => comparable(r, extra) && r.status === extra.status && r.phase === extra.phase)) {
        details.add(extra.uuid)
      }
    }
    const newDetails = [...details].some(uuid => !(matching ?? previous)?.details.has(uuid))
    const reason = passedCompile ? 'advanced_past_compile' : repeated || cycle ? 'repeat_reviewed' : 'repair_in_session'
    // Three different failures can also mean we reached new code or tested more cases.
    const earlier = this.failures.at(-2)
    const drifting = earlier && previous && earlier.algorithm === this.algorithm && !previous.madeProgress && !repeated && !cycle &&
      previous.signature !== earlier.signature && previous.version.implementation_sha256 !== earlier.version.implementation_sha256 &&
      earlier.record.kind === record.kind && previous.record.kind === record.kind &&
      (record.mode === 'compile'
        ? !!record.diagnostic?.symbol && [earlier, previous].every(f => f.record.diagnostic?.symbol === record.diagnostic?.symbol)
        : covers(record.expected, earlier.record) && covers(record.expected, previous.record) &&
          bad(record).length >= bad(previous.record).length && bad(previous.record).length >= bad(earlier.record).length)
    this.report.progress = { signature, repeated, cycle, drifting, changed, advanced, stable_fixes: stable, eliminated, newDetails, progress }
    this.failures.push({ signature, version, record, details, algorithm: this.algorithm, madeProgress: progress || newDetails })
    // Every repair needs a fresh compile. Keep the failed observation, but
    // never start a new model turn if even that compile cannot be funded.
    const left = this.budget.remaining()
    if (left.builds <= left.reserved.buildsForVerification) {
      return this.stop('failed', 'budget_exhausted', 'No repair build available beyond the verification reserve')
    }
    if (changed && (repeated || cycle || drifting) && !progress && !newDetails) {
      const key = drifting ? `drift:${this.algorithm}:${record.mode}` :
        cycle ? 'cycle:' + [previous.signature, signature].sort().join('|') : 'repeat:' + signature
      if (!this.commissions.has(key)) {
        return this.delegate(drifting ? 'Why are successive fixes moving the failure instead of resolving it?' :
          'Which observation distinguishes the remaining causes of ' + signature + '?',
          'Use a minimal discriminating check. Return evidence or the next test. No score-based inference.', key,
          drifting ? 'drifting_failures' : cycle ? 'alternating_failures' : 'repeated_failure')
      }
    }
    this.go('develop', reason)
  }
  private observe(records: Observation[], inTool = false) {
    for (const record of records) {
      if (!valid(record)) continue
      for (const row of record.rows) {
        // Intentional input separation is checked by the independent gate.
        if (row.independent_inputs) continue
        const other = this.currentCases.get(row.uuid)
        const pair = other && opposition(record, other, row.uuid)
        if (pair) this.conflict(pair, inTool)
        this.currentCases.set(row.uuid, record)
      }
    }
  }
  private conflict(pair: Conflict, inTool = false) {
    const { failed, other, uuid } = pair
    if (this.pause) {
      if (uuid !== this.pause.uuid && !this.conflicts.some(c => c.uuid === uuid)) this.conflicts.push(pair)
      return
    }
    const v = this.requireVersion()
    const a = failed.rows.find(r => r.uuid === uuid)!
    const b = other.rows.find(r => r.uuid === uuid)!
    const needsBaseline = !comparable(a, b)
    if (needsBaseline) this.pending = { result: failed, uuid, conflicting: other, reason: 'incomparable' }
    this.pause = { version: v.id, candidate_sha256: v.candidate_sha256, uuid,
      evidence: [failed.id, other.id], reason: needsBaseline ? 'comparison_pending' : 'conflicting_observations' }
    this.report.conflict = [failed, other].map(o => ({ id: o.id, order: o.order, row: o.rows.find(r => r.uuid === uuid) }))
    // Keep the live Pi role until review so read-only tools remain usable.
    this.go(inTool ? this.route : needsBaseline ? 'baseline' : 'develop',
      needsBaseline ? 'need_comparable_baseline' : 'conflicting_observations', this.pause.evidence)
  }
  private release(reason: string, refs: string[]) {
    this.pause = undefined
    delete this.report.conflict
    const next = this.conflicts.shift()
    if (!next) return this.go('develop', reason, refs)
    this.conflict(next)
    this.go(this.route, reason, [...new Set([...refs, ...this.refs])])
  }
  private async diagnose(baseline: boolean) {
    const pending = this.pending!
    this.pending = undefined
    const { result, uuid } = pending
    const failed = result.rows.find(r => r.uuid === uuid)!
    const independent = failed.independent_inputs
    const trials: Trial[] = [{ uuids: [uuid], sync: 'blocking', independent }]
    if (baseline) {
      const batch = pending.conflicting && pending.conflicting.order.length > result.order.length
        ? pending.conflicting : result
      trials.unshift({ uuids: batch.order, sync: 'async', independent })
    }
    const required_device = failed.device ?? pending.conflicting?.rows.find(r => r.uuid === uuid)?.device
    const { records } = await this.probes(baseline ? 'baseline' : 'diagnose', { trials, required_device }, trials.length)
    this.refs = [result.id, ...(pending.conflicting ? [pending.conflicting.id] : []), ...records.map(r => r.id)]
    this.report.supplement = records.map(short)
    if (records.length !== trials.length || records.some(r => !valid(r))) {
      if (baseline) return this.stop('blocked', 'baseline_unavailable', 'Restore comparable input and loaded library evidence')
      return this.repair(result)
    }
    const batch = baseline ? records[0]! : result
    const single = records.at(-1)!
    const a = batch.rows.find(r => r.uuid === uuid)
    const b = single.rows.find(r => r.uuid === uuid)
    if (!a || !b || a.independent_inputs !== independent || b.independent_inputs !== independent ||
        (baseline && (!comparable(a, b) || this.pause?.version !== this.current?.id ||
        this.pause?.reason !== 'comparison_pending' || a.sync !== 'async' || b.sync !== 'blocking'))) {
      return this.stop('blocked', 'incomparable_baseline', 'Pin library, inputs, device and seed')
    }
    const pair = opposition(batch, single, uuid)
    if (pair) {
      // A replacement pair may disagree in the opposite direction. Retain the
      // original evidence for audit, but bind the lock only to measured rows.
      const refs = this.refs
      if (baseline) {
        this.pause = undefined
        this.currentCases.set(uuid, pair.failed)
      }
      this.conflict(pair)
      this.refs = refs
      return
    }
    if (baseline) {
      this.currentCases.set(uuid, batch)
      return this.release('incomparable_original_replaced_by_valid_baseline', this.refs)
    }
    this.repair(result, single)
  }
  private restartEvaluation() {
    // Retry the entire pair once per frozen version. Each new invocation goes
    // through normal budget admission and obtains a new suite and evaluation ID.
    this.retriedEvaluation = true
    this.go('full', 'retry_clean_full_pair')
  }
  private async saveTimeout(action: string, error: AttemptTimeout, probe?: Data) {
    const version = this.requireVersion()
    const id = 'timeout-' + randomUUID()
    await this.save(id, { id, action, version_id: version.id, candidate_sha256: version.candidate_sha256,
      reason: error.message, run_id: this.runId, probe })
    return id
  }
  private async full(verify: boolean) {
    const version = this.requireVersion()
    if (this.regressions.size && (!this.fast || !belongsTo(version, this.fast) || !valid(this.fast) || bad(this.fast).length ||
        this.regressions.size !== this.regressionChecks.size ||
        [...this.regressionChecks.values()].some(run => !belongsTo(version, run) || bad(run).length))) {
      return this.stop('blocked', 'regression_unavailable', 'Run the required async checks before full evaluation')
    }
    const action = verify ? 'verify' : 'full'
    const prior = this.primary
    if (verify && !prior) throw new Error('No current full pass to verify')
    let result: Observation
    try {
      result = await this.budget.measure(action, 1, false, this.execution.signal, (timeout, signal, lease) =>
        this.call<Observation>(action, { version, timeout }, signal, lease), { verificationProbes: this.verificationProbes() })
    } catch (error) {
      this.revokePass()
      if (!(error instanceof AttemptTimeout) || this.execution.signal.aborted) throw error
      // The host may expire before the evaluator has written feedback.json.
      const id = await this.saveTimeout(action, error)
      this.refs = prior ? [prior.id, id] : [id]
      // A second full deadline can expire while the task still has enough
      // budget for repair. Neither deadline says which component stalled.
      // Never use a verify timeout, a queue abort, or a partial row as proof.
      if (!verify && this.firstFullTimeout) {
        this.refs = [this.firstFullTimeout, id]
        this.timedOutImplementations.set(version.implementation_sha256, this.refs)
        const left = this.budget.remaining()
        const minimumBuilds = this.regressions.size || this.risk ? 3 : 2
        if (left.builds < minimumBuilds || left.tokens <= 0 ||
            Math.min(left.deviceSeconds, left.wallSeconds) < 2 * this.budget.limits.fullSeconds) {
          return this.stop('failed', 'budget_exhausted', 'Insufficient budget for a new implementation and two full evaluations')
        }
        this.report.full_timeouts = { evidence: this.refs, limit_seconds: this.budget.limits.fullSeconds,
          verdict: null, message: 'Two fresh full attempts timed out. Cause unknown. Review the current implementation for possible stalls. A new attempt requires a substantive change.' }
        return this.go('develop', 'repeated_full_timeout')
      }
      if (this.retriedEvaluation) throw error
      if (!verify) this.firstFullTimeout = id
      return this.restartEvaluation()
    }
    await this.record(result)
    this.updateCases(result)
    const passed = fullPass(version, this.ids, result)
    if (!passed) {
      this.revokePass()
      if (prior) {
        this.refs = [prior.id, result.id]
        this.report.revoked_full_pass = prior.id
      }
    }
    if (result.status === 'blocked' || ['environment', 'reference'].includes(result.attribution ?? '')) {
      return this.stop('blocked', 'evaluation_unavailable', result.summary || result.attribution)
    }
    // A worker can disappear after writing a valid prefix while its launcher
    // still exits zero. Never interpret duplicated or malformed IDs as a prefix.
    const truncated = result.status === 'completed' && result.mode === 'full' &&
      !result.malformed.length && result.rows.length < this.ids.length &&
      result.rows.every((r, i) => r.uuid === this.ids[i] && r.status === 'PASSED')
    if (!this.retriedEvaluation && (truncated || result.status === 'timeout' || result.exit_code !== 0)) {
      return this.restartEvaluation()
    }
    if (result.attribution === 'harness') {
      return this.stop('blocked', 'evaluation_unavailable', result.summary || result.attribution)
    }
    if (!valid(result)) return this.stop('failed', 'invalid_evaluation', 'Repeat a clean full process with every expected UUID exactly once')
    const count = result.rows.filter(r => r.status === 'PASSED').length
    if (!passed && !bad(result).length) return this.stop('failed', 'invalid_evaluation', 'Full verdict or coverage is invalid')
    if (!this.best || count > this.best.passed || passed) {
      this.best = { version, evaluation: result.id, passed: count, total: this.ids.length }
    }
    // Retain valid full observations across retries even when their approval
    // was revoked. The fast set may never have exercised the conflicting UUID.
    this.observe([result])
    if (this.pause) return this.revokePass()
    if (!passed) return this.failure(result)
    if (prior) {
      if (!verify || result.id === prior.id) throw new Error('Expected a distinct clean verification')
      this.verification = result
      this.refs = [prior.id, result.id]
      if (this.risk) return this.go('independent', 'check_independent_inputs')
      return this.go('finish', 'verified_twice')
    }
    this.primary = result
    this.go('verify', 'clean_rebuild_required')
  }
  private async independent() {
    const count = this.verificationProbes()
    const { records } = await this.probes('independent', { with_baseline: count === 2 }, count)
    this.refs = [this.primary!.id, this.verification!.id, ...records.map(r => r.id)]
    const record = records.at(-1)
    if (!record || records.length !== count || records.some(run => {
      const independent = run === record
      return !valid(run) || run.mode !== 'probe' || run.kind !== (independent ? 'independent' : 'input_baseline') ||
        run.rows.length !== this.ids.length || run.rows.some((r, i) => r.uuid !== this.ids[i] ||
          r.independent_inputs !== independent || r.missing.length || r.device !== r.requested.device || r.sync !== 'async')
    })) {
      return this.stop('blocked', 'independent_check_unavailable', 'Provide the independent-input diagnostic runner')
    }
    const baselines = [this.primary!, this.verification!, ...this.regressionChecks.values()]
    if (this.fast && valid(this.fast)) baselines.push(this.fast)
    if (count === 2) {
      this.inputBaseline = records[0]!
      if (bad(this.inputBaseline).length) {
        this.updateCases(this.inputBaseline)
        return this.stop('failed', 'input_baseline_failed', 'Resolve the failing shared-input replay before delivery')
      }
      baselines.push(this.inputBaseline)
    }
    const mismatch = mismatchedInputs(record, baselines, this.card.seed)
    if (mismatch.length) {
      return this.stop('blocked', 'independent_input_mismatch', 'Reproduce the original seed and input fingerprint for ' + mismatch.join(', '))
    }
    if (bad(record).length) {
      this.updateCases(record)
      return this.stop('failed', 'shared_input_false_pass', 'Repair with independent inputs and repeat both full evaluations')
    }
    this.independentCheck = record
    this.go('finish', 'verified_with_independent_inputs')
  }
  private async finish() {
    if (this.outcome) return
    const version = this.requireVersion()
    const { primary, verification } = this
    if (this.pause || !primary || !verification || primary.id === verification.id ||
        !fullPass(version, this.ids, primary) || !fullPass(version, this.ids, verification)) {
      throw new Error('No pair of passing full evaluations for this version')
    }
    if (this.risk && (!this.independentCheck || !belongsTo(version, this.independentCheck))) {
      throw new Error('Missing independent input verification')
    }
    const delivery = await this.call<Data>('publish', { version })
    if (delivery.candidate_sha256 !== version.candidate_sha256 ||
        delivery.published !== join(this.workspace, 'solution.json')) throw new Error('Delivery changed')
    this.published = string(delivery.published)
    this.outcome = 'complete'
  }
  private async step(action: string) {
    if (action === 'review') return this.review()
    if (action !== this.route) throw new Error('Unexpected Controlled route: ' + action)
    switch (this.route) {
      case 'init': return this.init()
      case 'pack': return this.pack()
      case 'compile': return this.compile()
      case 'fast': return this.runFast()
      case 'diagnose': return this.diagnose(false)
      case 'baseline': return this.diagnose(true)
      case 'full': return this.full(false)
      case 'verify': return this.full(true)
      case 'independent': return this.independent()
      case 'finish': return this.finish()
      default: throw new Error('Expected a model phase')
    }
  }
  private output() {
    return { ...this.state(), reason: this.reason, evidence: this.refs,
      decisions: join(this.root, 'decisions.jsonl'), counterexamples: [...this.counterexamples],
      best: this.best, recovery: this.recovery, delivered: this.published,
      operator_passed: !!this.published && this.outcome === 'complete' }
  }
  phaseTimeout = async (execution: Execution, failure: Result): Promise<Result> => {
    // LLM timeouts flow through controlled_review, including an exhausted
    // commission. Builtin failures go straight to a terminal in the worker.
    if (!controlledOperations.has(String(execution.phase.operation))) return failure
    const before = this.state()
    this.stop('failed', 'budget_exhausted',
      'Phase ' + execution.phase.id + ' timed out. Review the frozen snapshot and increase the phase allowance before retrying.')
    await this.log('phase_timeout', before, { phase: execution.phase.id, recovery: this.recovery, error: failure.output.error })
    return { status: 'failure', next: 'failed', output: { ...failure.output, ...this.output() } }
  }
  builtin: Handler = async execution => {
    const operation = String(execution.phase.operation)
    if (!controlledOperations.has(operation)) {
      if (this.route !== 'init' || !['operator_task_validate', 'operator_runtime_detect', 'operator_runtime_configure'].includes(operation)) {
        throw new Error('Unexpected operation in Controlled')
      }
      return this.bridge.builtin({ ...execution, signal: this.budget.signal(execution.signal) })
    }
    const before = this.state()
    const action = operation.slice('controlled_'.length)
    const previousProgress = this.report.progress
    if (action === 'init') await mkdir(join(this.root, 'records'), { recursive: true, mode: 0o700 })
    try {
      this.execution = { ...execution, signal: this.budget.signal(execution.signal) }
      await this.step(action)
    } catch (error) {
      execution.signal.throwIfAborted()
      if (error instanceof Exhausted || this.execution?.signal.aborted) this.stop('failed', 'budget_exhausted', String(error))
      else this.stop('blocked', 'host_operation_failed', String(error))
    }
    const response = action === 'review' ? execution.scope.state.response as Data | undefined : undefined
    const resume = response?.action === 'resume' ? {
      candidate_sha256: response.candidate_sha256, evidence_id: response.evidence_id, fix_direction: response.fix_direction,
      repair: response.repair, regression: response.regression, authorized: this.reason === 'controlled_contrast_authorized',
    } : undefined
    await this.log(action, before, { recovery: this.recovery, resume,
      progress: previousProgress === this.report.progress ? undefined : this.report.progress })
    const result: Result = { status: 'success', output: this.output() }
    if (action === 'finish') {
      result.next = this.outcome
      if (this.outcome !== 'complete') result.status = 'failure'
    }
    return result
  }
}
