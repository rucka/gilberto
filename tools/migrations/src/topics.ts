import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import type { ImportConfig } from './config.js'

const FORGE_SCRIPT = resolve(
  import.meta.dirname,
  '../../../plugins/gilberto-core/skills/mechanic-forge-topic/script.py',
)
const SLUG = /^[a-z0-9][a-z0-9-]{0,63}$/
const RESERVED = ['me', 'pulse', 'projects', 'intelligence', 'journey', 'network', 'anatomy']
const TOPICS = 'anatomy/topics.md'
const PREFS = 'anatomy/preferences.md'

export type TopicOptions = { vault: string; dryRun?: boolean; forgeScript?: string }
export type TopicError = { topic: string; code: string }
export type TopicReport = {
  registry: { register: string[]; skip: string[] }
  preferences: { register: string[]; skip: string[] }
  errors: TopicError[]
  exitCode: 0 | 1
}

const inRegistry = (text: string, slug: string) =>
  text
    .split('\n')
    .filter(l => l.startsWith('|'))
    .slice(2)
    .some(l => l.slice(1).split('|')[0]!.trim() === slug)

const SECTION = /^## Topics[ \t]*$/m
const listed = (text: string, slug: string) => {
  const m = SECTION.exec(text)
  if (!m) return false
  const rest = text.slice(m.index + m[0].length)
  const body = rest.split(/^## /m)[0]!
  return body.split('\n').some(l => l.trim() === `- ${slug}`)
}

export function appendPreference(text: string, slug: string): string {
  const m = SECTION.exec(text)
  if (!m) {
    const sep = text === '' || text.endsWith('\n\n') ? '' : text.endsWith('\n') ? '\n' : '\n\n'
    return `${text}${sep}## Topics\n\n- ${slug}\n`
  }
  const start = m.index + m[0].length
  const next = text.slice(start).search(/^## /m)
  const end = next < 0 ? text.length : start + next
  const head = text.slice(0, end).replace(/\s+$/, '')
  const bulleted = head
    .slice(start)
    .split('\n')
    .some(l => l.startsWith('- '))
  return `${head}${bulleted ? '\n' : '\n\n'}- ${slug}\n${next < 0 ? '' : `\n${text.slice(end)}`}`
}

function forge(slug: string, description: string, o: TopicOptions) {
  const args = [o.forgeScript ?? FORGE_SCRIPT, `--slug=${slug}`]
  if (description) args.push(`--description=${description}`)
  const r = spawnSync('python3', args, {
    encoding: 'utf8',
    env: { ...process.env, GILBERTO_ROOT: o.vault },
  })
  try {
    return JSON.parse(r.stdout) as {
      status: string
      skipped: string[]
      errors: { code: string }[]
    }
  } catch {
    return { status: 'error', skipped: [], errors: [{ code: 'FORGE_FAILED' }] }
  }
}

const precheck = (slug: string, o: TopicOptions): string | undefined => {
  if (!SLUG.test(slug)) return 'INVALID_SLUG'
  if (RESERVED.includes(slug)) return 'RESERVED_NAME'
  if (!existsSync(join(o.vault, TOPICS))) return 'REGISTRY_NOT_FOUND'
  if (!existsSync(join(o.vault, PREFS))) return 'PREFERENCES_NOT_FOUND'
  return undefined
}

function registerPref(slug: string, o: TopicOptions, report: TopicReport) {
  const prefsPath = join(o.vault, PREFS)
  const prefs = readFileSync(prefsPath, 'utf8')
  if (listed(prefs, slug)) report.preferences.skip.push(slug)
  else {
    if (!o.dryRun) writeFileSync(prefsPath, appendPreference(prefs, slug))
    report.preferences.register.push(slug)
  }
}

function registerOne(slug: string, cfg: ImportConfig, o: TopicOptions, report: TopicReport) {
  const known = inRegistry(readFileSync(join(o.vault, TOPICS), 'utf8'), slug)
  if (!o.dryRun && !known) {
    const r = forge(slug, cfg.descriptions?.[slug] ?? '', o)
    if (r.status === 'error') {
      report.errors.push({ topic: slug, code: r.errors[0]?.code ?? 'FORGE_FAILED' })
      return
    }
  }
  report.registry[known ? 'skip' : 'register'].push(slug)
  registerPref(slug, o, report)
}

export function registerTopics(cfg: ImportConfig, o: TopicOptions): TopicReport {
  const report: TopicReport = {
    registry: { register: [], skip: [] },
    preferences: { register: [], skip: [] },
    errors: [],
    exitCode: 0,
  }
  for (const slug of new Set(Object.values(cfg.topics))) {
    const code = precheck(slug, o)
    if (code) report.errors.push({ topic: slug, code })
    else registerOne(slug, cfg, o, report)
  }
  report.exitCode = report.errors.length ? 1 : 0
  return report
}

export function renderTopicReport(r: TopicReport): string {
  const rows = (file: string, s: { register: string[]; skip: string[] }) => [
    ...s.register.map(t => `register ${file} ${t}`),
    ...s.skip.map(t => `skip     ${file} ${t}`),
  ]
  return [
    ...rows(TOPICS, r.registry),
    ...rows(PREFS, r.preferences),
    ...r.errors.map(e => `error    ${e.topic} ${e.code}`),
  ].join('\n')
}
