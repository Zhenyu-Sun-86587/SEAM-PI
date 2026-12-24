import assert from 'node:assert/strict'
import { mkdtemp, mkdir, readFile, readdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import test from 'node:test'
import { parse } from 'yaml'
import { DomainBridge, supportedValidators } from '../src/workflow/bridge.js'
import { failureEvidence } from '../src/workflow/evidence.js'
import { resolve } from '../src/workflow/expressions.js'
import { compactHistoryEntry } from '../src/workflow/history-compactor.js'
import type { Data, Execution, Workflow } from '../src/workflow/types.js'

const repository = fileURLToPath(new URL('../../../', import.meta.url))
const python = process.env.SEAM_TEST_PYTHON ?? 'python3'

async function fixture(context: { after: (callback: () => Promise<void>) => void }) {
  const root = await mkdtemp(join(tmpdir(), 'seam-bridge-'))
  context.after(() => rm(root, { recursive: true, force: true }))
  await mkdir(join(root, 'sources'))
  await writeFile(join(root, 'sources/adapter.py'), 'def run(value):\n    return value\n')
  await writeFile(join(root, 'solution_spec.json'), JSON.stringify({ name: 'candidate', entry_point: 'sources/adapter.py::run', sources: [{ path: 'sources/adapter.py', language: 'python' }] }))
  await writeFile(join(root, 'definition.json'), JSON.stringify({ name: 'candidate', reference: 'def run(value):\n    return value\n' }))
  await writeFile(join(root, 'workload.jsonl'), '{"shape":[16]}\n')
  const bridge = new DomainBridge({ repository, python, outputDir: root, maxPromptBytes: 200_000 })
  const execution: Execution = {
    runId: 'fixture', workspace: root, phase: { id: 'fixture', type: 'builtin' }, input: {}, signal: new AbortController().signal,
    scope: { state: {}, context: { OPERATOR_TASK_DIR: root, OPERATOR_SOLUTION_PATH: join(root, 'solution.json') }, globals: {}, loop_vars: {}, loop_state: {}, loop_history: [], step_outputs: {} },
  }
  const call = (operation: string, params: Data = {}) => bridge.builtin({ ...execution, phase: { id: 'fixture', type: 'builtin', operation, params } })
  return { root, bridge, execution, call }
}

test('domain bridge packages repaired sources; failed producers cannot publish', async context => {
  const { root, execution, call } = await fixture(context)
  assert.equal((await call('operator_task_validate')).status, 'success')
  const first = await call('operator_artifact_pack')
  assert.equal(first.status, 'success')
  const before = await readFile(join(root, 'solution.json'), 'utf8')
  const repaired = 'def run(value):\n    return value + 1\n'
  await writeFile(join(root, 'sources/adapter.py'), repaired)
  execution.scope.loop_state.repair = { framework_execution_status: 'failure' }
  assert.equal((await call('operator_artifact_pack', { producer: 'repair' })).status, 'failure')
  assert.equal(await readFile(join(root, 'solution.json'), 'utf8'), before)
  execution.scope.loop_state.repair = { framework_execution_status: 'success' }
  const second = await call('operator_artifact_pack', { producer: 'repair' })
  assert.equal(second.status, 'success')
  assert.notEqual(second.output.solution_sha256, first.output.solution_sha256)
  assert.equal(JSON.parse(await readFile(join(root, 'solution.json'), 'utf8')).sources[0].content, repaired)
  assert.equal((await call('operator_artifact_validate')).output.solution_ready, true)
})

test('invalid publication preserves candidate and blocks initialize/evaluation', async context => {
  const { root, execution, call } = await fixture(context)
  assert.equal((await call('operator_artifact_pack')).status, 'success')
  const before = await readFile(join(root, 'solution.json'), 'utf8')
  await writeFile(join(root, 'solution_spec.json'), JSON.stringify({ sources: [{ path: '../outside.cpp' }] }))
  const failure = await call('operator_artifact_pack')
  assert.equal(failure.status, 'failure')
  assert.equal(await readFile(join(root, 'solution.json'), 'utf8'), before)
  execution.scope.loop_state.operator_artifact_pack = failure.output
  assert.equal((await call('operator_artifact_initialize')).status, 'failure')
  const blocked = await call('operator_kernelbench_eval')
  assert.equal(blocked.status, 'failure')
  assert.equal(blocked.output.failure_category, 'artifact_writeback_failed')
  assert.equal(blocked.output.evaluation_valid, false)
})

test('bridge rejects missing prerequisites before hardware evaluation', async context => {
  const { execution, call } = await fixture(context)
  assert.equal((await call('operator_runtime_detect')).status, 'failure')
  assert.equal((await call('operator_trace_summary')).status, 'failure')
  execution.scope.context.OPERATOR_SOLUTION_PATH = ''
  assert.equal((await call('operator_artifact_validate')).status, 'failure')
  assert.equal((await call('operator_artifact_pack')).status, 'failure')
  execution.scope.context.OPERATOR_TASK_DIR = ''
  await assert.rejects(call('operator_task_validate'), /OPERATOR_TASK_DIR is required/)
})

test('evaluation cannot consume missing or stale candidates', async context => {
  const { execution, call } = await fixture(context)
  const blocked = await call('operator_kernelbench_eval')
  assert.equal(blocked.output.failure_category, 'candidate_missing')
  assert.equal(blocked.output.evaluation_valid, false)
  execution.scope.loop_state.operator_artifact_state = { stale_candidate: true, candidate_evaluable: false }
  assert.equal((await call('operator_kernelbench_eval')).output.failure_category, 'stale_candidate')
})

test('over-budget prompts retain artifacts and suggestions from the last two rounds', async context => {
  const { root, bridge, execution } = await fixture(context)
  execution.phase = { id: 'repair', agent: 'fixer', prompt_template: 'repair_operator_fixer_kernelbench_ascendc' }
  const partial = compactHistoryEntry(2, 'failure', {
    evaluation_status: 'timeout', operator_passed: false, failure_category: 'candidate',
    evaluation_scope: 'candidate', evaluation_completeness: 'partial', first_failure_workload: '',
    exit_code: 124, timeout_classification: 'partial_trace_timeout', total_workloads: 4,
    passed_workloads: 4, expected_workloads: 10, workload_pass_rate: 1, not_run_count: 6,
    feedback_path: '/partial/feedback.json', trace_complete: false,
  }, root)
  execution.scope.loop_history = [
    { iteration: 1, status: 'old-round' },
    { ...partial, outputs: { artifact: { sha256: 'fixture-sha' } } },
    { iteration: 3, outputs: { error_analysis: { recommendation: 'inspect the actual source types' } } },
  ]
  const prompt = await bridge.render(execution)
  assert.match(prompt, /old-round/)
  const limited = new DomainBridge({ repository, python, outputDir: root, maxPromptBytes: 10 })
  const oversized = await limited.render(execution)
  assert.doesNotMatch(oversized, /old-round/)
  assert.match(oversized, /fixture-sha/)
  assert.ok(oversized.includes('/partial/feedback.json'))
  assert.match(oversized, /"trace_complete": false/)
  assert.match(oversized, /"not_run_count": 6/)
  assert.match(oversized, /inspect the actual source types/)
})

test('timeout analysis prompt exposes process metadata and workload-matched profiles', async context => {
  const { root, bridge, execution } = await fixture(context)
  const evaluationDir = join(root, 'evaluation')
  const profileRoot = join(evaluationDir, 'profile')
  await mkdir(join(profileRoot, 'case-002_ref'), { recursive: true })
  await mkdir(join(profileRoot, 'case-002_sol'), { recursive: true })
  await writeFile(join(evaluationDir, 'process.json'), '{"pid":42,"timeout_seconds":30}\n')
  await writeFile(join(profileRoot, 'case-002_ref', 'profile.json'), '{}')
  await writeFile(join(profileRoot, 'case-002_sol', 'profile.json'), '{}')
  const indexPath = join(evaluationDir, 'diagnostic_artifacts.json')
  await writeFile(indexPath, JSON.stringify({
    schema_version: 1,
    evaluation_dir: evaluationDir,
    directories: {
      profile: { path: profileRoot, status: 'populated', file_count: 2, total_size_bytes: 4 },
      work: { path: join(evaluationDir, 'work'), status: 'missing', file_count: 0, total_size_bytes: 0 },
    },
    files: [
      { kind: 'evaluator_artifact', relative_path: 'process.json', path: join(evaluationDir, 'process.json'), size_bytes: 30 },
      { kind: 'profile_artifact', relative_path: 'profile/case-002_ref/profile.json', path: join(profileRoot, 'case-002_ref', 'profile.json'), size_bytes: 2, workload_uuid: 'case-002', profile_role: 'reference' },
      { kind: 'profile_artifact', relative_path: 'profile/case-002_sol/profile.json', path: join(profileRoot, 'case-002_sol', 'profile.json'), size_bytes: 2, workload_uuid: 'case-002', profile_role: 'candidate' },
    ],
  }))
  execution.phase = { id: 'analyze_operator_failure', agent: 'error_analyzer', prompt_template: 'phase_operator_error_analysis' }
  execution.scope.loop_state.evaluate_operator = {
    evaluation_status: 'timeout',
    process_metadata_path: join(evaluationDir, 'process.json'),
    diagnostic_artifacts_path: indexPath,
    timeout_workload: { index: 1, uuid: 'case-002', is_inferred: true },
  }
  execution.input = {
    runtime_report: '{}',
    runtime_configuration: '{}',
    evaluation_result: JSON.stringify(execution.scope.loop_state.evaluate_operator),
    evaluation_classification: JSON.stringify({ repair_role: 'timeout_analyzer', timeout_kind: 'partial_trace' }),
  }

  const prompt = await bridge.render(execution)

  assert.ok(prompt.includes('"pid":42'))
  assert.ok(prompt.includes(indexPath))
  assert.ok(prompt.includes(join(profileRoot, 'case-002_ref', 'profile.json')))
  assert.ok(prompt.includes(join(profileRoot, 'case-002_sol', 'profile.json')))
  assert.ok(prompt.includes('partial_trace'))
})

test('all KernelBench templates render with workflow mappings and prior phase evidence', async context => {
  const { bridge, execution } = await fixture(context)
  const workflow = parse(await readFile(join(repository, 'src/workflow/npu_kernelbench_custom_op.yaml'), 'utf8')) as Workflow
  const phases = [...workflow.phases, ...Object.values(workflow.sub_workflows ?? {}).flatMap(loop => loop.phases)]
  const prompts = phases.filter(phase => phase.prompt_template)
  assert.equal(new Set(prompts.map(phase => phase.prompt_template)).size, 6)
  execution.scope.state.phase_0_operator_env_detect = { operator_name: 'mapped-operator', workload_summary: { dtype: 'fixture-dtype' } }
  for (const phase of prompts) {
    const input = resolve(phase.input_mapping, execution.scope) as Data
    const prompt = await bridge.render({ ...execution, phase, input })
    assert.match(prompt, /fixture-dtype/, phase.id)
    if (phase.id === 'phase_2_operator_analysis') assert.match(prompt, /Operator name: `mapped-operator`/)
  }
})

test('the bridge supports exactly the installed operator validators', async context => {
  const { bridge, execution } = await fixture(context)
  const files = await readdir(join(repository, 'src/workflow/validators'))
  const installed = files.filter(file => /^validate_operator_\w+\.py$/.test(file)).map(file => file.slice('validate_'.length, -3))
  assert.deepEqual(supportedValidators, new Set(installed))
  for (const validator of installed) {
    execution.phase.validator = validator
    const invalid = await bridge.validate(execution, { status: 'success', output: {} })
    assert.equal(invalid.status, 'failure', validator)
  }
  execution.phase.validator = 'unknown'
  await assert.rejects(bridge.validate(execution, { status: 'success', output: {} }), /Validator not migrated/)
})

test('operator error analysis validator is available through the bridge without requiring a probe', async context => {
  const { bridge, execution } = await fixture(context)
  execution.phase.validator = 'operator_error_analysis'
  const output = {
    category: 'unknown', root_cause: '', repair_role: 'none',
    evaluation_valid: false, requires_clean_rerun: true, operator_code_evidence: false,
    suggested_fix: '', failed_workloads: [], evidence: [], missing_evidence: [],
    hypotheses: [], next_verification: [], handoff: 'Collect one focused profile.',
  }
  const valid = await bridge.validate(execution, { status: 'success', output })
  assert.equal(valid.status, 'success')
  const invalid = await bridge.validate(execution, { status: 'success', output: { ...output, repair_role: 'timeout_analyzer' } })
  assert.equal(invalid.status, 'failure')
  assert.ok((invalid.output.validation_errors as string[]).some(error => error.includes('repair_role')))
})

test('operator failure evidence prioritizes stderr, bounds output and excludes raw responses', () => {
  assert.match(failureEvidence({}), /no captured output/)
  const error = failureEvidence({ last_error: 'compile failed', evaluate_operator: { status: 'failed', errors: ['bad type'], summary: { passed: false } } })
  assert.match(error, /compile failed/)
  assert.match(error, /bad type/)
  assert.match(error, /"passed": false/)
  assert.match(failureEvidence({ script_stdout: 'unclassified raw evidence', last_error: 'earlier' }), /unclassified raw evidence/)
  const evidence = failureEvidence({
    script_command: 'build', script_exit_code: 1, script_duration: 0.5,
    script_stderr: 'discarded' + 'x'.repeat(4497) + 'end', script_stdout: 'ignored',
    candidate: { path: 'solution.json', raw_response: 'excluded', sources: [{ value: 'source code' }] },
  })
  assert.match(evidence, /Command: build\n- Exit Code: 1\n- Duration Seconds: 0\.5/)
  assert.ok(evidence.includes('x'.repeat(4497) + 'end'))
  assert.match(evidence, /solution\.json/)
  assert.doesNotMatch(evidence, /discarded|ignored|raw_response|excluded|source code/)
})
