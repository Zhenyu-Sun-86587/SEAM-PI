import type { AgentTool } from '@earendil-works/pi-agent-core'
import { mkdir, readdir, readFile, realpath, writeFile } from 'node:fs/promises'
import { dirname, join, relative, resolve, sep } from 'node:path'
import { Type } from 'typebox'
import type { Data } from '../types.js'

export const roleTools: Record<string, string[]> = {
  developer: ['read', 'write', 'edit', 'lookup', 'evidence', 'replay', 'compare_runs'],
  oracle: ['evidence', 'compare_runs'],
}
const string = Type.String({ minLength: 1 })
const page = { offset: Type.Optional(Type.Integer({ minimum: 0 })), limit: Type.Optional(Type.Integer({ minimum: 1, maximum: 65536 })) }
const tools = {
  read: ['Read a public task file, solution_spec.json or current sources/... (character offset).', { path: string, ...page }],
  write: ['Create or replace solution_spec.json or sources/... during authorized development.', { path: string, content: Type.String() }],
  edit: ['Replace exactly one occurrence in a current source file.', { path: string, oldText: string, newText: Type.String() }],
  lookup: ['Query the pinned CANN index and fallback cards.', { mode: Type.Union(['example', 'symbol', 'search', 'error'].map(s => Type.Literal(s))), query: string }],
  evidence: ['Read a supplied evidence ID. Optional file selects a named artifact or sources/... within a snapshot.', { id: string, file: Type.Optional(string), ...page }],
  replay: ['Replay a single current counterexample in a fresh process. This alone cannot lift a pause.', { uuid: string, sync: Type.Union([Type.Literal('async'), Type.Literal('blocking')]) }],
  compare_runs: ['Compare isolated copies. blocking toggles sync on a singleton. order moves the target to the front of the same batch. inputs gives the reference a separate copy. Two pairs are needed for stable evidence.', {
    uuid: string, factor: Type.Union([Type.Literal('blocking'), Type.Literal('order'), Type.Literal('inputs')]),
    prediction: string, falsifier: string, repeats: Type.Optional(Type.Integer({ minimum: 1, maximum: 100 })),
  }],
} as const

export function restrictedTools(role: string, invoke: (name: string, args: Data, signal: AbortSignal) => Promise<unknown>): AgentTool[] {
  return roleTools[role]!.map(name => {
    const [description, fields] = tools[name as keyof typeof tools]
    return {
      name, label: name, description, parameters: Type.Object(fields, { additionalProperties: false }),
      async execute(_id, args, signal = new AbortController().signal) {
        const value = await invoke(name, args as Data, signal)
        const text = typeof value === 'string' ? value : JSON.stringify(value)
        return { content: [{ type: 'text', text }], details: undefined }
      },
    } as AgentTool
  })
}

const publicFiles = ['definition.json', 'workload.jsonl', 'config.json']
export function sourcePath(path: string) {
  return path === 'solution_spec.json' || (path.startsWith('sources/') && !/[\\\0]/.test(path)
    && path.split('/').every(name => name.length && name !== '.' && name !== '..'))
}
function inside(root: string, target: string) {
  return target === root || target.startsWith(root + sep)
}
async function resolveIn(root: string, name: string, create = false): Promise<string> {
  if (!name || /[\\\0]/.test(name) || name.split('/').some(part => !part || part === '.' || part === '..')) {
    throw new Error('Path outside authorized scope')
  }
  const base = await realpath(root)
  const target = resolve(base, name)
  if (!inside(base, target)) throw new Error('Path outside authorized scope')
  if (!create) {
    const resolved = await realpath(target)
    if (!inside(base, resolved)) throw new Error('Path outside authorized scope')
    return resolved
  }
  let ancestor = dirname(target)
  while (true) {
    try {
      const resolved = await realpath(ancestor)
      if (!inside(base, resolved)) throw new Error('Path outside authorized scope')
      break
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error
      const parent = dirname(ancestor)
      if (parent === ancestor) throw new Error('Path outside authorized scope')
      ancestor = parent
    }
  }
  try {
    const resolved = await realpath(target)
    if (!inside(base, resolved)) throw new Error('Path outside authorized scope')
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error
  }
  return target
}
export async function readFileIn(root: string, name: string): Promise<string> {
  return await readFile(await resolveIn(root, name), 'utf8')
}
export async function sourceInventory(root: string): Promise<string[]> {
  const files: string[] = []
  async function visit(dir: string) {
    for (const entry of await readdir(dir, { withFileTypes: true })) {
      const path = join(dir, entry.name)
      if (dir === root && !['sources', 'solution_spec.json'].includes(entry.name)) continue
      if (entry.isDirectory()) await visit(path)
      else if (entry.isFile()) files.push(relative(root, path))
    }
  }
  await visit(root)
  return files.sort()
}
export function pageText(text: string, args: Data): string {
  const start = Number(args.offset ?? 0)
  const end = start + Number(args.limit ?? 16000)
  return text.slice(start, end) + (text.length > end ? `\n[more available at offset ${end}]` : '')
}
export async function workspaceTool(root: string, name: string, args: Data, authorize: () => void): Promise<string> {
  authorize()
  const path = String(args.path)
  if (!sourcePath(path) && !(name === 'read' && publicFiles.includes(path))) throw new Error('Path outside authorized scope')
  if (name === 'read') return pageText(await readFileIn(root, path), args)
  let text = String(args.content)
  if (name === 'edit') {
    const before = await readFileIn(root, path)
    const target = String(args.oldText)
    if (before.split(target).length !== 2) throw new Error('edit requires exactly one match')
    text = before.replace(target, () => String(args.newText))
  }
  const dest = await resolveIn(root, path, true)
  await mkdir(dirname(dest), { recursive: true })
  await writeFile(dest, text, 'utf8')
  return `Updated ${path}. A new freeze and validation are required.`
}
