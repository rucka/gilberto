import { existsSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { beforeEach, expect, it } from 'vitest'
import { tmpRoot } from '../commands/install/wizard/test-utils/index.js'
import { makePlugin, makeVault } from '../commands/plugin/testkit.js'

const mode = process.env['GILBERTO_FIXTURE_PROBE_MODE']
beforeEach(async () => {
  if (mode === 'setup-failure') {
    await tmpRoot()
    makeVault()
    throw new Error('intentional fixture setup failure')
  }
})

it('uses the actual fixture allocators', async () => {
  const wizard = await tmpRoot()
  const vault = makeVault()
  const plugin = makePlugin({ name: 'synthetic' })
  expect([wizard, vault, plugin].every(existsSync)).toBe(true)
  const borrowed = process.env['GILBERTO_FIXTURE_PROBE_BORROWED']
  if (borrowed) makePlugin({ name: 'borrowed' }, {}, borrowed, 'plugin')
  if (mode === 'assertion-failure') expect('original assertion failure').toBe('expected')
  if (mode !== 'overlap') return
  const control = process.env['GILBERTO_FIXTURE_PROBE_CONTROL']!
  const label = process.env['GILBERTO_FIXTURE_PROBE_LABEL']!
  writeFileSync(join(control, label), wizard)
  const signal = join(control, label === 'A' ? 'B' : 'A-exited')
  for (let attempt = 0; !existsSync(signal) && attempt < 400; attempt++) {
    await new Promise(resolve => setTimeout(resolve, 25))
  }
  expect(existsSync(signal)).toBe(true)
  expect([wizard, vault, plugin].every(existsSync)).toBe(true)
}, 15000)
