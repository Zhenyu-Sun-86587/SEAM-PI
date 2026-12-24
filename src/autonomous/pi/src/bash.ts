import { execFile, spawn } from 'node:child_process'
import { promisify } from 'node:util'

export async function runBash(command: string, { cwd, signal, timeoutMs }: {
  cwd: string; signal: AbortSignal; timeoutMs: number
}) {
  signal.throwIfAborted()
  const child = spawn('bash', ['-c', command], { cwd, detached: process.platform !== 'win32', stdio: ['ignore', 'pipe', 'pipe'] })
  const stdout: Buffer[] = []
  const stderr: Buffer[] = []
  let bytes = 0
  let failure: Error | undefined
  let stopping: Promise<void> | undefined
  async function stop(reason: Error) {
    failure = reason
    if (!child.pid) return
    if (process.platform === 'win32') {
      await promisify(execFile)('taskkill', ['/pid', String(child.pid), '/T', '/F']).catch(() => {})
      return
    }
    try { process.kill(-child.pid, 'SIGTERM') } catch {}
    await new Promise(resolve => setTimeout(resolve, 300))
    try { process.kill(-child.pid, 'SIGKILL') } catch {}
  }
  const onAbort = () => { stopping ??= stop(signal.reason instanceof Error ? signal.reason : new Error('Shell phase cancelled')) }
  const timer = setTimeout(() => { stopping ??= stop(new Error('Shell phase timed out')) }, timeoutMs)
  function collect(target: Buffer[], chunk: Buffer) {
    bytes += chunk.length
    if (bytes > 8 * 1024 * 1024) stopping ??= stop(new Error('Shell output exceeds byte limit'))
    else target.push(chunk)
  }
  child.stdout.on('data', chunk => collect(stdout, chunk))
  child.stderr.on('data', chunk => collect(stderr, chunk))
  signal.addEventListener('abort', onAbort, { once: true })
  try {
    const exit_code = await new Promise<number | null>((resolve, reject) => {
      child.once('error', reject)
      child.once('close', (code, killedBy) => failure ? reject(failure) : resolve(code ?? (killedBy ? 128 : null)))
    })
    return { exit_code, stdout: Buffer.concat(stdout).toString(), stderr: Buffer.concat(stderr).toString() }
  } finally {
    clearTimeout(timer)
    signal.removeEventListener('abort', onAbort)
    await stopping
  }
}
