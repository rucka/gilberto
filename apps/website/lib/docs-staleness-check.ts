/**
 * Docs staleness check (file-based, no git history): fails when the docs drift from the sources.
 * - every shipped skill (plugins/<plugin>/skills/<name>) is listed in reference/skills.mdx
 * - every shipped process skill (*-process-*) is named by at least one guide
 * - every CLI command (apps/cli/src/commands/<name>) is documented in reference/cli.mdx
 * Usage: tsx lib/docs-staleness-check.ts  (DOCS_STALENESS_ROOT overrides the repo root)
 */
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

export interface Sources {
  skills: string[]
  catalog: string
  guides: string[]
  commands: string[]
  cliDoc: string
}

const escape = (s: string): string => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

export const findDrift = (s: Sources): string[] => [
  ...s.skills
    .filter(n => !s.catalog.includes(`\`${n}\``))
    .map(n => `skill ${n} missing from reference/skills.mdx`),
  ...s.skills
    .filter(
      n =>
        n.includes('-process-') &&
        !s.guides.some(g => new RegExp(`(?<![\\w-])${escape(n)}(?![\\w-])`).test(g)),
    )
    .map(n => `process skill ${n} has no guide under guides/`),
  ...s.commands
    .filter(c => !new RegExp(`gilberto ${escape(c)}\\b`).test(s.cliDoc))
    .map(c => `CLI command ${c} undocumented in reference/cli.mdx`),
]

const dirs = (p: string): string[] =>
  existsSync(p)
    ? readdirSync(p).filter(n => !n.startsWith('_') && statSync(join(p, n)).isDirectory())
    : []

const mdx = (p: string): string[] =>
  dirs(p)
    .flatMap(d => mdx(join(p, d)))
    .concat(
      readdirSync(p)
        .filter(n => n.endsWith('.mdx'))
        .map(n => readFileSync(join(p, n), 'utf8')),
    )

export const readSources = (root: string): Sources => {
  const docs = join(root, 'apps', 'website', 'content', 'docs')
  const plugins = join(root, 'plugins')
  return {
    skills: dirs(plugins).flatMap(p => dirs(join(plugins, p, 'skills'))),
    catalog: readFileSync(join(docs, 'reference', 'skills.mdx'), 'utf8'),
    guides: mdx(join(docs, 'guides')),
    commands: dirs(join(root, 'apps', 'cli', 'src', 'commands')),
    cliDoc: readFileSync(join(docs, 'reference', 'cli.mdx'), 'utf8'),
  }
}

export const main = (): number => {
  const root =
    process.env.DOCS_STALENESS_ROOT ?? fileURLToPath(new URL('../../..', import.meta.url))
  const drift = findDrift(readSources(root))
  console.log(drift.length ? `FAIL: ${drift.length} stale` : 'PASS: docs in sync with sources')
  for (const d of drift) console.log(`  - ${d}`)
  return drift.length ? 1 : 0
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) process.exit(main())
