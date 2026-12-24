import { mkdir, readFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { SessionManager } from '@earendil-works/pi-coding-agent'
import { createPiAgent, environmentModel, lookupTools, operatorTools, promptAgent } from '../shared/pi-agent.js'

async function main() {
  const [mode, file] = process.argv.slice(2)
  if (!file || !mode || !['operator', 'diagnose', 'triage'].includes(mode)) throw new Error('Usage: agent.js operator|diagnose|triage PROMPT_FILE')
  const workspace = process.cwd()
  const prompt = await readFile(file, 'utf8')
  const model = environmentModel()
  const timeoutMs = Number(process.env.SEAM_BASH_TIMEOUT_MS ?? 120000)
  const maxTimeoutMs = Number(process.env.SEAM_BASH_MAX_TIMEOUT_MS ?? 86400000)
  let session: SessionManager | undefined
  if (mode === 'operator') {
    if (![timeoutMs, maxTimeoutMs].every(n => Number.isSafeInteger(n) && n > 0 && n <= 2147483647) || timeoutMs > maxTimeoutMs) throw new Error('Invalid bash timeout limits')
    const directory = join(dirname(file), 'sessions')
    await mkdir(directory, { recursive: true, mode: 0o700 })
    session = SessionManager.create(workspace, directory)
  }
  const agent = session
    ? createPiAgent(model, workspace, operatorTools, { mode: 'host', timeoutMs, maxTimeoutMs }, session)
    : createPiAgent(model, workspace, lookupTools)
  const abort = new AbortController()
  const cancel = () => abort.abort()
  process.once('SIGINT', cancel)
  process.once('SIGTERM', cancel)
  console.log(await promptAgent(agent, prompt, abort.signal))
}

main().catch(error => { console.error(error.message); process.exitCode = 1 })
