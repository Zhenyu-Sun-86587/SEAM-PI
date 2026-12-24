import { controlledOperations, operatorOperations, supportedValidators } from './bridge.js'
import { checkWorkflow } from './engine.js'
import { shellPhase } from './shell.js'
import { compileContract } from './contracts.js'
import type { Workflow } from './types.js'

const setup: Record<string, string> = {
  phase_0_operator_env_detect: 'operator_task_validate', phase_1_operator_runtime_detect: 'operator_runtime_detect',
  phase_1_5_operator_runtime_configure: 'operator_runtime_configure',
}
const modelPhases = ['controlled_plan', 'controlled_develop', 'controlled_oracle']

function checkControlledRoutes(workflow: Workflow) {
  const ids = new Set(workflow.phases.map(phase => phase.id))
  const terminals = Array.isArray(workflow.terminals) ? workflow.terminals : Object.keys(workflow.terminals ?? {})
  if ([...terminals].sort().join(',') !== 'blocked,complete,failed') throw new Error('Invalid Controlled terminals')
  if (workflow.phases[0]?.id !== 'phase_0_operator_env_detect') throw new Error('Controlled must start with P0')
  if (Object.keys(workflow.sub_workflows ?? {}).length) throw new Error('Controlled uses top-level dispatch')
  for (const id of [...Object.keys(setup), ...controlledOperations, ...modelPhases, 'controlled_route']) {
    if (!ids.has(id)) throw new Error(`Missing Controlled phase: ${id}`)
  }
  // A dispatch target is emitted directly as result.next by the compiler.
  // Require a host phase for each route, including the final publication gate.
  const dispatch = workflow.phases.find(p => p.id === 'controlled_route')!
  const routes = dispatch.routes as Record<string, string> | undefined
  const targets = [...modelPhases, ...controlledOperations].filter(id => !['controlled_init', 'controlled_review'].includes(id))
  if (dispatch.route_field !== '${state.controlled.route}' || !routes ||
      Object.keys(routes).length !== targets.length || targets.some(id => routes[id.slice('controlled_'.length)] !== id)) {
    throw new Error('Controlled dispatch must use host decisions and matching targets')
  }
  for (const role of ['developer', 'oracle']) {
    if (workflow.agents?.[role]?.lifecycle === 'ephemeral') throw new Error('Controlled host manages role sessions')
  }
}

export function checkOperatorWorkflow(workflow: Workflow, options: { containerBackend?: boolean } = {}): void {
  checkWorkflow(workflow, { builtin: async () => { throw new Error('Preflight cannot execute builtins') }, shell: shellPhase }, options)
  const phases = [...workflow.phases, ...Object.values(workflow.sub_workflows ?? {}).flatMap(loop => [...loop.phases, ...Object.values(loop.blocks ?? {}).flatMap(block => block.phases ?? [])])]
  const controlled = workflow.name === 'npu_kernelbench_controlled'
  if (controlled) checkControlledRoutes(workflow)
  if (new Set(phases.map(phase => phase.id)).size !== phases.length) throw new Error('SEAM workflow requires globally unique phase ids')
  if (options.containerBackend && phases.some(phase => phase.type === 'builtin')) throw new Error('Container workflows with builtin phases remain blocked until builtin operations use the shared execution backend')
  for (const loop of Object.values(workflow.sub_workflows ?? {})) {
    const outputs = new Set<string>()
    for (const phase of loop.phases) {
      const producer = phase.params?.producer
      if ((phase.operation ?? phase.params?.operation) === 'operator_artifact_pack' && producer !== undefined &&
          (typeof producer !== 'string' || !outputs.has(producer))) {
        throw new Error(`${phase.id}: unknown or out-of-order producer ${producer}`)
      }
      outputs.add(phase.id)
      if (phase.output_as) outputs.add(phase.output_as)
    }
  }
  for (const phase of phases) {
    const operation = String(phase.operation ?? phase.params?.operation)
    if (!controlled && (controlledOperations.has(operation) || phase.params?.controlled === true)) throw new Error('Controlled operation outside its host')
    if (controlled) {
      if (phase.condition || (phase.type !== 'dispatch' && !phase.transitions?.on_success)) {
        throw new Error(`Controlled phase cannot skip or fall through: ${phase.id}`)
      }
      if (phase.type === 'builtin') {
        if (operation !== (setup[phase.id] ?? phase.id) || (!setup[phase.id] && !controlledOperations.has(operation))) {
          throw new Error(`Invalid Controlled operation: ${operation}`)
        }
        if (operation === 'operator_runtime_detect' && phase.params?.controlled !== true) throw new Error('Missing Controlled P1 preparation')
        if (controlledOperations.has(operation) && phase.output_as !== 'controlled') throw new Error('Missing Controlled state binding')
      } else if (phase.type === 'llm') {
        if (!modelPhases.includes(phase.id) ||
            phase.prompt_template !== phase.id || phase.output_as !== 'response' ||
            phase.agent !== (phase.id === 'controlled_oracle' ? 'oracle' : 'developer')) {
          throw new Error(`Invalid Controlled role or template: ${phase.id}`)
        }
      } else if (phase.type !== 'dispatch' || phase.id !== 'controlled_route') throw new Error(`Invalid Controlled stage: ${phase.id}`)
      if (Object.entries(phase.transitions ?? {}).some(([edge, dest]) => dest === 'complete' &&
          (phase.id !== 'controlled_finish' || edge !== 'on_success'))) {
        throw new Error('Only Controlled publication may complete the task')
      }
    }
    for (const schema of [phase.input_schema, phase.output_schema]) if (schema !== undefined) compileContract(schema)
    if (['loop', 'dispatch'].includes(phase.type ?? '') && (phase.input_schema !== undefined || phase.output_schema !== undefined)) throw new Error(`Contracts on control phases are not supported: ${phase.id}`)
    if (phase.type === 'builtin' && !operatorOperations.has(String(phase.operation ?? phase.params?.operation))) throw new Error(`Builtin not migrated: ${phase.operation ?? phase.params?.operation}`)
    if (phase.validator && !supportedValidators.has(phase.validator)) throw new Error(`Validator not migrated: ${phase.validator}`)
  }
}
