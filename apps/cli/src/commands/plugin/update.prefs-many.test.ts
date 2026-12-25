import { readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'
import { updatePlugin } from './update.js'

import { ownedTempRoot } from '../../test-utils/owned-temp.js'

const PREFS = 'anatomy/preferences.md'
const names = (n: number): string[] => Array.from({ length: n }, (_, i) => `S${i}`)
const upstream = (n: number, tweak = ''): string =>
  names(n)
    .map(s => `## ${s}\n\nbody-${s}${s === 'S3' ? tweak : ''}`)
    .join('\n\n')
const vaultSeed = (n: number): string =>
  `# Preferences\n\n${names(n)
    .map(s => `## ${s}\n\nv-${s}`)
    .join('\n\n')}\n`

const snapshot = (root: string): string[] =>
  (readdirSync(root, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[])
    .map(e => join(e.parentPath, e.name))
    .map(p => `${p}:${statSync(p).isFile() ? readFileSync(p, 'utf8') : 'dir'}`)
    .sort()

function setup(n: number) {
  const root = ownedTempRoot('bundled-')
  const publish = (tweak: string) =>
    makePlugin(
      pillarManifest('p', { preferences: './preferences.md' }),
      { ...pillarFiles, 'preferences.md': upstream(n, tweak) },
      root,
      'p',
    )
  publish('')
  const vault = makeVault()
  write(vault, PREFS, vaultSeed(n))
  installPlugin(vault, join(root, 'p'), {
    force: false,
    dryRun: false,
    source: 'p',
    now: () => '2026-01-01',
  })
  const update = () =>
    updatePlugin(vault, 'p', { dryRun: false, bundledRoot: root, now: () => '2026-02-03' })
  return { vault, update, publish }
}

const blockRe = (body: string) => new RegExp(`\\n?<!-- plugin:p -->\\n${body}\\n<!-- /plugin:p -->`)

function mutate(vault: string, body: string, to: string | undefined): void {
  const cur = readFileSync(join(vault, PREFS), 'utf8')
  expect(blockRe(body).test(cur)).toBe(true)
  const repl = to === undefined ? '' : `\n<!-- plugin:p -->\n${to}\n<!-- /plugin:p -->`
  write(vault, PREFS, cur.replace(blockRe(body), repl))
}

function quiet(n: number, body: string, to: string | undefined): void {
  const s = setup(n)
  mutate(s.vault, body, to)
  const before = snapshot(s.vault)
  for (let i = 0; i < 2; i++) {
    const r = s.update()
    expect(r.changes).toEqual([])
    expect(r.upToDate).toBe(true)
  }
  expect(snapshot(s.vault)).toEqual(before)
}

describe('update prefs with many sections, upstream unchanged (AC6)', () => {
  it('r2-5 7 sections, user deletes the S1 block -> up to date, no fork, no writes', () => {
    quiet(7, 'body-S1', undefined)
  })

  it('r3-6 7 sections, user edits the S1 block body -> up to date, no fork, no writes', () => {
    quiet(7, 'body-S1', 'mine')
  })

  it('r2-5 12 sections, user deletes the S1 block -> up to date, no fork, no writes', () => {
    quiet(12, 'body-S1', undefined)
  })

  it('control: 6 sections, user deletes the S1 block -> up to date, no writes', () => {
    quiet(6, 'body-S1', undefined)
  })

  it('control: 7 sections untouched -> up to date, no writes', () => {
    const s = setup(7)
    const before = snapshot(s.vault)
    const r = s.update()
    expect(r.changes).toEqual([])
    expect(r.upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('control: 7 sections, user edits S1 and upstream changes S3 -> still forks', () => {
    const s = setup(7)
    mutate(s.vault, 'body-S1', 'mine')
    s.publish('-v2')
    const r = s.update()
    expect(r.upToDate).toBe(false)
    expect(r.changes).toEqual([{ kind: 'forked', path: PREFS }])
  })
})
