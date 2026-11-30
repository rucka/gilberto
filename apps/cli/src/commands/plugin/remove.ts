import { existsSync, readdirSync, readFileSync, rmdirSync, rmSync } from 'node:fs'
import { basename, dirname, join } from 'node:path'
import { planCut, writePrefs } from './preferences.js'
import { readRecord, recordRel, sha256, stashRel, upstreamRel } from './record.js'
import { assertVault, hasPlugin, readRows, removeRow } from './registry.js'

export type RemoveOptions = { purge: boolean; dryRun: boolean }
export type RemoveResult = {
  name: string
  removed: string[]
  kept: string[]
  warnings: string[]
  dryRun: boolean
}

const ROOTS = [join('anatomy', 'playbooks'), join('anatomy', 'templates')]

export function prune(vault: string, rel: string): void {
  for (let d = dirname(rel); !ROOTS.includes(d) && d !== '.' && d !== 'anatomy'; d = dirname(d)) {
    const abs = join(vault, d)
    if (!existsSync(abs) || readdirSync(abs).length) return
    rmdirSync(abs)
  }
}

function classify(vault: string, name: string, purge: boolean) {
  const enabled = readRows(vault).find(r => r.name === name)?.enabled !== false
  const files = Object.entries(readRecord(vault, name)?.files ?? {}).filter(
    ([rel]) => enabled && basename(rel) !== 'core.md' && existsSync(join(vault, rel)),
  )
  const removed: string[] = []
  const kept: string[] = []
  for (const [rel, hash] of files)
    (purge || sha256(readFileSync(join(vault, rel))) === hash ? removed : kept).push(rel)
  return { removed, kept }
}

export function removePlugin(vault: string, name: string, opts: RemoveOptions): RemoveResult {
  assertVault(vault)
  if (!hasPlugin(vault, name)) throw new Error(`plugin "${name}" not installed`)
  const { removed, kept } = classify(vault, name, opts.purge)
  const warnings: string[] = []
  const result: RemoveResult = { name, removed, kept, warnings, dryRun: opts.dryRun }
  if (opts.dryRun) return result
  for (const rel of removed) {
    rmSync(join(vault, rel))
    prune(vault, rel)
  }
  const enabled = readRows(vault).find(r => r.name === name)?.enabled !== false
  const cut = planCut(vault, name, enabled && readRecord(vault, name)?.preferences)
  if (cut && 'warning' in cut) warnings.push(cut.warning)
  else if (cut) writePrefs(vault, cut.next)
  rmSync(join(vault, stashRel(name)), { recursive: true, force: true })
  rmSync(join(vault, upstreamRel(name)), { recursive: true, force: true })
  rmSync(join(vault, recordRel(name)), { force: true })
  removeRow(vault, name)
  return result
}
