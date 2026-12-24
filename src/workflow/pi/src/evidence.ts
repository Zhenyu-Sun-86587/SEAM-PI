import type { Data, Phase, Scope } from './types.js'

const verdictFields = ['operator_passed', 'evaluation_status', 'operator_pass_rate', 'workload_pass_rate']
const evaluationFields = [
  ...verdictFields, 'evaluation_valid', 'trace_complete', 'expected_workloads', 'total_workloads',
  'passed_workloads', 'executed_count', 'not_run_count', 'statuses', 'failure_category', 'failure_origins',
  'evaluation_scope', 'evaluation_completeness', 'first_failure_workload', 'failing_workload_count',
  'failing_workloads', 'reference_invalid', 'cascade_failure_count', 'timeout_classification', 'timeout_workload',
  'exit_code', 'cleanup_status', 'visible_device', 'resource_before', 'resource_after', 'work_dir', 'profile_dir',
  'feedback_path', 'traces_path', 'summary_path', 'stdout_path', 'stderr_path', 'process_metadata_path',
  'diagnostic_artifacts_path', 'failure_manifest_path', 'candidate_manifest_path', 'candidate_manifest',
  'profile_file_count', 'work_file_count',
]

export function promoteLoopOutput(scope: Scope, step: Phase, output: Data): void {
  const alias = step.output_as ?? step.id
  scope.step_outputs[step.id] = output
  scope.step_outputs[alias] = output
  scope.loop_state[step.id] = output
  scope.loop_state[alias] = output
  scope.state[alias] = output

  let fields: string[]
  if (step.id === 'evaluate_operator') fields = evaluationFields
  else if (step.type === 'builtin' && output.operation === 'operator_kernelbench_eval') fields = verdictFields
  else if (step.type === 'builtin' && output.operation === 'operator_evaluation_classify') {
    fields = ['category', 'repair_role', 'timeout_kind', 'requires_instrumented_probe', 'requires_single_workload_debug', 'timeout_workload']
  } else return
  for (const field of fields) {
    if (Object.hasOwn(output, field)) {
      scope.loop_state[field] = output[field]
      scope.step_outputs[field] = output[field]
    } else if (step.id === 'evaluate_operator') {
      // A blocked evaluation must not inherit the previous candidate's score or evidence.
      delete scope.loop_state[field]
    }
  }
}

function mapping(value: unknown): value is Data { return !!value && typeof value === 'object' && !Array.isArray(value) }
function tail(value: string, limit: number): string { return value.length <= limit ? value : `[truncated to last ${limit} chars]\n${value.slice(-limit)}` }
function firstText(...values: unknown[]): string { return values.filter(value => value != null).map(String).find(value => value.trim()) ?? '' }
function sanitize(value: unknown, depth: number): unknown {
  if (depth < 0) return '...'
  if (mapping(value)) return Object.fromEntries(Object.entries(value).filter(([key]) => !['stdout', 'stderr', 'script_stdout', 'script_stderr', 'raw_response'].includes(key)).map(([key, child]) => [key, sanitize(child, depth - 1)]))
  if (Array.isArray(value)) return value.slice(0, 5).map(child => sanitize(child, depth - 1))
  return typeof value === 'string' ? tail(value, 500) : value
}

export function failureEvidence(data: Data): string {
  const command = firstText(data.script_command, data.command)
  const exit = data.script_exit_code ?? data.exit_code
  const duration = data.script_duration ?? data.duration
  const stderr = firstText(data.script_stderr, data.stderr)
  const stdout = firstText(data.script_stdout, data.stdout)
  const error = firstText(data.last_error, data.error)
  const label = stderr ? 'stderr tail' : stdout ? 'stdout tail' : error ? 'last error' : 'no captured output'
  const summary = Object.fromEntries(Object.entries(data).filter(([key, value]) => !['script_stdout', 'script_stderr', 'script_command', 'last_error'].includes(key) && mapping(value) && ['errors', 'summary', 'passed', 'path', 'artifact_path', 'report_path', 'status'].some(field => Object.hasOwn(value, field))).map(([key, value]) => [key, sanitize(value, 2)]))
  const lines = ['## Failure Evidence', '', '### Command Metadata', `- Command: ${command || '(not available)'}`, `- Exit Code: ${exit ?? '(not available)'}`, `- Duration Seconds: ${duration ?? '(not available)'}`, '', `### Output Evidence (${label})`, '```', stderr || stdout || error ? tail(stderr || stdout || error, 4500) : '(No stderr/stdout output captured.)', '```']
  if (Object.keys(summary).length) lines.push('', '### Result Metadata', '```json', tail(JSON.stringify(summary, null, 2), 1500), '```')
  return tail(lines.join('\n').trim(), 8000)
}
