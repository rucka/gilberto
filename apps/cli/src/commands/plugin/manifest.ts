import { readFileSync, realpathSync } from 'node:fs'
import { basename, isAbsolute, join, relative, resolve, sep } from 'node:path'
import { z } from 'zod'

const paths = z.array(z.string().min(1))

const gilbertoBlock = z
  .object({
    kind: z.enum(['core', 'pillar', 'connector']),
    pillar: z.string().min(1).optional(),
    skills: paths.optional(),
    templates: paths.optional(),
    playbooks: z.record(z.string().min(1)).optional(),
    processes: paths.optional(),
    capabilities: paths.optional(),
    preferences: z.string().min(1).optional(),
    routes: z.record(z.string().min(1)).optional(),
  })
  .strict()

export const manifestSchema = z
  .object({
    name: z.string().min(1),
    description: z.string().min(1),
    author: z
      .object({ name: z.string().min(1) })
      .passthrough()
      .optional(),
    skills: paths.default([]),
    gilberto: gilbertoBlock,
  })
  .passthrough()

export type Manifest = z.infer<typeof manifestSchema>
export type ManifestResult = { ok: true; manifest: Manifest } | { ok: false; errors: string[] }

export const MANIFEST_PATH = join('.claude-plugin', 'plugin.json')

const fail = (...errors: string[]): ManifestResult => ({ ok: false, errors })

export function parseManifest(file: string): ManifestResult {
  let raw: unknown
  try {
    raw = JSON.parse(readFileSync(file, 'utf8'))
  } catch (e) {
    return fail(`${file}: ${e instanceof Error ? e.message : String(e)}`)
  }
  const parsed = manifestSchema.safeParse(raw)
  if (parsed.success) return { ok: true, manifest: parsed.data }
  return fail(
    ...parsed.error.issues.map(i => {
      const keys = i.code === 'unrecognized_keys' ? `: ${i.keys.join(', ')}` : ''
      return `${file}: ${i.path.join('.') || '(root)'}: ${i.message}${keys}`
    }),
  )
}

const normalize = (p: string): string => join(p)

function duplicateSkills(skills: string[]): string[] {
  const names = new Set<string>()
  const seen = new Set<string>()
  const errors: string[] = []
  for (const skill of skills) {
    const path = normalize(skill)
    const name = basename(path)
    if (seen.has(path) || names.has(name)) errors.push(`duplicate skill: ${skill}`)
    seen.add(path)
    names.add(name)
  }
  return errors
}

// Mirrors DOMAINS in plugins/gilberto-core/skills/_lib/playbook.py (the CLI cannot import Python).
export const PLAYBOOK_DOMAINS = ['ingest', 'structure', 'surface', 'act', 'reflect', 'next']

function pillarErrors({ kind, pillar, playbooks = {} }: Manifest['gilberto']): string[] {
  if (kind === 'pillar' && !pillar)
    return ['pillar mismatch: kind "pillar" requires gilberto.pillar']
  if (kind !== 'pillar' && pillar)
    return [`pillar mismatch: kind "${kind}" must not declare gilberto.pillar ("${pillar}")`]
  const keys = Object.keys(playbooks)
  if (kind !== 'pillar')
    return keys.map(key => `pillar mismatch: playbook "${key}" requires kind "pillar"`)
  return keys
    .filter(key => !PLAYBOOK_DOMAINS.includes(key.split('/')[0] ?? ''))
    .map(key => `invalid playbook domain: "${key}" (expected one of ${PLAYBOOK_DOMAINS.join('|')})`)
}

// Mirrors PROCESSES in plugins/gilberto-core/skills/_lib/plugins.py (the CLI cannot import Python).
export const ROUTE_PROCESSES = ['next', 'surface', 'reflect']

const SLUG = /^[a-z0-9][a-z0-9-]{0,63}$/

function routeErrors({ kind, routes = {} }: Manifest['gilberto'], skills: string[]): string[] {
  const keys = Object.keys(routes)
  if (kind !== 'pillar' && keys.length) return ['pillar mismatch: routes require kind "pillar"']
  const declared = skills.map(s => basename(normalize(s)))
  return keys.flatMap(key => {
    const skill = routes[key]!
    const reason = !ROUTE_PROCESSES.includes(key)
      ? `unknown process, expected one of ${ROUTE_PROCESSES.join('|')}`
      : !SLUG.test(skill)
        ? `skill "${skill}" is not a slug`
        : !declared.includes(skill)
          ? `skill "${skill}" not declared by plugin`
          : ''
    return reason ? [`invalid route: "${key}" (${reason})`] : []
  })
}

export function insidePluginDir(dir: string, skill: string): boolean {
  try {
    const rel = relative(realpathSync(dir), realpathSync(resolve(dir, skill)))
    return !(rel === '..' || rel.startsWith('..' + sep) || isAbsolute(rel))
  } catch {
    return false
  }
}

function missingSkills(dir: string, skills: string[]): string[] {
  return skills
    .filter(skill => !insidePluginDir(dir, skill))
    .map(skill => `skills path not found under plugin dir: ${skill}`)
}

export function validateManifest(dir: string): ManifestResult {
  const parsed = parseManifest(join(dir, MANIFEST_PATH))
  if (!parsed.ok) return parsed
  const { manifest } = parsed
  const skills = [...manifest.skills, ...(manifest.gilberto.skills ?? [])]
  const errors = [
    ...duplicateSkills(skills),
    ...pillarErrors(manifest.gilberto),
    ...routeErrors(manifest.gilberto, skills),
    ...missingSkills(dir, skills),
  ]
  return errors.length ? { ok: false, errors } : parsed
}
