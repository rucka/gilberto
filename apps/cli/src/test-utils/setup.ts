import { afterAll } from 'vitest'
import { fixtures } from './owned-temp.js'

afterAll(async () => {
  const retained = await fixtures.dispose()
  if (retained.length) console.warn(`Retained test fixture evidence: ${retained.join(', ')}`)
})
