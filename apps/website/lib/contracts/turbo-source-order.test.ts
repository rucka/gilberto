import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { REPO } from './docs-tree'

// `next build` (fumadocs-mdx) rewrites .source/ while a parallel `ts:check` (also fumadocs-mdx
// + tsc) reads it: the website's ts:check must run after its own build (ported from pair #568).
describe('turbo: website ts:check is ordered after the build that regenerates .source', () => {
  const turbo = JSON.parse(readFileSync(join(REPO, 'turbo.json'), 'utf8')) as {
    tasks: Record<string, { dependsOn?: string[] }>
  }

  it('@gilberto/website#ts:check dependsOn build and keeps ^build', () => {
    const deps = turbo.tasks['@gilberto/website#ts:check']?.dependsOn ?? []
    expect(deps).toContain('build')
    expect(deps).toContain('^build')
  })
})
