import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'
import { updatePlugin } from './update.js'

import { ownedTempRoot } from '../../test-utils/owned-temp.js'

const PREFS = 'anatomy/preferences.md'
const SEED = '# Preferences\n\n## Format\n\nx\n\n## Tone\n\ny\n'
const UPSTREAM = '## Tone\n\nformal\n\n## Format\n\nshort'

const snapshot = (root: string): string[] =>
  (readdirSync(root, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[])
    .map(e => join(e.parentPath, e.name))
    .map(p => `${p}:${statSync(p).isFile() ? readFileSync(p, 'utf8') : 'dir'}`)
    .sort()

function setup(seed: string) {
  const root = ownedTempRoot('bundled-')
  makePlugin(
    pillarManifest('p', { preferences: './preferences.md' }),
    { ...pillarFiles, 'preferences.md': UPSTREAM },
    root,
    'p',
  )
  const vault = makeVault()
  write(vault, PREFS, seed)
  installPlugin(vault, join(root, 'p'), {
    force: false,
    dryRun: false,
    source: 'p',
    now: () => '2026-01-01',
  })
  const update = () =>
    updatePlugin(vault, 'p', { dryRun: false, bundledRoot: root, now: () => '2026-02-03' })
  return { vault, update }
}

describe('update prefs section order (AC6)', () => {
  it('r1-4 vault headings in reverse order, unedited, upstream unchanged -> up to date, no writes', () => {
    const s = setup(SEED)
    const before = snapshot(s.vault)
    for (let i = 0; i < 2; i++) {
      const r = s.update()
      expect(r.changes).toEqual([])
      expect(r.upToDate).toBe(true)
    }
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('r1-4 vault headings in reverse order, edited block, upstream unchanged -> up to date, no fork', () => {
    const s = setup(SEED)
    write(s.vault, PREFS, readFileSync(join(s.vault, PREFS), 'utf8').replace('formal', 'mine'))
    const before = snapshot(s.vault)
    for (let i = 0; i < 2; i++) {
      const r = s.update()
      expect(r.changes).toEqual([])
      expect(r.upToDate).toBe(true)
    }
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('control: same-order vault headings, unedited -> up to date, no writes', () => {
    const s = setup('# Preferences\n\n## Tone\n\ny\n\n## Format\n\nx\n')
    const before = snapshot(s.vault)
    const r = s.update()
    expect(r.changes).toEqual([])
    expect(r.upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
  })
})
