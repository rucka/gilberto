import { describe, expect, it } from 'vitest'
import { redirects } from '../../redirects.mjs'
import nextConfig from '../../next.config.mjs'
import { docUrls } from './docs-tree'

describe('legacy URL redirects', () => {
  const urls = docUrls()

  it('moves every old URL permanently', () => {
    const table = Object.fromEntries(redirects.map(r => [r.source, r.destination]))
    expect(table).toMatchObject({
      '/docs/use-cases': '/docs/guides/vault',
      '/docs/use-cases/add-a-topic': '/docs/guides/vault/add-a-topic',
      '/docs/use-cases/capture-a-source': '/docs/guides/capture/capture-a-source',
      '/docs/a-day-with-gilberto': '/docs/tutorials/a-day-with-gilberto',
    })
    expect(redirects.every(r => r.permanent === true)).toBe(true)
  })

  it.each(redirects.map(r => [r.source, r.destination] as const))('%s → %s', (source, dest) => {
    expect(urls.has(dest), `target ${dest}`).toBe(true)
    expect(urls.has(source), `source ${source} must be gone`).toBe(false)
  })

  it('is wired into next.config', async () => {
    expect(await (nextConfig as { redirects: () => Promise<unknown> }).redirects()).toEqual(
      redirects,
    )
  })
})
