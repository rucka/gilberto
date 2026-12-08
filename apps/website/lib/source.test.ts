import { loader } from 'fumadocs-core/source'
import { readFileSync } from 'node:fs'
import { join, relative } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, frontmatter, mdxFiles } from './contracts/docs-tree'

describe('docs source (what the search index is built from)', () => {
  const src = loader({
    baseUrl: '/docs',
    source: {
      files: mdxFiles().map(f => ({
        type: 'page' as const,
        path: relative(DOCS, f),
        data: frontmatter(f),
      })),
    },
  })

  it('serves a moved page at its new URL only', () => {
    const urls = src.getPages().map(p => p.url)
    expect(urls).toContain('/docs/guides/capture/capture-a-source')
    expect(urls).not.toContain('/docs/use-cases/capture-a-source')
    const hit = src.getPages().find(p => p.data.title === 'Capture a source')
    expect(hit?.url).toBe('/docs/guides/capture/capture-a-source')
  })

  it('search route is built from the same source', () => {
    const route = readFileSync(join(__dirname, '..', 'app', 'api', 'search', 'route.ts'), 'utf8')
    expect(route).toContain('createFromSource(source)')
  })
})
