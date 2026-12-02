export interface ImportConfig {
  source: string
  vault: string
  include: string[]
  exclude: string[]
  topics: Record<string, string>
  descriptions?: Record<string, string>
  deny: string[]
}

export class ConfigError extends Error {}

const strList = (raw: Record<string, unknown>, field: string, dflt: string[]): string[] => {
  const v = raw[field]
  if (v === undefined) return dflt
  if (!Array.isArray(v) || v.some(x => typeof x !== 'string'))
    throw new ConfigError(`config.${field}: expected array of strings`)
  return v as string[]
}

const requireString = (raw: Record<string, unknown>, f: string): string => {
  const v = raw[f]
  if (typeof v !== 'string' || v === '')
    throw new ConfigError(`config.${f}: expected non-empty string`)
  return v
}

const parseTopics = (t: unknown): Record<string, string> => {
  if (typeof t !== 'object' || t === null || Array.isArray(t) || Object.keys(t).length === 0)
    throw new ConfigError('config.topics: expected non-empty object folder -> topic')
  for (const [k, v] of Object.entries(t))
    if (typeof v !== 'string' || v === '' || v.includes('..') || v.startsWith('/'))
      throw new ConfigError(`config.topics.${k}: expected relative topic name`)
  return t as Record<string, string>
}

const parseDescriptions = (d: unknown): Record<string, string> => {
  if (d === undefined) return {}
  if (
    typeof d !== 'object' ||
    d === null ||
    Array.isArray(d) ||
    Object.values(d).some(v => typeof v !== 'string')
  )
    throw new ConfigError('config.descriptions: expected object topic -> string')
  return d as Record<string, string>
}

export function parseConfig(input: unknown): ImportConfig {
  if (typeof input !== 'object' || input === null || Array.isArray(input))
    throw new ConfigError('config: expected object')
  const raw = input as Record<string, unknown>
  return {
    source: requireString(raw, 'source'),
    vault: requireString(raw, 'vault'),
    include: strList(raw, 'include', ['**/*']),
    exclude: strList(raw, 'exclude', []),
    topics: parseTopics(raw['topics']),
    descriptions: parseDescriptions(raw['descriptions']),
    deny: strList(raw, 'deny', []),
  }
}
