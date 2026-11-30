import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin, PluginInstallError } from './install.js'
import { readRows } from './registry.js'
import { removePlugin } from './remove.js'
import { disablePlugin, enablePlugin } from './toggle.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'

const PB = 'anatomy/playbooks/surface/daily/p.md'
const TPL = 'anatomy/templates/pulse/habit/a.md'
const PREFS = '# Prefs\n\n## Tone\n\nbe nice\n'
const live = { dryRun: false }

const tree = (root: string): string[] =>
  (readdirSync(root, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[])
    .map(e => join(e.parentPath, e.name))
    .map(p => `${p}:${statSync(p).isFile() ? readFileSync(p, 'utf8') : 'dir'}`)
    .sort()

const setup = (withPrefs = true) => {
  const vault = makeVault()
  write(vault, 'anatomy/preferences.md', PREFS)
  const manifest = pillarManifest('p', withPrefs ? { preferences: './prefs.md' } : {})
  const files = withPrefs
    ? { ...pillarFiles, 'prefs.md': '## Tone\nfun\n\n## New\nx\n' }
    : pillarFiles
  installPlugin(vault, makePlugin(manifest, files), { force: false, dryRun: false })
  return vault
}

describe('disable/enable', () => {
  it('AC4 install merges preferences blocks, remove cuts them', () => {
    const vault = setup()
    const md = readFileSync(join(vault, 'anatomy/preferences.md'), 'utf8')
    expect(md).toContain('<!-- plugin:p -->\nfun\n<!-- /plugin:p -->')
    expect(md).toContain('## New\n\n<!-- plugin:p -->\nx\n<!-- /plugin:p -->')
    removePlugin(vault, 'p', { purge: false, dryRun: false })
    expect(readFileSync(join(vault, 'anatomy/preferences.md'), 'utf8').trim()).toBe(
      '# Prefs\n\n## Tone\n\nbe nice\n\n## New'.trim(),
    )
  })

  it('AC4 install rejects preferences with markers / outside dir', () => {
    const vault = makeVault()
    const bad = makePlugin(pillarManifest('q', { preferences: './p.md' }), {
      ...pillarFiles,
      'p.md': '## A\n<!-- plugin:x -->\n',
    })
    expect(() => installPlugin(vault, bad, { force: false, dryRun: false })).toThrow(/markers/)
    const out = makePlugin(pillarManifest('q', { preferences: '../p.md' }), pillarFiles)
    expect(() => installPlugin(vault, out, { force: false, dryRun: false })).toThrow(
      PluginInstallError,
    )
    expect(readRows(vault)).toEqual([])
  })

  it('AC2 disable stashes files + prefs block, row no', () => {
    const vault = setup()
    const r = disablePlugin(vault, 'p', live)
    expect(r.moves).toContain(PB)
    expect(existsSync(join(vault, PB))).toBe(false)
    expect(readFileSync(join(vault, 'anatomy/.plugins/p', PB), 'utf8')).toBe('PLAYBOOK')
    expect(readFileSync(join(vault, 'anatomy/preferences.md'), 'utf8')).not.toContain('plugin:p')
    expect(readRows(vault)[0]!.enabled).toBe(false)
    expect(existsSync(join(vault, 'anatomy/.plugins/p.json'))).toBe(true)
  })

  it('AC3 enable∘disable round-trip byte-identical incl. user edit', () => {
    const vault = setup()
    write(vault, TPL, 'USER EDIT')
    const before = tree(vault)
    disablePlugin(vault, 'p', live)
    enablePlugin(vault, 'p', live)
    expect(tree(vault)).toEqual(before)
    expect(existsSync(join(vault, 'anatomy/.plugins/p'))).toBe(false)
  })

  it('AC5 disable warns on referencing notes, still proceeds', () => {
    const vault = setup(false)
    write(vault, 'notes/h.md', '---\ntype: pulse-habit\n---\n')
    const r = disablePlugin(vault, 'p', live)
    expect(r.warnings).toEqual(['notes/h.md references a template contributed by p'])
    expect(readRows(vault)[0]!.enabled).toBe(false)
  })

  it('AC6 unknown name', () => {
    const vault = setup()
    const before = tree(vault)
    expect(() => disablePlugin(vault, 'zz', live)).toThrow(/not installed/)
    expect(() => enablePlugin(vault, 'zz', live)).toThrow(/not installed/)
    expect(tree(vault)).toEqual(before)
  })

  it('AC7 already in state: no writes', () => {
    const vault = setup()
    const before = tree(vault)
    expect(enablePlugin(vault, 'p', live).changed).toBe(false)
    disablePlugin(vault, 'p', live)
    const mid = tree(vault)
    expect(disablePlugin(vault, 'p', live).changed).toBe(false)
    expect(tree(vault)).toEqual(mid)
    enablePlugin(vault, 'p', live)
    expect(tree(vault)).toEqual(before)
  })

  it('AC8 dry-run: plan + warnings, no writes', () => {
    const vault = setup()
    const before = tree(vault)
    const r = disablePlugin(vault, 'p', { dryRun: true })
    expect(r.changed && r.dryRun && r.moves.includes(PB)).toBe(true)
    expect(tree(vault)).toEqual(before)
    disablePlugin(vault, 'p', live)
    const mid = tree(vault)
    expect(enablePlugin(vault, 'p', { dryRun: true }).moves).toContain(PB)
    expect(tree(vault)).toEqual(mid)
  })

  it('failure injection: vault unchanged (disable + enable)', () => {
    const vault = setup()
    const before = tree(vault)
    const boom = {
      dryRun: false,
      onMove: (i: number) => {
        if (i === 1) throw new Error('boom')
      },
    }
    expect(() => disablePlugin(vault, 'p', boom)).toThrow('boom')
    expect(tree(vault)).toEqual(before)
    disablePlugin(vault, 'p', live)
    const mid = tree(vault)
    expect(() => enablePlugin(vault, 'p', boom)).toThrow('boom')
    expect(tree(vault)).toEqual(mid)
  })

  it('edge: enable refused when target exists; recorded file missing skipped; markers edited away', () => {
    const vault = setup()
    disablePlugin(vault, 'p', live)
    write(vault, PB, 'FOREIGN')
    const mid = tree(vault)
    expect(() => enablePlugin(vault, 'p', live)).toThrow(new RegExp(PB))
    expect(tree(vault)).toEqual(mid)

    const v2 = setup()
    write(v2, 'anatomy/preferences.md', PREFS)
    require_rm(v2, TPL)
    const r = disablePlugin(v2, 'p', live)
    expect(r.warnings.some(w => w.includes('markers missing'))).toBe(true)
    expect(r.warnings.some(w => w.includes(`missing, skipped: ${TPL}`))).toBe(true)
    expect(readRows(v2)[0]!.enabled).toBe(false)
  })

  it('install --force on disabled refused; remove on disabled deletes stash + row', () => {
    const vault = setup()
    disablePlugin(vault, 'p', live)
    const dir = makePlugin(pillarManifest('p'), pillarFiles)
    expect(() => installPlugin(vault, dir, { force: true, dryRun: false })).toThrow(
      /disabled, enable or remove first/,
    )
    removePlugin(vault, 'p', { purge: false, dryRun: false })
    expect(existsSync(join(vault, 'anatomy/.plugins/p'))).toBe(false)
    expect(readRows(vault)).toEqual([])
    expect(readFileSync(join(vault, 'anatomy/preferences.md'), 'utf8')).not.toContain('plugin:p')
  })
})

import { rmSync } from 'node:fs'
function require_rm(vault: string, rel: string): void {
  rmSync(join(vault, rel))
}
