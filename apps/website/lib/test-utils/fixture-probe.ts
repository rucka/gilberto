import { existsSync } from 'node:fs'
import { beforeEach, expect, it } from 'vitest'
import { fixture } from './docs-fixture'

const mode = process.env['GILBERTO_FIXTURE_PROBE_MODE']
beforeEach(() => {
  if (mode === 'setup-failure') {
    fixture()
    throw new Error('intentional docs setup failure')
  }
})
it('uses the actual staleness fixture', () => {
  expect(existsSync(fixture())).toBe(true)
  if (mode === 'assertion-failure') expect('original docs assertion failure').toBe('expected')
})
