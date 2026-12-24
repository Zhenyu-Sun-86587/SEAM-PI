import { Worker } from 'node:worker_threads'
import type { Data, Scope } from './types.js'

export type WorkflowCommand =
  | { action: 'step'; phaseId: string; input: Data; scope: Scope }
  | { action: 'artifact'; name: string; value: unknown }
  | { action: 'checkpoint'; currentPhase: string; state: Data }
  | { action: 'hooks'; point: 'workflow_start'; state: Data }

type WorkerMessage = { type: 'operation'; command: WorkflowCommand } | { type: 'result'; value: Data }

export async function runWorkflowWorker(
  script: string, args: { context: Data; outputDir: string }, signal: AbortSignal,
  execute: (command: WorkflowCommand, signal: AbortSignal) => Promise<Data>,
) {
  signal.throwIfAborted()
  const entry = new URL(import.meta.url.endsWith('.ts') ? './workflow-worker.ts' : './workflow-worker.js', import.meta.url)
  const worker = new Worker(entry, { workerData: { script, args }, execArgv: [] })
  const threadId = worker.threadId
  const lifetime = new AbortController()
  const operationSignal = AbortSignal.any([signal, lifetime.signal])
  let operations = 0
  let pending: Promise<void> | undefined
  let cancel!: () => void
  try {
    const value = await new Promise<Data>((resolve, reject) => {
      cancel = () => reject(signal.reason)
      signal.addEventListener('abort', cancel, { once: true })
      worker.once('error', reject)
      worker.once('messageerror', reject)
      worker.once('exit', code => reject(new Error(`Workflow worker exited without a result (code ${code})`)))
      worker.on('message', (message: WorkerMessage) => {
        if (operationSignal.aborted) return
        // The generated program awaits every operation on its private worker port.
        if (pending) return reject(new Error('Overlapping workflow operations'))
        if (message.type === 'result') return resolve(message.value)
        operations++
        pending = execute(message.command, operationSignal).then(
          value => { if (!operationSignal.aborted) worker.postMessage({ value }) },
          error => { if (!operationSignal.aborted) worker.postMessage({ error: error instanceof Error ? error.message : String(error) }) },
        ).catch(reject).finally(() => { pending = undefined })
      })
    })
    return { threadId, operations, stopReason: 'completed' as const, value }
  } catch (error) {
    return { threadId, operations, stopReason: signal.aborted ? 'cancelled' as const : 'failed' as const, error: error instanceof Error ? error.message : String(error) }
  } finally {
    signal.removeEventListener('abort', cancel)
    lifetime.abort(new Error('Workflow worker stopped'))
    try { await worker.terminate() }
    finally { await pending }
  }
}
