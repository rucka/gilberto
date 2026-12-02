import { parse, stringify } from 'yaml'

const ALIASES: Record<string, string> = {
  name: 'title',
  date: 'created',
  modified: 'updated',
}
const KNOWN = new Set(['title', 'type', 'created', 'updated', 'tags', 'topics'])

export function splitFrontmatter(text: string): { data: Record<string, unknown>; body: string } {
  const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?/.exec(text)
  if (!m) return { data: {}, body: text }
  let data: unknown
  try {
    data = parse(m[1] ?? '')
  } catch {
    return { data: {}, body: text }
  }
  if (typeof data !== 'object' || data === null || Array.isArray(data))
    return { data: {}, body: text }
  return { data: data as Record<string, unknown>, body: text.slice(m[0].length) }
}

function bucket(data: Record<string, unknown>): [Record<string, unknown>, Record<string, unknown>] {
  const known: Record<string, unknown> = {}
  const legacy: Record<string, unknown> = {}
  for (const [k, v] of Object.entries(data)) {
    const key = ALIASES[k] ?? k
    if (KNOWN.has(key) && !(key in known)) known[key] = v
    else legacy[`$legacy_${k}`] = v
  }
  return [known, legacy]
}

function normalizeTopics(t: unknown, fallback?: string): unknown[] | undefined {
  if (Array.isArray(t) && t.length > 0) return t
  if (typeof t === 'string' && t !== '') return [t]
  return fallback === undefined ? undefined : [fallback]
}

export function normalizeFrontmatter(
  data: Record<string, unknown>,
  defaults: { title: string; date: string; topic?: string },
): Record<string, unknown> {
  const [out, legacy] = bucket(data)
  const created = out['created'] ?? defaults.date
  const topics = normalizeTopics(out['topics'], defaults.topic)
  return {
    title: out['title'] ?? defaults.title,
    type: out['type'] ?? 'entity',
    created,
    updated: out['updated'] ?? created,
    ...(topics === undefined ? {} : { topics }),
    ...(out['tags'] === undefined ? {} : { tags: out['tags'] }),
    ...legacy,
  }
}

export function renderDocument(data: Record<string, unknown>, body: string): string {
  return `---\n${stringify(data)}---\n${body}`
}
