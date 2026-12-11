import { describe, expect, it } from 'vitest'
import { redirects } from '../../redirects.mjs'
import nextConfig from '../../next.config.mjs'
import { renderRedirects } from '../../scripts/redirects-file.mjs'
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
      '/docs/concepts/philosophy': '/docs/concepts',
    })
    expect(redirects.every(r => r.permanent === true)).toBe(true)
  })

  it.each(redirects.map(r => [r.source, r.destination] as const))('%s → %s', (source, dest) => {
    expect(urls.has(dest), `target ${dest}`).toBe(true)
    expect(urls.has(source), `source ${source} must be gone`).toBe(false)
  })
})

describe('_redirects generation (static export)', () => {
  const lines = renderRedirects(redirects).trimEnd().split('\n')

  it('Next no longer configures redirects and exports statically', () => {
    expect(nextConfig).not.toHaveProperty('redirects')
    expect(nextConfig).toMatchObject({ output: 'export' })
  })

  it('emits one line per entry, in order, with its status', () => {
    expect(lines).toEqual(
      redirects.map(r => `${r.source} ${r.destination} ${r.permanent ? 301 : 302}`),
    )
  })

  it('every line is "/source /destination 301|302"', () => {
    for (const l of lines) expect(l, l).toMatch(/^\/\S* \/\S* (301|302)$/)
  })

  it('translates a Next splat to the Cloudflare one and a temporary status to 302', () => {
    expect(
      renderRedirects([
        { source: '/old/:path*', destination: '/new/:path*', permanent: true },
        { source: '/a', destination: '/b', permanent: false },
      ]),
    ).toBe('/old/* /new/:splat 301\n/a /b 302\n')
  })

  it('stays within the Cloudflare Pages limits (100 static, 2000 total)', () => {
    const dynamic = lines.filter(l => l.includes('*') || l.includes(':'))
    expect(lines.length - dynamic.length).toBeLessThanOrEqual(100)
    expect(lines.length).toBeLessThanOrEqual(2000)
  })

  it('has no duplicate source (first match wins, a duplicate is dead)', () => {
    const sources = redirects.map(r => r.source)
    expect(new Set(sources).size).toBe(sources.length)
  })
})
