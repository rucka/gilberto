import { describe, expect, it, vi } from 'vitest'
import { fetchReleases } from './releases'

const gh = (over: Record<string, unknown> = {}) => ({
  tag_name: 'v0.1.0',
  name: 'v0.1.0',
  html_url: 'https://github.com/rucka/gilberto/releases/tag/v0.1.0',
  published_at: '2026-11-03T10:00:00Z',
  prerelease: false,
  draft: false,
  body: 'secret notes not to be copied',
  ...over,
})

const ok = (data: unknown): typeof fetch =>
  vi.fn(async () => new Response(JSON.stringify(data), { status: 200 })) as unknown as typeof fetch

describe('fetchReleases', () => {
  it('maps releases to version, date, url and prerelease flag, without notes', async () => {
    const r = await fetchReleases({
      fetch: ok([gh(), gh({ tag_name: 'v0.1.0-rc.1', name: null, prerelease: true })]),
    })
    expect(r.failed).toBe(false)
    expect(r.releases).toEqual([
      {
        version: 'v0.1.0',
        date: '2026-11-03',
        url: 'https://github.com/rucka/gilberto/releases/tag/v0.1.0',
        prerelease: false,
      },
      {
        version: 'v0.1.0-rc.1',
        date: '2026-11-03',
        url: 'https://github.com/rucka/gilberto/releases/tag/v0.1.0',
        prerelease: true,
      },
    ])
  })

  it('drops drafts', async () => {
    const r = await fetchReleases({ fetch: ok([gh({ draft: true })]) })
    expect(r).toEqual({ releases: [], failed: false })
  })

  it('zero releases is an empty, not failed, result', async () => {
    expect(await fetchReleases({ fetch: ok([]) })).toEqual({ releases: [], failed: false })
  })

  it('HTTP error (rate limit) falls back', async () => {
    const f = vi.fn(async () => new Response('{}', { status: 403 })) as unknown as typeof fetch
    expect(await fetchReleases({ fetch: f })).toEqual({ releases: [], failed: true })
  })

  it('network failure falls back', async () => {
    const f = vi.fn(async () => {
      throw new Error('offline')
    }) as unknown as typeof fetch
    expect(await fetchReleases({ fetch: f })).toEqual({ releases: [], failed: true })
  })

  it('timeout falls back', async () => {
    const f = vi.fn(
      (_u: unknown, init?: RequestInit) =>
        new Promise((_res, rej) => {
          init?.signal?.addEventListener('abort', () => rej(new Error('aborted')))
        }),
    ) as unknown as typeof fetch
    expect(await fetchReleases({ fetch: f, timeoutMs: 20 })).toEqual({ releases: [], failed: true })
  })

  it('malformed payload falls back', async () => {
    expect(await fetchReleases({ fetch: ok({ message: 'nope' }) })).toEqual({
      releases: [],
      failed: true,
    })
  })

  it('sends Authorization only when a token is given', async () => {
    const f = ok([])
    await fetchReleases({ fetch: f })
    expect(JSON.stringify((f as ReturnType<typeof vi.fn>).mock.calls[0])).not.toContain('Bearer')
    const g = ok([])
    await fetchReleases({ fetch: g, token: 'tkn' })
    expect(JSON.stringify((g as ReturnType<typeof vi.fn>).mock.calls[0])).toContain('Bearer tkn')
  })
})
