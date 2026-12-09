import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, it, expect } from 'vitest'
import { SITE_URL } from './site'

describe('SITE_URL', () => {
  it('matches the deploy script placeholder host', () => {
    const sh = readFileSync(
      join(process.cwd(), '../../scripts/workflows/deploy-website.sh'),
      'utf8',
    )
    const host = /Production URL: (https:\/\/[^\s]+)/.exec(sh)?.[1]
    expect(SITE_URL).toBe(host)
  })
})
