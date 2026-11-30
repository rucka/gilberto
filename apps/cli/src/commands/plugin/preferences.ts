import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { sha256 } from './record.js'

export type Section = { section: string; body: string }
export type Cut = { prefs: string; blocks: Section[] }

const open = (name: string): string => `<!-- plugin:${name} -->`
const close = (name: string): string => `<!-- /plugin:${name} -->`
const heading = (l: string): string | undefined => /^## (.+?)\s*$/.exec(l)?.[1]

export const hasMarkers = (md: string): boolean => /<!--\s*\/?plugin:/.test(md)

export function parseSections(md: string): Section[] {
  const out: { section: string; lines: string[] }[] = []
  for (const l of md.split('\n')) {
    const h = heading(l)
    if (h) out.push({ section: h, lines: [] })
    else out.at(-1)?.lines.push(l)
  }
  return out.map(({ section, lines }) => ({ section, body: lines.join('\n').trim() }))
}

const lastContent = (lines: string[], from: number): number => {
  let end = from
  for (let i = from + 1; i < lines.length && heading(lines[i]!) === undefined; i++)
    if (lines[i]!.trim()) end = i
  return end
}

export function insertBlocks(prefs: string, name: string, sections: Section[]): string {
  const lines = prefs.split('\n')
  for (const { section, body } of sections) {
    let at = lines.findIndex(l => heading(l) === section)
    if (at < 0) {
      const last = lines.reduce((a, l, i) => (l.trim() ? i : a), -1)
      lines.splice(last + 1, 0, '', `## ${section}`)
      at = last + 2
    }
    const end = lastContent(lines, at)
    lines.splice(end + 1, 0, '', open(name), ...body.split('\n'), close(name))
  }
  return lines.join('\n')
}

export function cutBlocks(prefs: string, name: string): Cut | 'missing' {
  const lines = prefs.split('\n')
  const blocks: Section[] = []
  let current = ''
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i]!
    const h = heading(l)
    if (h !== undefined) current = h
    if (l.trim() === close(name)) return 'missing'
    if (l.trim() !== open(name)) continue
    const end = lines.findIndex((x, j) => j > i && x.trim() === close(name))
    if (end < 0 || lines.slice(i + 1, end).some(x => x.trim() === open(name))) return 'missing'
    blocks.push({ section: current, body: lines.slice(i + 1, end).join('\n') })
    const from = lines[i - 1]?.trim() === '' ? i - 1 : i
    lines.splice(from, end - from + 1)
    i = from - 1
  }
  return blocks.length ? { prefs: lines.join('\n'), blocks } : 'missing'
}

export const PREFS_FILE = join('anatomy', 'preferences.md')

export const readPrefs = (vault: string): string | undefined =>
  existsSync(join(vault, PREFS_FILE)) ? readFileSync(join(vault, PREFS_FILE), 'utf8') : undefined

export const writePrefs = (vault: string, md: string): void =>
  writeFileSync(join(vault, PREFS_FILE), md)

export type PrefsCut = { blocks: Section[]; next: string } | { warning: string }

export function planCut(
  vault: string,
  name: string,
  had: boolean | undefined,
): PrefsCut | undefined {
  const prefs = readPrefs(vault)
  if (!had || prefs === undefined) return undefined
  const cut = cutBlocks(prefs, name)
  return cut === 'missing'
    ? { warning: `${name}: preferences markers missing, nothing cut` }
    : { blocks: cut.blocks, next: cut.prefs }
}

/** sha256 of the plugin's marker-block bodies in `prefs`; undefined when it has none. */
export function prefsHash(prefs: string, name: string): string | undefined {
  const cut = cutBlocks(prefs, name)
  return cut === 'missing'
    ? undefined
    : sha256(JSON.stringify(cut.blocks.map(b => [b.section, b.body])))
}

/** Order-insensitive hash of upstream sections, for the upstream-unchanged check. */
export const prefsKey = (up: Section[]): string =>
  sha256(JSON.stringify(up.map(s => JSON.stringify([s.section, s.body.trim()])).sort()))
