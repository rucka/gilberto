import { readdirSync, readFileSync } from 'node:fs'
import { join, relative, sep } from 'node:path'

const TEMPLATES = ['anatomy', 'templates']

export function templateTypes(dests: string[]): Set<string> {
  const types = new Set<string>()
  for (const d of dests) {
    const parts = d.split(sep)
    if (TEMPLATES.every((p, i) => parts[i] === p) && parts.length > 4)
      types.add(`${parts[2]}-${parts[3]}`)
  }
  return types
}

const typeOf = (md: string): string | undefined => {
  const fm = /^---\r?\n([\s\S]*?)\r?\n---/.exec(md)?.[1]
  const raw = fm && /^type:\s*(.+?)\s*$/m.exec(fm)?.[1]
  return raw?.replace(/^["']|["']$/g, '')
}

function walk(dir: string, root: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap(e => {
    const p = join(dir, e.name)
    if (e.isDirectory())
      return e.name.startsWith('.') || (dir === root && e.name === 'anatomy') ? [] : walk(p, root)
    return e.isFile() && e.name.endsWith('.md') ? [p] : []
  })
}

export function findReferences(vault: string, types: Set<string>): string[] {
  if (!types.size) return []
  return walk(vault, vault)
    .filter(f => types.has(typeOf(readFileSync(f, 'utf8')) ?? ''))
    .map(f => relative(vault, f))
    .sort()
}
