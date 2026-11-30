import { existsSync, readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import {
  applyTx,
  checkedManifest,
  collisions,
  nextPrefs,
  PluginInstallError,
  today,
  versionOf,
  type TxPlan,
} from './install.js'
import { planContributions, type Entry } from './plan.js'
import {
  cutBlocks,
  PREFS_FILE,
  prefsHash,
  prefsKey,
  readPrefs,
  type Section,
} from './preferences.js'
import { readRecord, sha256, upstreamRel, type PluginRecord } from './record.js'
import { assertVault, readRows, type PluginRow } from './registry.js'
import { prune } from './remove.js'
import { resolveSource } from './source.js'

export type ChangeKind = 'updated' | 'added' | 'removed' | 'forked' | 'kept'
export type Change = { kind: ChangeKind; path: string }
export type UpdateOptions = {
  dryRun: boolean
  bundledRoot?: string | undefined
  now?: () => string
  onMove?: (index: number) => void
}
export type UpdateResult = {
  name: string
  version: string
  changes: Change[]
  warnings: string[]
  upToDate: boolean
  dryRun: boolean
}

const hashOf = (vault: string, rel: string): string | undefined =>
  existsSync(join(vault, rel)) ? sha256(readFileSync(join(vault, rel))) : undefined

const sameRoutes = (a: Record<string, string>, b: Record<string, string>): boolean =>
  JSON.stringify(Object.entries(a).sort()) === JSON.stringify(Object.entries(b).sort())

const asText = (sections: Section[]): string =>
  sections.map(s => `## ${s.section}\n\n${s.body.trim()}\n`).join('\n')

const inOrderOf = (up: Section[], blocks: Section[]): Section[] => {
  const at = (s: Section) => blocks.findIndex(b => b.section === s.section)
  return [...up].sort((x, y) => at(x) - at(y))
}

const orders = (xs: Section[]): Section[][] =>
  xs.length < 2
    ? [xs]
    : xs.flatMap((x, i) => orders([...xs.slice(0, i), ...xs.slice(i + 1)]).map(r => [x, ...r]))

const sameSections = (a: Section[], b: Section[]): boolean =>
  a.length === b.length &&
  a.every((s, i) => s.section === b[i]!.section && s.body.trim() === b[i]!.body.trim())

function pickDir(source: { dirs: string[] }, name: string): string {
  const errors: string[] = []
  for (const dir of source.dirs) {
    try {
      if (checkedManifest(dir).name === name) return dir
      errors.push(`${name}: upstream manifest name changed`)
    } catch (e) {
      if (!(e instanceof PluginInstallError)) throw e
      errors.push(...e.errors)
    }
  }
  throw new PluginInstallError(source.dirs.length === 1 ? errors : [`${name}: not found in source`])
}

function openSource(name: string, rec: PluginRecord | undefined, root: string | undefined) {
  try {
    return resolveSource(rec?.source ?? name, root)
  } catch (e) {
    if (rec?.source) throw e
    throw new Error(
      `${name}: no recorded source and not bundled, run: gilberto plugin install <url> --force`,
    )
  }
}

type PrefsFields = {
  preferences?: boolean | undefined
  prefsHash?: string | undefined
  prefsKey?: string | undefined
}
type PrefsPlan = {
  changes: Change[]
  warnings: string[]
  fields: PrefsFields
  next?: string | undefined
  fork?: string | undefined
}

const NO_PREFS: PrefsFields = {
  preferences: undefined,
  prefsHash: undefined,
  prefsKey: undefined,
}

function replacePrefs(vault: string, name: string, up: Section[], base: string): PrefsPlan {
  const next = up.length ? nextPrefs(vault, name, up)! : base
  return {
    changes: [{ kind: up.length ? 'updated' : 'removed', path: PREFS_FILE }],
    warnings: [],
    next,
    fields: up.length
      ? { preferences: true, prefsHash: prefsHash(next, name), prefsKey: prefsKey(up) }
      : NO_PREFS,
  }
}

function addPrefs(vault: string, name: string, up: Section[]): PrefsPlan {
  const next = nextPrefs(vault, name, up)!
  const fields = { preferences: true, prefsHash: prefsHash(next, name), prefsKey: prefsKey(up) }
  return { changes: [{ kind: 'added', path: PREFS_FILE }], warnings: [], next, fields }
}

const markersMissing = (out: PrefsPlan, name: string): PrefsPlan => ({
  ...out,
  warnings: [`${name}: preferences markers missing, preferences not updated`],
})

const upHash = (up: Section[]): string =>
  sha256(JSON.stringify(up.map(b => [b.section, b.body.trim()])))

const prefsUnchanged = (rec: PluginRecord, blocks: Section[], up: Section[]): boolean =>
  up.length > 0 &&
  (sameSections(blocks, inOrderOf(up, blocks)) ||
    (rec.prefsKey !== undefined
      ? rec.prefsKey === prefsKey(up)
      : up.length <= 6 && orders(up).some(o => rec.prefsHash === upHash(o))))

function liveBlocks(vault: string, name: string) {
  const cur = readPrefs(vault)
  return { cur, cut: cur === undefined ? ('missing' as const) : cutBlocks(cur, name) }
}

function planPrefs(vault: string, name: string, rec: PluginRecord, up: Section[]): PrefsPlan {
  const keep = { preferences: rec.preferences, prefsHash: rec.prefsHash, prefsKey: rec.prefsKey }
  const out: PrefsPlan = { changes: [], warnings: [], fields: keep }
  if (rec.preferences !== true) return up.length ? addPrefs(vault, name, up) : out
  const { cur, cut } = liveBlocks(vault, name)
  if (cut === 'missing' || cur === undefined) return markersMissing(out, name)
  if (prefsUnchanged(rec, cut.blocks, up)) return out
  return pristine(rec, cur, name)
    ? replacePrefs(vault, name, up, cut.prefs)
    : keepEdited(out, up, readStash(vault, name))
}

const pristine = (rec: PluginRecord, cur: string, name: string): boolean =>
  rec.prefsHash !== undefined && prefsHash(cur, name) === rec.prefsHash

function readStash(vault: string, name: string): string | undefined {
  const rel = join(upstreamRel(name), 'preferences.md')
  return existsSync(join(vault, rel)) ? readFileSync(join(vault, rel), 'utf8') : undefined
}

const keepEdited = (out: PrefsPlan, up: Section[], old?: string): PrefsPlan =>
  up.length
    ? {
        ...out,
        changes: old === asText(up) ? [] : [{ kind: 'forked', path: PREFS_FILE }],
        fork: asText(up),
      }
    : { ...out, changes: [{ kind: 'kept', path: PREFS_FILE }], fields: NO_PREFS }

export function updatePlugin(vault: string, name: string, opts: UpdateOptions): UpdateResult {
  assertVault(vault)
  const row = readRows(vault).find(r => r.name === name)
  if (!row) throw new Error(`plugin "${name}" not installed`)
  if (!row.enabled) throw new Error(`${name}: disabled, enable first`)
  const rec = readRecord(vault, name)
  const source = openSource(name, rec, opts.bundledRoot)
  try {
    return refresh({ vault, row, rec: rec ?? { files: {} }, opts }, pickDir(source, name))
  } finally {
    source.cleanup()
  }
}

type Files = {
  changes: Change[]
  writes: TxPlan['writes']
  remove: string[]
  files: Record<string, string>
}

function classifyEntries(vault: string, name: string, rec: PluginRecord, entries: Entry[]): Files {
  const out: Files = { changes: [], writes: [], remove: [], files: {} }
  const stashed = (p: string): Buffer | undefined =>
    existsSync(join(vault, p)) ? readFileSync(join(vault, p)) : undefined
  const stash = (rel: string): string => join(upstreamRel(name), relative('anatomy', rel))
  for (const { src, dest } of entries) {
    const data = readFileSync(src)
    const recorded = rec.files[dest]
    const live = hashOf(vault, dest)
    const fresh = sha256(data)
    out.files[dest] = recorded ?? fresh
    if (fresh === recorded) continue
    if (recorded === undefined || live === undefined || live === recorded) {
      out.changes.push({ kind: recorded === undefined ? 'added' : 'updated', path: dest })
      out.writes.push({ dest, data })
      out.files[dest] = fresh
    } else {
      const old = stashed(stash(dest))
      if (!old?.equals(data)) out.changes.push({ kind: 'forked', path: dest })
      out.writes.push({ dest: stash(dest), data })
    }
  }
  return out
}

function classifyDropped(vault: string, rec: PluginRecord, out: Files, entries: Entry[]): void {
  const dests = new Set(entries.map(e => e.dest))
  for (const [dest, recorded] of Object.entries(rec.files)) {
    const live = hashOf(vault, dest)
    if (dests.has(dest) || live === undefined) continue
    if (live === recorded) out.remove.push(dest)
    out.changes.push({ kind: live === recorded ? 'removed' : 'kept', path: dest })
  }
}

function classifyFiles(vault: string, name: string, rec: PluginRecord, entries: Entry[]): Files {
  const out = classifyEntries(vault, name, rec, entries)
  classifyDropped(vault, rec, out, entries)
  return out
}

const buildRecord = (files: Files['files'], pp: PrefsPlan): PluginRecord => ({
  files,
  ...(pp.fields.preferences ? { preferences: true } : {}),
  ...(pp.fields.prefsHash ? { prefsHash: pp.fields.prefsHash } : {}),
  ...(pp.fields.prefsKey ? { prefsKey: pp.fields.prefsKey } : {}),
})

type Ctx = { vault: string; row: PluginRow; rec: PluginRecord; opts: UpdateOptions }

function refresh({ vault, row, rec, opts }: Ctx, dir: string): UpdateResult {
  const name = row.name
  const manifest = checkedManifest(dir)
  const { entries, errors, prefs: upPrefs } = planContributions(dir, name, manifest)
  errors.push(...collisions(vault, name, entries, rec.files))
  if (errors.length) throw new PluginInstallError(errors)
  const { changes, writes, remove, files } = classifyFiles(vault, name, rec, entries)
  const pp = planPrefs(vault, name, rec, upPrefs)
  changes.push(...pp.changes)
  if (pp.fork !== undefined)
    writes.push({ dest: join(upstreamRel(name), 'preferences.md'), data: pp.fork })
  const version = versionOf(manifest)
  const routes = manifest.gilberto.routes ?? {}
  const upToDate = !changes.length && version === row.version && sameRoutes(routes, row.routes)
  const result = { name, version, changes, warnings: pp.warnings, upToDate, dryRun: opts.dryRun }
  if (upToDate || opts.dryRun) return result
  const record = { ...buildRecord(files, pp), source: rec.source ?? name }
  commit(vault, { name, version, routes, writes, remove, record, prefs: pp.next }, opts)
  return result
}

function commit(vault: string, tx: TxPlan, opts: UpdateOptions): void {
  const remove = existsSync(join(vault, upstreamRel(tx.name)))
    ? [upstreamRel(tx.name), ...tx.remove]
    : tx.remove
  applyTx(
    vault,
    { ...tx, remove },
    { now: opts.now ?? today, ...(opts.onMove ? { onMove: opts.onMove } : {}) },
  )
  for (const rel of remove) prune(vault, rel)
}
