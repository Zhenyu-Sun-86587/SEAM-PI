import { resolve } from 'node:path'
import { runProcess } from './process.js'
import type { Data, Execution, Handler, Result } from './types.js'

export const controlledOperations = new Set([
  'controlled_init', 'controlled_review', 'controlled_pack', 'controlled_compile',
  'controlled_fast', 'controlled_diagnose', 'controlled_baseline', 'controlled_full',
  'controlled_verify', 'controlled_independent', 'controlled_finish',
])

export const operatorOperations = new Set([
  ...controlledOperations,
  'operator_task_validate', 'operator_runtime_detect', 'operator_runtime_configure',
  'operator_artifact_initialize', 'operator_artifact_pack', 'operator_artifact_validate',
  'operator_kernelbench_eval', 'operator_evaluation_classify', 'operator_trace_summary',
])

export const supportedValidators = new Set([
  'operator_analysis', 'operator_env_detect', 'operator_error_analysis',
  'operator_evaluation', 'operator_report', 'operator_runtime_configure', 'operator_runtime_detect',
])

export class DomainBridge {
  constructor(private readonly options: { repository: string; python: string; outputDir: string; maxPromptBytes: number; agentSkills?: Record<string, Data> }) {}
  private async call(action: string, execution: Execution, extra: Data = {}, onLease?: (waiting: boolean) => void): Promise<Data> {
    const output = await runProcess(this.options.python, [resolve(this.options.repository, 'src/workflow/bridge.py')], {
      cwd: execution.workspace, signal: execution.signal, onLease,
      maxBytes: 128 * 1024 * 1024,
      input: { action, execution: { ...execution, signal: undefined }, output_dir: this.options.outputDir, max_prompt_bytes: this.options.maxPromptBytes, ...extra },
    })
    return JSON.parse(output) as Data
  }
  builtin: Handler = async execution => {
    const operation = execution.phase.operation ?? execution.phase.params?.operation
    if (!operatorOperations.has(String(operation))) throw new Error(`Builtin not migrated: ${String(operation)}`)
    if (controlledOperations.has(String(operation))) throw new Error('Controlled operations require a task controller')
    return await this.call('builtin', execution) as unknown as Result
  }
  controlled(execution: Execution, operation: string, input: Data, onLease?: (waiting: boolean) => void): Promise<Data> {
    const params = onLease ? { ...input, lease_events: true } : input
    return this.call('controlled', { ...execution, input: params }, { operation }, onLease)
  }
  async render(execution: Execution): Promise<string> {
    const response = await this.call('render', execution, { agent_skills: this.options.agentSkills?.[execution.phase.agent ?? ''] ?? {} })
    if (typeof response.prompt !== 'string') throw new Error('Prompt bridge returned no prompt')
    return response.prompt
  }
  async validate(execution: Execution, result: Result): Promise<Result> {
    if (result.status !== 'success') return result
    return await this.call('validate', execution, { result }) as unknown as Result
  }
}
