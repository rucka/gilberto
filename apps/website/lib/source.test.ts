import { createFromSource } from 'fumadocs-core/search/server'
import { describe, expect, it } from 'vitest'
import { source } from './source'

describe('docs source (real lib/source.ts)', () => {
  it('opens the Concepts index without repeating it in the sidebar (#255)', () => {
    const concepts = source.pageTree.children.find(
      node => node.type === 'folder' && node.name === 'Concepts',
    )
    expect(concepts).toMatchObject({
      type: 'folder',
      index: { url: '/docs/concepts' },
    })
    expect(concepts?.type === 'folder' ? concepts.children : []).not.toContainEqual(
      expect.objectContaining({ url: '/docs/concepts' }),
    )
  })

  it('serves a moved page at its new URL only', () => {
    const urls = source.getPages().map(p => p.url)
    expect(urls).toContain('/docs/guides/capture/capture-a-source')
    expect(urls).not.toContain('/docs/use-cases/capture-a-source')
  })

  it('search index returns the moved page at its new URL', async () => {
    const hits = await createFromSource(source).search('Capture a source')
    const urls = hits.map(h => h.url)
    expect(urls.some(u => u.startsWith('/docs/guides/capture/capture-a-source'))).toBe(true)
    expect(urls.some(u => u.includes('/use-cases/'))).toBe(false)
  })
})
