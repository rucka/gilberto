import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  renameSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { OwnedTempFixtures } from '../../../../scripts/test-utils/owned-temp.mjs'

let base: string
beforeEach(() => {
  base = mkdtempSync(join(tmpdir(), 'owned-temp-contract-'))
})
afterEach(() => rmSync(base, { recursive: true, force: true }))

const sentinel = (root: string): string => {
  writeFileSync(join(root, 'sentinel'), 'untouched')
  return join(root, 'sentinel')
}

describe('fixture ownership', () => {
  it('releases resources before exact disposal; ignores missing roots and does not follow links', async () => {
    const owner = new OwnedTempFixtures()
    const root = owner.create('same-', base)
    const absent = owner.create('same-', base)
    const foreign = mkdtempSync(join(base, 'same-'))
    const file = sentinel(foreign)
    symlinkSync(foreign, join(root, 'foreign'), 'dir')
    rmSync(absent, { recursive: true })
    const released: boolean[] = []
    owner.releaseBeforeRemoval(root, () => {
      released.push(existsSync(root))
    })
    expect(() => owner.retain(foreign)).toThrow('Not an owned fixture')
    expect(await owner.dispose()).toEqual([])
    expect(released).toEqual([true])
    expect(existsSync(root)).toBe(false)
    expect(readFileSync(file, 'utf8')).toBe('untouched')
  })

  it('preserves explicitly retained nested evidence and concurrently owned roots', async () => {
    const first = new OwnedTempFixtures()
    const second = new OwnedTempFixtures()
    const parent = first.create('same-', base)
    const kept = first.create('evidence-', parent)
    const file = sentinel(kept)
    first.retain(kept)
    const peer = second.create('same-', base)
    const peerFile = sentinel(peer)
    const clean = first.create('same-', base)
    expect(await first.dispose()).toEqual(expect.arrayContaining([kept, parent]))
    expect(existsSync(clean)).toBe(false)
    expect(readFileSync(file, 'utf8')).toBe('untouched')
    expect(readFileSync(peerFile, 'utf8')).toBe('untouched')
    expect(await second.dispose()).toEqual([])
    expect(existsSync(peer)).toBe(false)
  })

  it('reports replaced roots and failed releases without removing them or stopping independent cleanup', async () => {
    const owner = new OwnedTempFixtures()
    const replaced = owner.create('same-', base)
    renameSync(replaced, `${replaced}.original`)
    mkdirSync(replaced)
    const replacementFile = sentinel(replaced)
    const active = owner.create('same-', base)
    const activeFile = sentinel(active)
    owner.releaseBeforeRemoval(active, () => {
      throw new Error('resource still active')
    })
    const clean = owner.create('same-', base)
    await expect(owner.dispose()).rejects.toMatchObject({
      errors: expect.arrayContaining([
        expect.objectContaining({ message: 'resource still active' }),
        expect.objectContaining({ message: expect.stringContaining('Fixture identity changed') }),
      ]),
    })
    expect(existsSync(clean)).toBe(false)
    expect(readFileSync(replacementFile, 'utf8')).toBe('untouched')
    expect(readFileSync(activeFile, 'utf8')).toBe('untouched')
  })

  it('continues after a removal error and preserves shared resources on failed release', async () => {
    let blocked = ''
    const owner = new OwnedTempFixtures((path, options) => {
      if (path === blocked) throw new Error('simulated rm failure')
      rmSync(path, options)
    })
    const clean = owner.create('same-', base)
    blocked = owner.create('same-', base)
    await expect(owner.dispose()).rejects.toMatchObject({
      errors: [expect.objectContaining({ message: 'simulated rm failure' })],
    })
    expect(existsSync(blocked)).toBe(true)
    expect(existsSync(clean)).toBe(false)
    const shared = new OwnedTempFixtures()
    const held = shared.create('same-', base)
    shared.releaseBeforeAllRemoval(() => {
      throw new Error('shared process still active')
    })
    await expect(shared.dispose()).rejects.toThrow(held)
    expect(existsSync(held)).toBe(true)
  })
})
