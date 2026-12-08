import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, frontmatter, mdxFiles } from './docs-tree'

const readPages = (dir: string): string[] =>
  (JSON.parse(readFileSync(join(dir, 'meta.json'), 'utf8')) as { pages: string[] }).pages

const GUIDES = ['daily', 'capture', 'intelligence', 'act', 'vault', 'connectors', 'operations']
const SECTIONS = [
  'getting-started',
  'concepts',
  'tutorials',
  'guides',
  'reference',
  'support',
  'contributing',
]

describe('docs information architecture', () => {
  it('root order follows the target IA', () => {
    const pages = readPages(DOCS)
    expect(pages.map(p => (p.startsWith('---') ? '---' : p))).toEqual([
      'index',
      'getting-started',
      'concepts',
      'tutorials',
      'guides',
      '---',
      'reference',
      'support',
      'contributing',
    ])
  })

  it.each(SECTIONS)('section %s has meta.json and an index page', s => {
    expect(existsSync(join(DOCS, s, 'meta.json')), 'meta.json').toBe(true)
    expect(existsSync(join(DOCS, s, 'index.mdx')), 'index.mdx').toBe(true)
  })

  it('guides lists the seven groups in order', () => {
    expect(readPages(join(DOCS, 'guides'))).toEqual(['index', ...GUIDES])
  })

  it.each(GUIDES)('guide group %s has meta.json and an index page', g => {
    expect(existsSync(join(DOCS, 'guides', g, 'meta.json')), 'meta.json').toBe(true)
    expect(existsSync(join(DOCS, 'guides', g, 'index.mdx')), 'index.mdx').toBe(true)
  })

  it.each(mdxFiles().map(f => [f.slice(DOCS.length + 1), f] as const))(
    '%s has YAML-safe title and description',
    (_, f) => {
      const { title, description } = frontmatter(f)
      expect(title).not.toBe('')
      expect(description).not.toBe('')
      for (const v of [title, description])
        expect(v.startsWith('"') || !v.includes(': ')).toBe(true)
    },
  )

  it('moved pages live in their new sections', () => {
    for (const f of [
      'guides/capture/capture-a-source.mdx',
      'guides/vault/bootstrap-a-vault.mdx',
      'guides/vault/add-a-topic.mdx',
      'guides/vault/create-an-entity.mdx',
      'guides/vault/promote-and-collapse.mdx',
      'guides/vault/define-a-type.mdx',
      'guides/vault/define-a-playbook.mdx',
      'tutorials/a-day-with-gilberto.mdx',
    ])
      expect(existsSync(join(DOCS, f)), f).toBe(true)
    expect(existsSync(join(DOCS, 'use-cases'))).toBe(false)
    expect(existsSync(join(DOCS, 'a-day-with-gilberto.mdx'))).toBe(false)
  })
})
