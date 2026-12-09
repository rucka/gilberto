import { spawnSync } from 'node:child_process'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { REPO } from './contracts/docs-tree'
import { findDrift, readSources, type Sources } from './docs-staleness-check'

const clean: Sources = {
  skills: ['gilberto-process-act', 'utility-humanize'],
  catalog: '| `gilberto-process-act` | act |\n| `utility-humanize` | polish |',
  guides: ['Run `gilberto-process-act` to send.'],
  commands: ['install', 'status'],
  cliDoc: '## gilberto install\n## gilberto status',
}

describe('findDrift', () => {
  it('is empty when docs match the sources', () => {
    expect(findDrift(clean)).toEqual([])
  })

  it('reports a skill missing from the catalog', () => {
    expect(findDrift({ ...clean, skills: [...clean.skills, 'utility-new'] })).toEqual([
      'skill utility-new missing from reference/skills.mdx',
    ])
  })

  it('does not accept a name that only prefixes a catalogued one', () => {
    const s = { ...clean, skills: ['utility-human'], catalog: '`utility-humanize`' }
    expect(findDrift(s)).toEqual(['skill utility-human missing from reference/skills.mdx'])
  })

  it('reports a shipped process skill with no guide', () => {
    const s = { ...clean, skills: ['gilberto-process-act', 'gilberto-process-new'] }
    s.catalog += '`gilberto-process-new`'
    expect(findDrift(s)).toEqual(['process skill gilberto-process-new has no guide under guides/'])
  })

  it('does not accept a guide that only names a longer skill', () => {
    expect(findDrift({ ...clean, guides: ['`gilberto-process-act-later`'] })).toEqual([
      'process skill gilberto-process-act has no guide under guides/',
    ])
  })

  it('requires a guide only for process skills', () => {
    expect(findDrift({ ...clean, guides: ['`gilberto-process-act`'] })).toEqual([])
  })

  it('reports an undocumented CLI command', () => {
    expect(findDrift({ ...clean, commands: [...clean.commands, 'stat'] })).toEqual([
      'CLI command stat undocumented in reference/cli.mdx',
    ])
    expect(findDrift({ ...clean, commands: [...clean.commands, 'plugin'] })).toEqual([
      'CLI command plugin undocumented in reference/cli.mdx',
    ])
  })

  it('lists every drift at once', () => {
    expect(
      findDrift({ ...clean, skills: ['gilberto-process-x'], commands: ['x'], guides: [] }),
    ).toHaveLength(3)
  })
})

const put = (root: string, rel: string, text = ''): void => {
  mkdirSync(dirname(join(root, rel)), { recursive: true })
  writeFileSync(join(root, rel), text)
}

const fixture = (): string => {
  const root = mkdtempSync(join(tmpdir(), 'docs-staleness-'))
  const docs = 'apps/website/content/docs'
  put(root, 'plugins/core/skills/gilberto-process-act/SKILL.md')
  put(root, 'plugins/core/skills/_lib/x.py')
  put(root, 'plugins/MANIFEST.md')
  put(root, `${docs}/reference/skills.mdx`, '`gilberto-process-act`')
  put(root, `${docs}/guides/act/send.mdx`, 'uses `gilberto-process-act`')
  put(root, 'apps/cli/src/commands/install/metadata.ts')
  put(root, 'apps/cli/src/commands/_shared/x.ts')
  put(root, 'apps/cli/src/commands/index.ts')
  put(root, `${docs}/reference/cli.mdx`, '## gilberto install')
  return root
}

describe('readSources', () => {
  it('reads skill dirs, command dirs and the docs, skipping _private and files', () => {
    const s = readSources(fixture())
    expect(s.skills).toEqual(['gilberto-process-act'])
    expect(s.commands).toEqual(['install'])
    expect(s.guides).toEqual(['uses `gilberto-process-act`'])
  })

  it('finds no drift in this repository', () => {
    expect(findDrift(readSources(REPO))).toEqual([])
  })
})

describe('docs:staleness CLI', () => {
  const run = (root: string) =>
    spawnSync(
      join(__dirname, '..', 'node_modules', '.bin', 'tsx'),
      [join(__dirname, 'docs-staleness-check.ts')],
      {
        env: { ...process.env, DOCS_STALENESS_ROOT: root },
        encoding: 'utf8',
        timeout: 30_000,
      },
    )

  it('exits 0 when in sync', () => {
    const r = run(fixture())
    expect(r.stdout).toContain('PASS')
    expect(r.status).toBe(0)
  }, 30_000)

  it('exits 1 and lists the drift', () => {
    const root = fixture()
    put(root, 'plugins/core/skills/gilberto-process-new/SKILL.md')
    put(root, 'apps/cli/src/commands/status/metadata.ts')
    const r = run(root)
    expect(r.status).toBe(1)
    expect(r.stdout).toContain('skill gilberto-process-new missing from reference/skills.mdx')
    expect(r.stdout).toContain('process skill gilberto-process-new has no guide under guides/')
    expect(r.stdout).toContain('CLI command status undocumented in reference/cli.mdx')
  }, 30_000)
})
