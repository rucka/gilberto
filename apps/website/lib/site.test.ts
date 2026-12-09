import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { afterEach, describe, it, expect, vi } from 'vitest'

const load = async (env: string | undefined) => {
  vi.resetModules()
  vi.stubEnv('NEXT_PUBLIC_SITE_URL', env)
  return (await import('./site')).SITE_URL
}

describe('SITE_URL', () => {
  afterEach(() => vi.unstubAllEnvs())

  it('default matches the deploy script placeholder host', async () => {
    const sh = readFileSync(
      join(process.cwd(), '../../scripts/workflows/deploy-website.sh'),
      'utf8',
    )
    const host = /Production URL: (https:\/\/[^\s]+)/.exec(sh)?.[1]
    expect(await load(undefined)).toBe(host)
  })

  it('empty NEXT_PUBLIC_SITE_URL falls back to default', async () => {
    expect(await load('')).toBe(await load(undefined))
    expect(await load('')).toMatch(/^https:\/\//)
  })

  it('honours NEXT_PUBLIC_SITE_URL override', async () => {
    expect(await load('https://example.org')).toBe('https://example.org')
  })
})
