import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { SeamController } from './controller.js'
import { environmentModel, lookupTools, operatorTools } from '../shared/pi-agent.js'

const [runId, workspace, output, kernelbench, soc, level, policy, python, timeout] = process.argv.slice(2)
if (!runId || !workspace || !output || !kernelbench || !soc || !level || !policy || !python || !timeout) throw new Error('Use src/workflow/run_operator.sh to start a task')
const model = environmentModel()
const roleTools = {
  main_engineer: operatorTools, operator_fixer: operatorTools, operator_environment_fixer: operatorTools,
  error_analyzer: [...lookupTools, 'bash', 'subagent'],
}
const controller = new SeamController({
  repository: fileURLToPath(new URL('../../../../', import.meta.url)), runRoot: join(output, 'run-root'), python,
  workflows: { kernelbench: 'src/workflow/npu_kernelbench_custom_op.yaml' },
  roleTools, roleModels: Object.fromEntries(Object.keys(roleTools).map(role => [role, model])),
  defaultTimeoutSeconds: Number(timeout), maxPromptBytes: 262144,
})
let stopping: Promise<void> | undefined
const stop = () => { stopping ??= controller.dispose() }
process.once('SIGINT', stop)
process.once('SIGTERM', stop)
try {
  await controller.run({ runId, workflow: 'kernelbench', workspace, context: {
    OPERATOR_TASK_DIR: workspace, OPERATOR_SOLUTION_PATH: join(workspace, 'solution.json'), OPERATOR_OUTPUT_DIR: output,
    KERNELBENCH_ROOT: kernelbench, SOLUTION_TYPE: 'ascendc', TARGET_SOC: soc, OPERATOR_LEVEL: level, OPERATOR_CONSTRAINTS: policy,
  } })
  let result
  do { result = await controller.wait(runId, 43200000) } while (result.status === 'starting' || result.status === 'running')
  console.log(JSON.stringify(result))
  if (result.status !== 'complete') process.exitCode = 1
} finally {
  stop()
  await stopping
}
