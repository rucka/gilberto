import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { mkdirSync, mkdtempSync, readdirSync, statSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { DOCS, frontmatter, mdxFiles } from './docs-tree'

/** every directory under root (excl. root) lacking meta.json or index.mdx */
const incomplete = (root: string): string[] =>
  readdirSync(root).flatMap(n => {
    const d = join(root, n)
    if (!statSync(d).isDirectory()) return []
    const bad = ['meta.json', 'index.mdx'].filter(f => !existsSync(join(d, f)))
    return [...(bad.length ? [`${d}: missing ${bad.join(', ')}`] : []), ...incomplete(d)]
  })

const readPages = (dir: string): string[] =>
  (JSON.parse(readFileSync(join(dir, 'meta.json'), 'utf8')) as { pages: string[] }).pages

const GUIDES = ['daily', 'capture', 'intelligence', 'act', 'vault', 'connectors', 'operations']
const CONCEPTS = [
  'architecture',
  'vault',
  'scopes-and-topics',
  'skills-and-anatomy',
  'cycles',
  'plugins',
  'connectors',
]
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
      'releases',
    ])
  })

  it.each(SECTIONS)('section %s has meta.json and an index page', s => {
    expect(existsSync(join(DOCS, s, 'meta.json')), 'meta.json').toBe(true)
    expect(existsSync(join(DOCS, s, 'index.mdx')), 'index.mdx').toBe(true)
  })

  it('every docs directory has meta.json and index.mdx', () => {
    expect(incomplete(DOCS)).toEqual([])
  })

  it('directory contract flags a directory missing meta.json/index', () => {
    const root = mkdtempSync(join(tmpdir(), 'docs-ia-'))
    mkdirSync(join(root, 'guides', 'zzz'), { recursive: true })
    writeFileSync(join(root, 'guides', 'zzz', 'a.mdx'), '')
    writeFileSync(join(root, 'guides', 'meta.json'), '{}')
    writeFileSync(join(root, 'guides', 'index.mdx'), '')
    expect(incomplete(root)).toHaveLength(1)
    expect(incomplete(root)[0]).toContain('zzz: missing meta.json, index.mdx')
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

  it('concepts lists the required pages and the index links them', () => {
    const pages = readPages(join(DOCS, 'concepts'))
    const index = readFileSync(join(DOCS, 'concepts', 'index.mdx'), 'utf8')
    const home = readFileSync(join(DOCS, 'index.mdx'), 'utf8')
    expect(pages).toEqual(CONCEPTS)
    for (const s of CONCEPTS) {
      expect(pages, s).toContain(s)
      expect(existsSync(join(DOCS, 'concepts', `${s}.mdx`)), s).toBe(true)
      expect(index, s).toContain(`/docs/concepts/${s}`)
    }
    expect(home).toContain('(/docs/concepts)')
    expect(home).toContain('(/docs/concepts/architecture)')
  })

  it('every **Planned** mention carries its issue link', () => {
    for (const f of mdxFiles(join(DOCS, 'concepts')))
      for (const block of readFileSync(f, 'utf8').split(/\n\s*\n/))
        if (block.includes('**Planned**'))
          expect(block, `${f}: ${block.slice(0, 60)}`).toMatch(/\/issues\/\d+/)
  })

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
