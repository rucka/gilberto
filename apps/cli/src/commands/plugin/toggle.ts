import {
  existsSync,
  mkdirSync,
  readFileSync,
  readdirSync,
  renameSync,
  rmSync,
  writeFileSync,
} from 'node:fs'
import { basename, dirname, join, relative } from 'node:path'
import {
  insertBlocks,
  planCut,
  PREFS_FILE,
  readPrefs,
  type PrefsCut,
  type Section,
} from './preferences.js'
import { findReferences, templateTypes } from './references.js'
import { readRecord, stashRel } from './record.js'
import { assertVault, readRows, registryPath, setEnabled } from './registry.js'
import { prune } from './remove.js'

export type ToggleOptions = { dryRun: boolean; onMove?: (index: number) => void }
export type ToggleResult = {
  name: string
  changed: boolean
  moves: string[]
  warnings: string[]
  dryRun: boolean
}

const STASH_PREFS = 'preferences.json'
const NEW_PREFS = '# Preferences\n'

type Undo = (() => void)[]

function row(vault: string, name: string) {
  assertVault(vault)
  const r = readRows(vault).find(x => x.name === name)
  if (!r) throw new Error(`plugin "${name}" not installed`)
  return r
}

function topMissing(path: string): string | undefined {
  let top: string | undefined
  for (let p = path; !existsSync(p); p = dirname(p)) top = p
  return top
}

function move(from: string, to: string, undo: Undo): void {
  const created = topMissing(dirname(to))
  mkdirSync(dirname(to), { recursive: true })
  renameSync(from, to)
  undo.push(() => {
    mkdirSync(dirname(from), { recursive: true })
    renameSync(to, from)
    if (created) rmSync(created, { recursive: true, force: true })
  })
}

function rollbackable(vault: string, undo: Undo, fn: () => void): void {
  const registry = readFileSync(registryPath(vault), 'utf8')
  const prefs = readPrefs(vault)
  const file = join(vault, PREFS_FILE)
  undo.push(() => writeFileSync(registryPath(vault), registry))
  undo.push(() =>
    prefs === undefined ? rmSync(file, { force: true }) : writeFileSync(file, prefs),
  )
  try {
    fn()
  } catch (e) {
    for (const u of undo.reverse()) u()
    throw e
  }
}

function stashPrefs(vault: string, stash: string, cut: PrefsCut | undefined): void {
  if (!cut || !('blocks' in cut)) return
  mkdirSync(stash, { recursive: true })
  writeFileSync(join(stash, STASH_PREFS), JSON.stringify(cut.blocks))
  writeFileSync(join(vault, PREFS_FILE), cut.next)
}

function scan(vault: string, name: string, all: string[], result: ToggleResult): void {
  const rels = all.filter(rel => basename(rel) !== 'core.md')
  for (const rel of rels) {
    if (existsSync(join(vault, rel))) result.moves.push(rel)
    else result.warnings.push(`recorded file missing, skipped: ${rel}`)
  }
  for (const note of findReferences(vault, templateTypes(rels)))
    result.warnings.push(`${note} references a template contributed by ${name}`)
}

export function disablePlugin(vault: string, name: string, opts: ToggleOptions): ToggleResult {
  const result: ToggleResult = {
    name,
    changed: false,
    moves: [],
    warnings: [],
    dryRun: opts.dryRun,
  }
  if (!row(vault, name).enabled) return result
  const record = readRecord(vault, name)
  scan(vault, name, Object.keys(record?.files ?? {}), result)
  const cut = planCut(vault, name, record?.preferences)
  if (cut && 'warning' in cut) result.warnings.push(cut.warning)
  result.changed = true
  if (opts.dryRun) return result
  const stash = join(vault, stashRel(name))
  const undo: Undo = []
  const fresh = !existsSync(stash)
  if (fresh) undo.push(() => rmSync(stash, { recursive: true, force: true }))
  rollbackable(vault, undo, () => {
    result.moves.forEach((rel, i) => {
      move(join(vault, rel), join(stash, rel), undo)
      prune(vault, rel)
      opts.onMove?.(i)
    })
    stashPrefs(vault, stash, cut)
    setEnabled(vault, name, false)
  })
  return result
}

function stashed(stash: string): string[] {
  if (!existsSync(stash)) return []
  return (
    readdirSync(stash, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[]
  )
    .filter(e => e.isFile())
    .map(e => relative(stash, join(e.parentPath, e.name)))
    .filter(rel => rel !== STASH_PREFS)
}

export function enablePlugin(vault: string, name: string, opts: ToggleOptions): ToggleResult {
  const result: ToggleResult = {
    name,
    changed: false,
    moves: [],
    warnings: [],
    dryRun: opts.dryRun,
  }
  if (row(vault, name).enabled) return result
  const stash = join(vault, stashRel(name))
  result.moves = stashed(stash)
  const taken = result.moves.filter(rel => existsSync(join(vault, rel)))
  if (taken.length)
    throw new Error(
      taken
        .map(rel => `${name}: restore target exists and is not owned by ${name}: ${rel}`)
        .join('\n'),
    )
  const blocksFile = join(stash, STASH_PREFS)
  const blocks = existsSync(blocksFile)
    ? (JSON.parse(readFileSync(blocksFile, 'utf8')) as Section[])
    : []
  result.changed = true
  if (opts.dryRun) return result
  const undo: Undo = []
  rollbackable(vault, undo, () => {
    result.moves.forEach((rel, i) => {
      move(join(stash, rel), join(vault, rel), undo)
      opts.onMove?.(i)
    })
    if (blocks.length)
      writeFileSync(
        join(vault, PREFS_FILE),
        insertBlocks(readPrefs(vault) ?? NEW_PREFS, name, blocks),
      )
    setEnabled(vault, name, true)
  })
  rmSync(stash, { recursive: true, force: true })
  return result
}
