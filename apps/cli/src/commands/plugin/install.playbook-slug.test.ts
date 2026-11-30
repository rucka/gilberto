import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin, PluginInstallError } from './install.js'
import { makePlugin, makeVault, pillarManifest } from './testkit.js'

const opts = { force: false, dryRun: false, now: () => '2026-01-02' }

const snapshot = (root: string): string[] =>
  (readdirSync(root, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[])
    .map(e => join(e.parentPath, e.name))
    .map(p => `${p}:${statSync(p).isFile() ? readFileSync(p, 'utf8') : 'dir'}`)
    .sort()

const plugin = (key: string) =>
  makePlugin(pillarManifest('p', { playbooks: { [key]: './p.md' }, templates: [] }), {
    'p.md': 'PB',
  })

function refused(key: string): void {
  const vault = makeVault()
  const before = snapshot(vault)
  let msg = ''
  try {
    installPlugin(vault, plugin(key), opts)
  } catch (e) {
    expect(e).toBeInstanceOf(PluginInstallError)
    msg = (e as Error).message
  }
  expect(msg).toMatch(/invalid playbook key/)
  expect(snapshot(vault)).toEqual(before)
}

describe('r0-2 playbook event segment follows the resolver slug rule', () => {
  it('W-r0-2a uppercase + underscore event refused', () => refused('surface/Morning_Briefing'))
  it('W-r0-2b underscore event refused', () => refused('surface/morning_briefing'))
  it('W-r0-2c dotted event refused', () => refused('surface/morning.briefing'))
  it('W-r0-2d event longer than 64 chars refused', () => refused(`surface/${'a'.repeat(65)}`))

  it('W-r0-2e uppercase-only event refused', () => refused('surface/Morning'))

  it('C-r0-2a lowercase hyphen slug installs', () => {
    const vault = makeVault()
    installPlugin(vault, plugin('surface/morning-briefing'), opts)
    expect(existsSync(join(vault, 'anatomy/playbooks/surface/morning-briefing/p.md'))).toBe(true)
  })

  it('C-r0-2b 64-char slug (boundary) installs', () => {
    const vault = makeVault()
    const ev = 'a'.repeat(64)
    installPlugin(vault, plugin(`surface/${ev}`), opts)
    expect(existsSync(join(vault, `anatomy/playbooks/surface/${ev}/p.md`))).toBe(true)
  })
})
