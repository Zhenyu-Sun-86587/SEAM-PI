import { once } from 'node:events'
import { runInNewContext } from 'node:vm'
import { parentPort, workerData } from 'node:worker_threads'
import type { WorkflowCommand } from './workflow-transport.js'

const port = parentPort!
const { script, args } = workerData
async function rpc(command: WorkflowCommand) {
  port.postMessage({ type: 'operation', command })
  const [reply] = await once(port, 'message')
  if ('error' in reply) throw new Error(reply.error)
  return reply.value
}

// Only trusted compiled packages are supported. Keep Node globals out of workflow.js.
const value = await runInNewContext(`(async () => {\n${script}\n})()`, { args, rpc }, {
  filename: 'workflow.js', lineOffset: -1, contextCodeGeneration: { strings: false, wasm: false },
})
port.postMessage({ type: 'result', value })
