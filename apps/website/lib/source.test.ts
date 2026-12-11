import { createFromSource } from 'fumadocs-core/search/server'
import { describe, expect, it } from 'vitest'
import { source } from './source'

describe('docs source (real lib/source.ts)', () => {
  it('shows each section index once across all sidebar levels (#255)', () => {
    type SidebarNode = (typeof source.pageTree.children)[number]
    const duplicates: string[] = []

    function inspect(nodes: SidebarNode[]) {
      for (const [position, node] of nodes.entries()) {
        const previous = nodes[position - 1]
        if (previous?.type === 'separator' && previous.name === node.name) {
          duplicates.push(`Duplicate heading: ${node.name}`)
        }
        if (node.type !== 'folder') continue

        for (const child of node.children) {
          if (child.type === 'page' && child.url === node.index?.url) {
            duplicates.push(child.url)
          }
        }
        inspect(node.children)
      }
    }

    inspect(source.pageTree.children)
    expect(duplicates).toEqual([])
  })

  it('keeps section links, including nested sections and standalone Support', () => {
    expect(source.pageTree.children).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          type: 'folder',
          index: expect.objectContaining({ url: '/docs/concepts' }),
        }),
        expect.objectContaining({
          type: 'folder',
          index: expect.objectContaining({ url: '/docs/guides' }),
          children: expect.arrayContaining([
            expect.objectContaining({
              type: 'folder',
              index: expect.objectContaining({ url: '/docs/guides/capture' }),
            }),
          ]),
        }),
        expect.objectContaining({ type: 'page', url: '/docs/support' }),
      ]),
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
