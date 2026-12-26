import { mkdir, realpath } from 'node:fs/promises'
import type { Agent, AgentEvent } from '@earendil-works/pi-agent-core'
import { contentText, isContextOverflow } from '@earendil-works/pi-ai'
import { AgentSession, SessionManager } from '@earendil-works/pi-coding-agent'
import type { ContainerExecutionBackend } from './execution-backend.js'
import type { ControlledTask } from './controlled/task.js'
import { createControlledSession, createPiAgent, promptAgent, type PiModel } from './pi-agent.js'
import type { Data, Execution, Result, Runtime } from './types.js'

interface RuntimeOptions {
  workspace: string
  sessionDir: string
  roleTools: Record<string, readonly string[]>
  roleModels: Record<string, PiModel>
  lifecycle?: Record<string, string>
  resumeSessions?: Record<string, string>
  containerBackend?: ContainerExecutionBackend
  controlled?: ControlledTask
  render(execution: Execution): Promise<string>
  onSessions?(): Promise<void>
  onEvents?(phase: string, events: readonly AgentEvent[]): Promise<string>
}

export class PiRuntime implements Runtime {
  private readonly agents = new Map<string, Agent | AgentSession>()
  private readonly identities = new Map<string, string>()
  private readonly sessionKeys = new Map<string, string>()
  private readonly busy = new Set<string>()
  constructor(private readonly options: RuntimeOptions) {}
  sessions(): Record<string, string> {
    return Object.fromEntries(this.identities)
  }
  async restore(signal: AbortSignal): Promise<Record<string, string>> {
    try {
      for (const role of Object.keys(this.options.resumeSessions ?? {})) await this.handle(role, signal)
      return this.sessions()
    } catch (error) { await this.dispose(); throw error }
  }
  private async close(role: string) {
    const agent = this.agents.get(role)
    if (!agent) return
    this.agents.delete(role)
    await agent.abort()
    if (agent instanceof AgentSession) {
      agent.dispose()
      await agent.modelRuntime.dispose()
    } else await agent.waitForIdle()
  }
  private async handle(role: string, signal: AbortSignal, rebuild = false) {
    const cached = this.agents.get(role)
    const control = this.options.controlled
    const key = control?.sessionKey(role) ?? role
    if (cached && !rebuild && this.sessionKeys.get(role) === key) return cached
    if (cached) {
      await this.close(role)
      this.identities.delete(role)
    }
    const { roleTools, roleModels, containerBackend, sessionDir } = this.options
    if (!Object.hasOwn(roleTools, role) || !Object.hasOwn(roleModels, role)) throw new Error(`Missing tool policy or Pi model for ${role}`)
    const workspace = await realpath(this.options.workspace)
    const prior = this.options.resumeSessions?.[role]
    let session: SessionManager
    if (prior) {
      const file = SessionManager.findById(workspace, prior, sessionDir)
      if (!file) throw new Error(`Pi session missing or workspace does not match: ${role}`)
      session = SessionManager.open(file, sessionDir)
      if (session.getSessionId() !== prior || await realpath(session.getCwd()) !== workspace) throw new Error('Restored Pi session does not match the task')
    } else {
      await mkdir(sessionDir, { recursive: true, mode: 0o700 })
      session = SessionManager.create(workspace, sessionDir)
    }
    signal.throwIfAborted()
    const model = roleModels[role]!
    const agent = control
      ? await createControlledSession(model, session, roleTools[role]!, control.agent(role, model))
      : createPiAgent(model, workspace, roleTools[role]!,
        containerBackend ? { mode: 'container', backend: containerBackend } : { mode: 'local' }, session)
    this.agents.set(role, agent)
    this.sessionKeys.set(role, key)
    this.identities.set(role, session.getSessionId())
    try {
      await control?.sessionChanged(role, session.getSessionId(), rebuild ? 'window' : key)
      await this.options.onSessions?.()
    }
    catch (error) {
      await this.close(role)
      this.identities.delete(role)
      throw error
    }
    return agent
  }
  async execute(execution: Execution): Promise<Result> {
    const { phase } = execution
    const role = phase.agent
    if (!role) throw new Error('An LLM phase needs a role')
    if (this.busy.has(role)) throw new Error(`Concurrent request for role ${role}`)
    this.busy.add(role)
    try {
      const control = this.options.controlled
      // An evidence correction has one answer in the original commission, including parse errors.
      if (control?.correcting && execution.correction) return { status: 'failure', output: { failure_kind: 'invalid_evidence_correction' } }
      const request = control?.begin(execution) ?? execution
      let rebuild = false
      for (;;) {
        let result: Result
        try {
          result = await this.turn(request, role, rebuild)
        } catch (error) {
          // The Controlled wall timer can fire before the outer phase timer.
          // Preserve its identity before executePhase reduces errors to text.
          if (control && !execution.signal.aborted && request.signal.aborted &&
              error === request.signal.reason && request.signal.reason?.name === 'TimeoutError') {
            return { status: 'failure', output: { failure_kind: 'phase_timeout', error: 'Controlled model wall time exhausted' } }
          }
          throw error
        }
        if (!control || control.correcting || result.status !== 'failure' || result.output.failure_kind !== 'context_window_exceeded') return result
        // Rebuild again after another tool filled the new session. If the
        // compact handoff itself does not fit, retrying it cannot help.
        if (rebuild && !result.output.tool_activity) return result
        rebuild = true
      }
    } finally {
      if (this.options.lifecycle?.[role] === 'ephemeral') {
        await this.close(role)
        this.identities.delete(role)
      }
      this.busy.delete(role)
    }
  }
  private async turn(execution: Execution, role: string, rebuild: boolean): Promise<Result> {
    const { signal, phase } = execution
    signal.throwIfAborted()
    const agent = await this.handle(role, signal, rebuild)
    if (agent instanceof AgentSession) {
      const control = this.options.controlled!
      agent.setActiveToolsByName(control.activeTools(role))
      if (control.correcting) agent.settingsManager.setCompactionEnabled(false)
    }
    const prompt = !rebuild && execution.correction ? execution.correction : await this.options.render(execution)
    const events: AgentEvent[] = []
    let raw: string | undefined
    let reason: string | undefined
    let failureKind = 'runtime_turn_failed'
    try {
      const last = await promptAgent(agent, prompt, signal, events)
      if (this.options.controlled?.toolStop) failureKind = this.options.controlled.toolStop
      else if (last.stopReason === 'stop') raw = contentText(last.content, '')
      else {
        reason = last.errorMessage || `Pi turn ended: ${last.stopReason}`
        if (agent instanceof AgentSession) {
          if (isContextOverflow(last, agent.model?.contextWindow)) failureKind = 'context_window_exceeded'
          else if (last.stopReason === 'length') failureKind = 'generation_truncated'
        }
      }
    }
    catch (error) { reason = String(error) }
    const evidence = { session_id: agent.sessionId, events_path: await this.options.onEvents?.(phase.id, events) }
    signal.throwIfAborted()
    if (raw === undefined) return { status: 'failure', output: { ...evidence, failure_kind: failureKind, reason,
      ...(this.options.controlled ? { tool_activity: events.some(e => e.type === 'tool_execution_end') } : {}) } }
    const fenced = /^```(?:json)?\s*\n([\s\S]*?)\n```\s*$/.exec(raw.trim())
    let output: unknown
    try { output = JSON.parse(fenced?.[1] ?? raw) }
    catch { return { status: 'failure', output: { ...evidence, failure_kind: 'invalid_json_output', raw_response: raw.slice(0, 8000) } } }
    if (!output || typeof output !== 'object' || Array.isArray(output)) return { status: 'failure', output: { ...evidence, failure_kind: 'invalid_output_shape', raw_response: raw.slice(0, 8000) } }
    return { status: 'success', output: output as Data }
  }
  async dispose(): Promise<void> {
    await Promise.all([...this.agents.keys()].map(role => this.close(role)))
  }
}
