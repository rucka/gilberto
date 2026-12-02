import { posix } from 'node:path'
import type { ImportConfig } from './config.js'
import { isDenied } from './deny.js'
import type { Fs } from './fs.js'
import { textDiff } from './diff.js'
import type { Plan } from './plan.js'

export interface LinkToken {
  raw: string
  target: string
  heading?: string
  alias?: string
  escaped?: true
  embed: boolean
  line: number
  start: number
  end: number
}

const WIKILINK = /(!?)\[\[([^[\]|#\n]+?)(#[^[\]|\n]*?)?(?:(\\?\|)([^[\]\n]*))?\]\]/g
const INLINE_CODE = /(?<!`)(`+)(?!`)(?:(?!\n[^\S\n]*\n)[\s\S])*?(?<!`)\1(?!`)/g
const blank = (s: string): string => s.replace(/[^\n]/g, ' ')

function maskCode(text: string): string {
  let fence: { ch: string; len: number } | undefined
  let out = ''
  for (const line of text.split(/(?<=\n)/)) {
    const m = /^ {0,3}(`{3,}|~{3,})/.exec(line)
    if (fence) {
      if (
        m &&
        m[1]![0] === fence.ch &&
        m[1]!.length >= fence.len &&
        /^[^\S\n]*\n?$/.test(line.slice(m[0].length))
      )
        fence = undefined
      out += blank(line)
    } else if (m) {
      fence = { ch: m[1]![0]!, len: m[1]!.length }
      out += blank(line)
    } else out += line
  }
  return out.replace(INLINE_CODE, blank)
}

export function tokenize(text: string): LinkToken[] {
  const masked = maskCode(text)
  const tokens: LinkToken[] = []
  for (const m of masked.matchAll(WIKILINK)) {
    const target = m[2]!.trim()
    if (target === '' || target.includes('://')) continue
    const start = m.index
    tokens.push({
      raw: text.slice(start, start + m[0].length),
      target,
      ...(m[3] === undefined ? {} : { heading: m[3].slice(1) }),
      ...(m[4] === undefined ? {} : { alias: m[5]! }),
      ...(m[4] === '\\|' ? { escaped: true as const } : {}),
      embed: m[1] === '!',
      line: masked.slice(0, start).split('\n').length,
      start,
      end: start + m[0].length,
    })
  }
  return tokens
}

export type Reason = 'missing-target' | 'ambiguous' | 'denied-target'
export type Resolution = { target: string; changed: boolean } | { unresolved: Reason }

const keyOf = (p: string): string => p.replace(/^\//, '').replace(/\.md$/i, '').toLowerCase()

const suffix = (cand: string, key: string): boolean => cand === key || cand.endsWith(`/${key}`)

export function resolve(token: LinkToken, plan: Plan, deny: string[], from: string): Resolution {
  const key = keyOf(token.target)
  const cands = plan.entries.filter(e => e.action === 'denied' || e.target !== '')
  const mapped = cands.filter(e => e.action !== 'denied')
  const self = mapped.find(e => keyOf(e.target) === key)
  if (self) return { target: stripMd(self.target), changed: false }
  const rel = posix.normalize(posix.join(posix.dirname(from).toLowerCase(), key))
  const all = cands.filter(e => suffix(keyOf(e.source), key) || keyOf(e.source) === rel)
  const exact = all.filter(e => keyOf(e.source) === rel)
  const hits = all.length > 1 && exact.length === 1 ? exact : all
  if (hits.length === 0)
    return { unresolved: isDenied(token.target, deny) ? 'denied-target' : 'missing-target' }
  if (hits.length > 1) return { unresolved: 'ambiguous' }
  const hit = hits[0]!
  return hit.action === 'denied'
    ? { unresolved: 'denied-target' }
    : { target: stripMd(hit.target), changed: true }
}

const stripMd = (p: string): string => p.replace(/\.md$/i, '')

export interface LinkChange {
  line: number
  before: string
  after: string
}
export interface UnresolvedLink {
  line: number
  raw: string
  reason: Reason
}

export function rewriteText(
  text: string,
  from: string,
  plan: Plan,
  deny: string[],
): { text: string; changes: LinkChange[]; unresolved: UnresolvedLink[] } {
  const changes: LinkChange[] = []
  const unresolved: UnresolvedLink[] = []
  let out = ''
  let pos = 0
  for (const t of tokenize(text)) {
    const r = resolve(t, plan, deny, from)
    if ('unresolved' in r) {
      unresolved.push({ line: t.line, raw: t.raw, reason: r.unresolved })
      continue
    }
    if (!r.changed) continue
    const after = `${t.embed ? '!' : ''}[[${r.target}${t.heading === undefined ? '' : `#${t.heading}`}${t.alias === undefined ? '' : `${t.escaped ? '\\' : ''}|${t.alias}`}]]`
    changes.push({ line: t.line, before: t.raw, after })
    out += text.slice(pos, t.start) + after
    pos = t.end
  }
  return { text: out + text.slice(pos), changes, unresolved }
}

export interface FileRewrite {
  file: string
  text: string
  changes: LinkChange[]
}
export interface LinkReport {
  files: FileRewrite[]
  unresolved: (UnresolvedLink & { file: string })[]
  errors: { file: string; message: string }[]
}

export function rewritePlan(plan: Plan, cfg: ImportConfig, fs: Fs): LinkReport {
  const report: LinkReport = { files: [], unresolved: [], errors: [] }
  for (const e of plan.entries) {
    if (e.action === 'denied' || !e.target.endsWith('.md')) continue
    let text: string
    try {
      text = typeof e.content === 'string' ? e.content : fs.read(`${cfg.vault}/${e.target}`)
    } catch (err) {
      report.errors.push({ file: e.target, message: (err as Error).message })
      continue
    }
    const r = rewriteText(text, e.source, plan, cfg.deny)
    if (r.changes.length > 0)
      report.files.push({ file: e.target, text: r.text, changes: r.changes })
    for (const u of r.unresolved) report.unresolved.push({ file: e.target, ...u })
  }
  return report
}

export function foldRewrites(plan: Plan, report: LinkReport, cfg: ImportConfig, fs: Fs): void {
  for (const f of report.files) {
    const e = plan.entries.find(x => x.target === f.file)
    if (!e) continue
    e.content = f.text
    delete e.diff
    const dest = `${cfg.vault}/${f.file}`
    if (!fs.exists(dest)) continue
    const existing = fs.read(dest)
    if (existing === f.text) {
      e.action = 'skip'
      e.reason = 'unchanged'
      delete e.content
    } else {
      e.action = 'update'
      e.reason = 'target exists, content differs'
      e.diff = textDiff(existing, f.text)
    }
  }
  report.files = report.files.filter(
    f => plan.entries.find(x => x.target === f.file)?.action !== 'skip',
  )
}

export function applyRewrite(report: LinkReport, cfg: ImportConfig, fs: Fs): string[] {
  for (const f of report.files) fs.write(`${cfg.vault}/${f.file}`, f.text)
  return report.files.map(f => f.file)
}

export function renderLinkReport(r: LinkReport): string {
  return [
    ...r.files.flatMap(f =>
      f.changes.map(c => `link ${f.file}:${c.line} ${c.before} -> ${c.after}`),
    ),
    ...r.unresolved.map(u => `unresolved ${u.file}:${u.line} ${u.raw} (${u.reason})`),
    ...r.errors.map(e => `error ${e.file}: ${e.message}`),
  ].join('\n')
}

export const linkExitCode = (r: LinkReport, strict: boolean): number =>
  strict && r.unresolved.length > 0 ? 1 : 0
