import { spawnSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { join, resolve } from 'node:path'

export const V1_CONNECTORS = ['rss', 'atom', 'youtube', 'http'] as const
export const FORGE_TYPES = [
  ...V1_CONNECTORS,
  ...'medical oura withings google-calendar outlook-calendar icloud-calendar caldav gmail outlook-mail imap-mail apple-mail'.split(
    ' ',
  ),
]
const MANUAL_ONLY_TYPES = ['telegram']
const CADENCES = ['realtime', 'hourly', 'daily', 'weekly', 'monthly']
const SLUG = /^[a-z0-9][a-z0-9-]{0,63}$/
const BAD_CHARS = /[\s\\<>"{}|^`]/
const isControl = (s: string) =>
  [...s].some(c => c.charCodeAt(0) < 0x20 || c.charCodeAt(0) === 0x7f)
const URL_PARTS = /^(https?):\/\/([^/?#]*)([^?#]*)(.*)$/i
const KEY = /^(?:"([^"\n]+)"|(https?:\/\/\S+?)):[ \t]*$/gm
const FORGE_SCRIPT = resolve(
  import.meta.dirname,
  '../../../plugins/gilberto-core/skills/mechanic-forge-source/script.py',
)

export type SourceEntry = {
  type: string
  url: string
  cadence: string
  target_topic: string
  contributor?: string
}
export type ImportConfig = { topics: string[]; sources?: SourceEntry[] }
export type SourceError = { index: number; url: string; code: string; detail?: unknown }
export type RegisterReport = {
  registered: SourceEntry[]
  skipped: SourceEntry[]
  manualOnly: SourceEntry[]
  errors: SourceError[]
  exitCode: 0 | 1
}
export type RegisterOptions = { vault: string; dryRun?: boolean; forgeScript?: string }

const contributor = (e: SourceEntry) => e.contributor ?? 'core'
const registryPath = (e: SourceEntry) =>
  `anatomy/playbooks/intelligence/sources/${contributor(e)}.md`

function normalizeUrl(raw: string): string | undefined {
  const m =
    typeof raw === 'string' && !BAD_CHARS.test(raw) && !isControl(raw) ? URL_PARTS.exec(raw) : null
  if (!m || !m[2] || m[2].includes('@') || m[3]!.split('/').includes('..')) return undefined
  const host = m[2].toLowerCase()
  if (!/^(?:[A-Za-z0-9._~-]+|\[[0-9A-Fa-f:.]+\])(?::\d*)?$/.test(host)) return undefined
  return `${m[1]!.toLowerCase()}://${host}${m[3] === '/' ? '' : m[3]}${m[4]}`
}

const isObject = (e: unknown) => e !== null && typeof e === 'object' && !Array.isArray(e)

function firstError(e: SourceEntry, topics: string[]): string | undefined {
  if (![...FORGE_TYPES, ...MANUAL_ONLY_TYPES].includes(e.type)) return 'INVALID_TYPE'
  if (normalizeUrl(e.url) === undefined) return 'INVALID_URL'
  if (!CADENCES.includes(e.cadence)) return 'INVALID_CADENCE'
  if (!SLUG.test(e.target_topic) || !SLUG.test(contributor(e))) return 'INVALID_SLUG'
  if (!topics.includes(e.target_topic)) return 'UNKNOWN_TOPIC'
  return undefined
}

export function validateSources(config: ImportConfig): {
  valid: SourceEntry[]
  errors: SourceError[]
} {
  const valid: SourceEntry[] = []
  const errors: SourceError[] = []
  ;(config.sources ?? []).forEach((e, index) => {
    const code = isObject(e) ? firstError(e, config.topics) : 'INVALID_ENTRY'
    if (code) errors.push({ index, url: String((e as SourceEntry | null)?.url), code })
    else valid.push(e)
  })
  return { valid, errors }
}

function registered(vault: string, e: SourceEntry): Set<string> {
  const path = join(vault, registryPath(e))
  if (!existsSync(path)) return new Set()
  const keys = new Set<string>()
  for (const m of readFileSync(path, 'utf8').matchAll(KEY)) {
    const n = normalizeUrl((m[1] ?? m[2])!)
    if (n) keys.add(n)
  }
  return keys
}

function forge(e: SourceEntry, o: RegisterOptions) {
  const args = [
    o.forgeScript ?? FORGE_SCRIPT,
    `--type=${e.type}`,
    `--url=${e.url}`,
    `--cadence=${e.cadence}`,
    '--target-pillar=intelligence',
    `--target-topic=${e.target_topic}`,
    `--contributor=${contributor(e)}`,
  ]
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

function dryRunKnown(e: SourceEntry, o: RegisterOptions, seen: Set<string>): boolean {
  const n = normalizeUrl(e.url)!
  const key = `${registryPath(e)}|${n}`
  const known = seen.has(key) || registered(o.vault, e).has(n)
  seen.add(key)
  return known
}

export function registerSources(config: ImportConfig, options: RegisterOptions): RegisterReport {
  const { valid, errors } = validateSources(config)
  const report: RegisterReport = {
    registered: [],
    skipped: [],
    manualOnly: [],
    errors,
    exitCode: 0,
  }
  const seen = new Set<string>()
  for (const e of valid) {
    if (!(V1_CONNECTORS as readonly string[]).includes(e.type)) report.manualOnly.push(e)
    else if (options.dryRun)
      (dryRunKnown(e, options, seen) ? report.skipped : report.registered).push(e)
    else {
      const r = forge(e, options)
      if (r.status !== 'error') (r.skipped.length ? report.skipped : report.registered).push(e)
      else
        report.errors.push({
          index: config.sources!.indexOf(e),
          url: e.url,
          code: r.errors[0]?.code ?? 'FORGE_FAILED',
        })
    }
  }
  report.exitCode = report.errors.length ? 1 : 0
  return report
}
