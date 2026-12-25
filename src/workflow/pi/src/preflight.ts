import { controlledOperations, operatorOperations, supportedValidators } from './bridge.js'
import { checkWorkflow } from './engine.js'
import { shellPhase } from './shell.js'
import { compileContract } from './contracts.js'
import type { Workflow } from './types.js'

export function checkOperatorWorkflow(workflow: Workflow, options: { containerBackend?: boolean } = {}): void {
  checkWorkflow(workflow, { builtin: async () => { throw new Error('Preflight cannot execute builtins') }, shell: shellPhase }, options)
  const phases = [...workflow.phases, ...Object.values(workflow.sub_workflows ?? {}).flatMap(loop => [...loop.phases, ...Object.values(loop.blocks ?? {}).flatMap(block => block.phases ?? [])])]
  const controlled = workflow.name === 'npu_kernelbench_controlled'
  if (controlled) {
    const dispatch = workflow.phases.find(phase => phase.id === 'controlled_route')
    if (dispatch?.type !== 'dispatch' || dispatch.route_field !== '${state.controlled.route}') {
      throw new Error('Controlled dispatch must use host decisions')
    }
  }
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
    if (controlled && phase.id === 'controlled_finish' && phase.condition !== undefined) {
      throw new Error('Controlled publication cannot be conditional')
    }
    if (controlled && Object.entries(phase.transitions ?? {}).some(([edge, dest]) => dest === 'complete' &&
        (phase.id !== 'controlled_finish' || edge !== 'on_success'))) {
      throw new Error('Only Controlled publication may complete the task')
    }
    for (const schema of [phase.input_schema, phase.output_schema]) if (schema !== undefined) compileContract(schema)
    if (['loop', 'dispatch'].includes(phase.type ?? '') && (phase.input_schema !== undefined || phase.output_schema !== undefined)) throw new Error(`Contracts on control phases are not supported: ${phase.id}`)
    if (phase.type === 'builtin' && !operatorOperations.has(String(phase.operation ?? phase.params?.operation))) throw new Error(`Builtin not migrated: ${phase.operation ?? phase.params?.operation}`)
    if (phase.validator && !supportedValidators.has(phase.validator)) throw new Error(`Validator not migrated: ${phase.validator}`)
  }
}
