import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'
import { updatePlugin } from './update.js'

import { ownedTempRoot } from '../../test-utils/owned-temp.js'

const PREFS = 'anatomy/preferences.md'
const SAME = '# Preferences\n\n## Tone\n\ny\n\n## Format\n\nx\n'
const REVERSED = '# Preferences\n\n## Format\n\nx\n\n## Tone\n\ny\n'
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

function deleteBlock(vault: string, body: string): void {
  const cur = readFileSync(join(vault, PREFS), 'utf8')
  const block = new RegExp(`\\n?<!-- plugin:p -->\\n${body}\\n<!-- /plugin:p -->`)
  expect(block.test(cur)).toBe(true)
  write(vault, PREFS, cur.replace(block, ''))
}

function quietAfterDelete(seed: string, body: string): void {
  const s = setup(seed)
  deleteBlock(s.vault, body)
  const before = snapshot(s.vault)
  for (let i = 0; i < 2; i++) {
    const r = s.update()
    expect(r.changes).toEqual([])
    expect(r.upToDate).toBe(true)
  }
  expect(snapshot(s.vault)).toEqual(before)
}

describe('update prefs deleted plugin block, upstream unchanged (AC6)', () => {
  it('r2-5 same-order vault, user deletes the short block -> up to date, no fork, no writes', () => {
    quietAfterDelete(SAME, 'short')
  })

  it('r2-5 reversed vault, user deletes the formal block -> up to date, no fork, no writes', () => {
    quietAfterDelete(REVERSED, 'formal')
  })

  it('control: same-order vault, user deletes the formal block -> up to date, no writes', () => {
    quietAfterDelete(SAME, 'formal')
  })

  it('control: reversed vault, user deletes the short block -> up to date, no writes', () => {
    quietAfterDelete(REVERSED, 'short')
  })
})
