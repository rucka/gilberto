import { existsSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'
import { updatePlugin } from './update.js'

import { ownedTempRoot } from '../../test-utils/owned-temp.js'

const PB = 'anatomy/playbooks/surface/daily/p.md'
const PREFS = 'anatomy/preferences.md'
const UP = 'anatomy/.plugins/p.upstream'
const PREFS1 = '## Tone\n\nformal'
const v2 = { ...pillarManifest('p', {}), version: '2.0.0' }
const v2p = { ...pillarManifest('p', { preferences: './preferences.md' }), version: '2.0.0' }

const snapshot = (root: string): string[] =>
  (readdirSync(root, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[])
    .map(e => join(e.parentPath, e.name))
    .map(p => `${p}:${statSync(p).isFile() ? readFileSync(p, 'utf8') : 'dir'}`)
    .sort()

const read = (vault: string, rel: string): string => readFileSync(join(vault, rel), 'utf8')

function setup(extra: Record<string, unknown> = {}, files: Record<string, string> = pillarFiles) {
  const root = ownedTempRoot('bundled-')
  const publish = (m: Record<string, unknown>, f: Record<string, string>): void => {
    rmSync(join(root, 'p'), { recursive: true, force: true })
    makePlugin(m, f, root, 'p')
  }
  publish(pillarManifest('p', extra), files)
  const vault = makeVault()
  installPlugin(vault, join(root, 'p'), {
    force: false,
    dryRun: false,
    source: 'p',
    now: () => '2026-01-01',
  })
  const update = () =>
    updatePlugin(vault, 'p', { dryRun: false, bundledRoot: root, now: () => '2026-02-03' })
  return { vault, publish, update }
}

const prefsSetup = () =>
  setup({ preferences: './preferences.md' }, { ...pillarFiles, 'preferences.md': PREFS1 })

describe('update fork stability (AC6)', () => {
  it('r0-1 edited prefs block, upstream unchanged -> up to date, no writes', () => {
    const s = prefsSetup()
    write(s.vault, PREFS, read(s.vault, PREFS).replace('formal', 'mine'))
    const before = snapshot(s.vault)
    const r = s.update()
    expect(r.changes).toEqual([])
    expect(r.upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('r0-1 edited prefs block, upstream unchanged, repeated runs stay quiet', () => {
    const s = prefsSetup()
    write(s.vault, PREFS, read(s.vault, PREFS).replace('formal', 'mine'))
    const before = snapshot(s.vault)
    expect(s.update().upToDate).toBe(true)
    expect(s.update().upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('r0-2 forked file, upstream unchanged on rerun -> up to date, .upstream kept', () => {
    const s = setup()
    write(s.vault, PB, 'MINE')
    s.publish(v2, { ...pillarFiles, 'playbooks/daily.md': 'NEW' })
    expect(s.update().changes).toEqual([{ kind: 'forked', path: PB }])
    const before = snapshot(s.vault)
    const r = s.update()
    expect(r.changes).toEqual([])
    expect(r.upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
    expect(read(s.vault, `${UP}/playbooks/surface/daily/p.md`)).toBe('NEW')
  })

  it('r0-2 forked prefs, upstream unchanged on rerun -> up to date, .upstream kept', () => {
    const s = prefsSetup()
    write(s.vault, PREFS, read(s.vault, PREFS).replace('formal', 'mine'))
    s.publish(v2p, { ...pillarFiles, 'preferences.md': '## Tone\n\ncasual' })
    expect(s.update().changes).toEqual([{ kind: 'forked', path: PREFS }])
    const before = snapshot(s.vault)
    const r = s.update()
    expect(r.upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
    expect(read(s.vault, `${UP}/preferences.md`)).toContain('casual')
  })

  it('control: forked file, upstream changes again -> forks anew with the new copy', () => {
    const s = setup()
    write(s.vault, PB, 'MINE')
    s.publish(v2, { ...pillarFiles, 'playbooks/daily.md': 'NEW' })
    s.update()
    s.publish({ ...v2, version: '3.0.0' }, { ...pillarFiles, 'playbooks/daily.md': 'NEWER' })
    const r = s.update()
    expect(r.changes).toEqual([{ kind: 'forked', path: PB }])
    expect(read(s.vault, PB)).toBe('MINE')
    expect(read(s.vault, `${UP}/playbooks/surface/daily/p.md`)).toBe('NEWER')
    expect(existsSync(join(s.vault, UP))).toBe(true)
  })
})
