import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { validateManifest } from './manifest.js'
import { addRow, readRows, registryPath, setEnabled } from './registry.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest } from './testkit.js'

const opts = { force: false, dryRun: false, now: () => '2026-01-02' }
const skillFiles = { 'skills/a/SKILL.md': 'A', 'skills/b/SKILL.md': 'B' }
const withRoutes = (routes: Record<string, string>, extra: Record<string, unknown> = {}) =>
  makePlugin(
    { ...pillarManifest('p', { routes, skills: ['./skills/a', './skills/b'], ...extra }) },
    { ...pillarFiles, ...skillFiles },
  )
const errors = (dir: string): string[] => {
  const r = validateManifest(dir)
  return r.ok ? [] : r.errors
}
const file = (v: string) => readFileSync(registryPath(v), 'utf8')

describe('manifest routes (AC1-2)', () => {
  it('accepts declared skills for next|surface|reflect', () => {
    expect(errors(withRoutes({ next: 'a', surface: 'b', reflect: 'a' }))).toEqual([])
  })
  it('accepts skill declared via top-level skills', () => {
    const dir = makePlugin(
      {
        name: 'p',
        description: 'd',
        skills: ['./skills/a'],
        gilberto: { kind: 'pillar', pillar: 'x', routes: { next: 'a' } },
      },
      skillFiles,
    )
    expect(errors(dir)).toEqual([])
  })
  it.each([
    ['unknown process', { health: 'a' }, 'health'],
    ['uppercase', { next: 'A' }, 'next'],
    ['slash', { next: 'skills/a' }, 'next'],
    ['dotdot', { next: '..' }, 'next'],
    ['undeclared', { next: 'zzz' }, 'next'],
  ])('rejects %s', (_n, routes, key) => {
    expect(errors(withRoutes(routes))).toEqual([
      expect.stringContaining(`invalid route: "${key}" (`),
    ])
  })
  it.each([
    ['Brief', 'Brief'],
    ['under_score', 'under_score'],
  ])('rejects declared non-slug skill %s with the slug reason', (dirName, skill) => {
    const dir = makePlugin(
      {
        ...pillarManifest('p', { routes: { surface: skill }, skills: [`./skills/${dirName}`] }),
      },
      { ...pillarFiles, [`skills/${dirName}/SKILL.md`]: 'X' },
    )
    expect(errors(dir)).toEqual([`invalid route: "surface" (skill "${skill}" is not a slug)`])
  })
  it('rejects routes on non-pillar', () => {
    const dir = makePlugin(
      { name: 'c', description: 'd', gilberto: { kind: 'connector', routes: { next: 'a' } } },
      {},
    )
    expect(errors(dir)).toContain('pillar mismatch: routes require kind "pillar"')
  })
})

describe('install routes cell (AC3)', () => {
  it('writes sorted routes; none -> empty cell; --force refreshes', () => {
    const vault = makeVault()
    installPlugin(vault, withRoutes({ surface: 'b', next: 'a' }), opts)
    expect(file(vault)).toContain('| p | 1.2.3 | 2026-01-02 | yes | next=a, surface=b |\n')
    installPlugin(vault, withRoutes({ reflect: 'b' }), { ...opts, force: true })
    expect(file(vault)).toContain('| p | 1.2.3 | 2026-01-02 | yes | reflect=b |')
    expect(file(vault)).not.toContain('next=a')
    const v2 = makeVault()
    installPlugin(v2, withRoutes({}), opts)
    expect(file(v2)).toContain('| p | 1.2.3 | 2026-01-02 | yes |  |\n')
    expect(readRows(v2)[0]!.routes).toEqual({})
  })
})

describe('registry routes (AC5-6)', () => {
  it('toggle preserves routes', () => {
    const vault = makeVault()
    addRow(vault, { name: 'p', version: '1', installed: 'd', routes: { next: 'a' } })
    setEnabled(vault, 'p', false)
    expect(readRows(vault)[0]).toMatchObject({ enabled: false, routes: { next: 'a' } })
    setEnabled(vault, 'p', true)
    expect(file(vault)).toContain('| p | 1 | d | yes | next=a |')
  })
  it('legacy 3-col upgrades to 5, rest byte-exact', () => {
    const legacy =
      '# T\n\n| Plugin | Version | Installed |\n| ------ | ------- | --------- |\n| a | 1 | d |\n\ntail\n'
    const vault = makeVault(legacy)
    expect(readRows(vault)).toEqual([
      { name: 'a', version: '1', installed: 'd', enabled: true, routes: {} },
    ])
    addRow(vault, { name: 'b', version: '2', installed: 'e', routes: { next: 'x' } })
    expect(file(vault)).toBe(
      '# T\n\n| Plugin | Version | Installed | Enabled | Routes |\n| ------ | ------- | --------- | ------- | ------ |\n| a | 1 | d | yes |  |\n| b | 2 | e | yes | next=x |\n\ntail\n',
    )
  })
  it('legacy 4-col upgrades to 5', () => {
    const legacy =
      '| Plugin | Version | Installed | Enabled |\n| ------ | ------- | --------- | ------- |\n| a | 1 | d | no |\n'
    const vault = makeVault(legacy)
    expect(readRows(vault)[0]).toMatchObject({ enabled: false, routes: {} })
    setEnabled(vault, 'a', true)
    expect(file(vault)).toBe(
      '| Plugin | Version | Installed | Enabled | Routes |\n| ------ | ------- | --------- | ------- | ------ |\n| a | 1 | d | yes |  |\n',
    )
  })
})
