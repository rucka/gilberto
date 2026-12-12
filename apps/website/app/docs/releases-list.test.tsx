import { renderToStaticMarkup } from 'react-dom/server'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fetchReleases } from '@/lib/releases'
import { Releases } from './releases-list'

vi.mock('@/lib/releases', { spy: true })

describe('documentation release list', () => {
  beforeEach(() => {
    vi.mocked(fetchReleases).mockReset()
  })

  it('localizes the table and prerelease badge', async () => {
    vi.mocked(fetchReleases).mockResolvedValue({
      releases: [
        {
          version: 'v0.1.0-pre.1',
          date: '2026-12-11',
          url: 'https://github.com/rucka/gilberto/releases/tag/v0.1.0-pre.1',
          prerelease: true,
        },
      ],
      failed: false,
    })
    const html = renderToStaticMarkup(await Releases({ language: 'es' }))
    expect(html).toContain('<th>Versión</th><th>Fecha</th>')
    expect(html).toContain('versión preliminar')
    expect(html).toContain('2026-12-11')
  })

  it('localizes the empty state and the GitHub fallback', async () => {
    vi.mocked(fetchReleases).mockResolvedValueOnce({ releases: [], failed: false })
    expect(renderToStaticMarkup(await Releases({ language: 'fr' }))).toContain(
      'Aucune version publiée pour le moment.',
    )
    vi.mocked(fetchReleases).mockResolvedValueOnce({ releases: [], failed: true })
    expect(renderToStaticMarkup(await Releases({ language: 'fr' }))).toContain(
      'Impossible de charger les versions.',
    )
  })
})
