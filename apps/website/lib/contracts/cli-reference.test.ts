import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, REPO } from './docs-tree'

const COMMANDS = join(REPO, 'apps', 'cli', 'src', 'commands')
const cli = readFileSync(join(DOCS, 'reference', 'cli.mdx'), 'utf8')

const metadataFiles = readdirSync(COMMANDS)
  .filter(d => !d.startsWith('_') && !d.includes('.'))
  .map(d => [d, readFileSync(join(COMMANDS, d, 'metadata.ts'), 'utf8')] as const)

const flagsOf = (src: string): string[] =>
  [...src.matchAll(/flags: '([^']+)'/g)].flatMap(m =>
    (m[1] ?? '').split(/,\s*/).map(f => f.trim().split(' ')[0] ?? ''),
  )

const subcommands = (src: string): string[] =>
  [...src.matchAll(/\{ name: '([a-z-]+)'/g)].map(m => m[1] ?? '')

describe('CLI reference parity', () => {
  it('finds every registered command', () => {
    expect(metadataFiles.map(([d]) => d).sort()).toEqual(['install', 'plugin', 'status', 'update'])
  })

  it.each(metadataFiles)('documents command %s, its options and subcommands', (name, src) => {
    expect(cli, name).toContain(`gilberto ${name}`)
    for (const f of flagsOf(src)) expect(cli, `${name} ${f}`).toContain(`\`${f}`)
    for (const s of subcommands(src)) expect(cli, `${name} ${s}`).toContain(`\`${s}\``)
  })

  it('documents every install exit code', () => {
    const src = metadataFiles.find(([d]) => d === 'install')?.[1] ?? ''
    const codes = /exit codes: ([^']+)'/.exec(src)?.[1] ?? ''
    const nums = [...codes.matchAll(/(\d+) /g)].map(m => m[1] ?? '')
    expect(nums.length).toBeGreaterThan(5)
    for (const n of nums) expect(cli, `exit ${n}`).toMatch(new RegExp(`\\| \`?${n}\`? \\|`))
  })

  it('documents the global options', () => {
    const src = readFileSync(join(REPO, 'apps', 'cli', 'src', 'cli.ts'), 'utf8')
    for (const f of [...src.matchAll(/\.(?:option|addOption)\(\s*(?:new Option\()?'([^']+)'/g)])
      for (const flag of (f[1] ?? '').split(/,\s*/).map(x => x.trim().split(' ')[0] ?? ''))
        expect(cli, flag).toContain(`\`${flag}`)
  })
})
