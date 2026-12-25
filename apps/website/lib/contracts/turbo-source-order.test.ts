import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { REPO } from './docs-tree'

const turbo = JSON.parse(readFileSync(join(REPO, 'turbo.json'), 'utf8')) as {
  tasks: Record<string, { dependsOn?: string[]; inputs?: string[] }>
}

// `next build` (fumadocs-mdx) rewrites .source/ while a parallel `ts:check` (also fumadocs-mdx
// + tsc) reads it: the website's ts:check must run after its own build (ported from pair #568).
describe('turbo: website ts:check is ordered after the build that regenerates .source', () => {
  it('@gilberto/website#ts:check dependsOn build and keeps ^build', () => {
    const deps = turbo.tasks['@gilberto/website#ts:check']?.dependsOn ?? []
    expect(deps).toContain('build')
    expect(deps).toContain('^build')
  })
})

it('keys website test results on the repository sources read by the docs contracts', () => {
  expect(turbo.tasks['@gilberto/website#test']?.inputs).toEqual(
    expect.arrayContaining([
      '$TURBO_DEFAULT$',
      '$TURBO_ROOT$/plugins/**',
      '$TURBO_ROOT$/apps/cli/src/**',
      '$TURBO_ROOT$/apps/cli/turbo.json',
      '$TURBO_ROOT$/scripts/test-utils/**',
    ]),
  )
})

it('waits for website source generation to finish before starting tests', () => {
  expect(turbo.tasks['@gilberto/website#test']?.dependsOn).toContain('ts:check')
})

it('keys CLI test results on the shared fixture helper', () => {
  const cliTurbo = JSON.parse(
    readFileSync(join(REPO, 'apps/cli/turbo.json'), 'utf8'),
  ) as typeof turbo
  expect(cliTurbo.tasks.test?.inputs).toEqual(
    expect.arrayContaining(['$TURBO_DEFAULT$', '$TURBO_ROOT$/scripts/test-utils/**']),
  )
})

it('keys both type checks on the shared fixture helper', () => {
  const cliTurbo = JSON.parse(
    readFileSync(join(REPO, 'apps/cli/turbo.json'), 'utf8'),
  ) as typeof turbo
  for (const inputs of [
    cliTurbo.tasks['ts:check']?.inputs,
    turbo.tasks['@gilberto/website#ts:check']?.inputs,
  ]) {
    expect(inputs).toEqual(
      expect.arrayContaining(['$TURBO_DEFAULT$', '$TURBO_ROOT$/scripts/test-utils/**']),
    )
  }
})
