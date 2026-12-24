import type { AgentTool } from '@earendil-works/pi-agent-core'
import { Type } from 'typebox'
import type { SeamController } from './controller.js'

export { SeamController, type ControllerConfig } from './controller.js'
export { PiRuntime } from './pi-runtime.js'
export { environmentModel, type PiModel } from './pi-agent.js'
export { roleTools as controlledRoleTools } from './controlled/tools.js'
export type { Limits as ControlledLimits } from './controlled/budget.js'

const parameters = Type.Object({
  action: Type.Union(['run', 'status', 'wait', 'cancel', 'restore_chat', 'close_chat'].map(name => Type.Literal(name))),
  runId: Type.String({ pattern: '^[a-zA-Z0-9_-]{1,100}$' }),
  workflow: Type.Optional(Type.String()), workspace: Type.Optional(Type.String()),
  context: Type.Optional(Type.Record(Type.String(), Type.Unknown())),
  timeoutSeconds: Type.Optional(Type.Number({ minimum: 1, maximum: 86400 })),
})

/** Only the caller gets this tool. Workflow roles cannot start nested runs. */
export function createWorkflowTool(controller: SeamController): AgentTool<typeof parameters> {
  return {
    name: 'seam_workflow', label: 'SEAM workflow', parameters,
    description: 'Start a configured workflow once with a new runId, workflow, workspace and context. Use wait or status with that runId to inspect it. restore_chat reopens role conversations without restarting the workflow.',
    async execute(_id, args) {
      const { runId, workflow, workspace, context } = args
      let result
      switch (args.action) {
        case 'run':
          if (!workflow || !workspace || !context) throw new Error('run requires workflow, workspace and context')
          result = await controller.run({ runId, workflow, workspace, context })
          break
        case 'status': result = await controller.status(runId); break
        case 'wait': result = await controller.wait(runId, (args.timeoutSeconds ?? 43200) * 1000); break
        case 'cancel': result = await controller.cancel(runId); break
        case 'restore_chat': result = { sessions: await controller.restoreChat(runId) }; break
        case 'close_chat': await controller.closeChat(runId); result = { status: 'closed' }; break
        default: throw new Error('Unknown SEAM control action')
      }
      return { content: [{ type: 'text', text: JSON.stringify(result) }], details: result }
    },
  }
}
