import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { registryPath, setEnabled } from './registry.js'
import { makeVault } from './testkit.js'

const HEAD =
  '| Plugin | Version | Installed | Enabled | Routes |\n| ------ | ------- | --------- | ------- | ------ |\n'

describe('toggle keeps the raw routes cell verbatim (AC5/AC7)', () => {
  it.each([
    ['duplicate process', 'next=a, next=b'],
    ['garbage', 'garbage'],
  ])('%s', (_n, cell) => {
    const vault = makeVault(`${HEAD}| p | 1 | d | yes | ${cell} |\n`)
    setEnabled(vault, 'p', false)
    setEnabled(vault, 'p', true)
    expect(readFileSync(registryPath(vault), 'utf8')).toBe(`${HEAD}| p | 1 | d | yes | ${cell} |\n`)
  })
})
