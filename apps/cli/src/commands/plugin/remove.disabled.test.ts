import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { readRows } from './registry.js'
import { removePlugin } from './remove.js'
import { disablePlugin } from './toggle.js'
import { makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'

const TPL = 'anatomy/templates/pulse/habit/a.md'
const STASH = 'anatomy/.plugins/p'

const setup = () => {
  const vault = makeVault()
  installPlugin(vault, makePlugin(pillarManifest('p'), pillarFiles), {
    force: false,
    dryRun: false,
  })
  return vault
}

describe('remove on a disabled plugin', () => {
  it('W1 purge keeps a user file at a recorded path; stash + row gone', () => {
    const vault = setup()
    disablePlugin(vault, 'p', { dryRun: false })
    write(vault, TPL, 'USER')
    removePlugin(vault, 'p', { purge: true, dryRun: false })
    expect(readFileSync(join(vault, TPL), 'utf8')).toBe('USER')
    expect(existsSync(join(vault, STASH))).toBe(false)
    expect(readRows(vault).find(r => r.name === 'p')).toBeUndefined()
  })

  it('W2 plain remove keeps a user file whose bytes equal the recorded hash', () => {
    const vault = setup()
    disablePlugin(vault, 'p', { dryRun: false })
    write(vault, TPL, 'A')
    const r = removePlugin(vault, 'p', { purge: false, dryRun: false })
    expect(r.removed).not.toContain(TPL)
    expect(readFileSync(join(vault, TPL), 'utf8')).toBe('A')
    expect(existsSync(join(vault, STASH))).toBe(false)
    expect(readRows(vault).find(r => r.name === 'p')).toBeUndefined()
  })

  it('W3 dry-run purge does not preview deleting a user file; file intact', () => {
    const vault = setup()
    disablePlugin(vault, 'p', { dryRun: false })
    write(vault, TPL, 'USER')
    const r = removePlugin(vault, 'p', { purge: true, dryRun: true })
    expect(r.removed).not.toContain(TPL)
    expect(readFileSync(join(vault, TPL), 'utf8')).toBe('USER')
  })

  it('C1 control: enabled plugin purge still removes vault files', () => {
    const vault = setup()
    removePlugin(vault, 'p', { purge: true, dryRun: false })
    expect(existsSync(join(vault, TPL))).toBe(false)
    expect(readRows(vault).find(r => r.name === 'p')).toBeUndefined()
  })
})
