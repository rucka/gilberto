import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, REPO } from './docs-tree'

const read = (...p: string[]): string => readFileSync(join(DOCS, ...p), 'utf8')
const pages = (...p: string[]): string[] =>
  (JSON.parse(read(...p, 'meta.json')) as { pages: string[] }).pages

describe('reference, contributing, support, releases (AC-3..6)', () => {
  it('reference lists its pages and the index links each', () => {
    const want = ['cli', 'skills', 'connectors', 'glossary', 'faq']
    expect(pages('reference')).toEqual(['index', ...want])
    const index = read('reference', 'index.mdx')
    for (const s of want) {
      expect(existsSync(join(DOCS, 'reference', `${s}.mdx`)), s).toBe(true)
      expect(index, s).toContain(`/docs/reference/${s}`)
    }
  })

  it('glossary defines the core terms', () => {
    const t = read('reference', 'glossary.mdx')
    for (const term of [
      'Vault',
      'Pillar',
      'Anatomy',
      'Topic',
      'Scope',
      'Playbook',
      'Capability',
      'Process',
      'Mechanic',
      'Utility',
      'Plugin',
      'Connector',
      'Entity',
      'Folder-note',
    ])
      expect(t, term).toMatch(new RegExp(`^\\*\\*${term}\\*\\*`, 'm'))
  })

  it('faq has at least 10 questions', () => {
    const qs = [...read('reference', 'faq.mdx').matchAll(/^### .+\?$/gm)]
    expect(qs.length).toBeGreaterThanOrEqual(10)
  })

  it('contributing lists its pages and covers the required topics', () => {
    expect(pages('contributing')).toEqual(['index', 'development', 'plugin-authoring', 'docs'])
    const dev = read('contributing', 'development.mdx')
    for (const k of ['Setup', 'Quality gate', 'Changesets', 'pnpm quality-gate'])
      expect(dev, k).toContain(k)
    const pa = read('contributing', 'plugin-authoring.mdx')
    for (const k of ['Manifest', 'Skills', 'Playbooks', 'Templates', 'gilberto plugin install'])
      expect(pa, k).toContain(k)
    const docs = read('contributing', 'docs.mdx')
    for (const k of ['Conventions', '**Planned**', '/issues/']) expect(docs, k).toContain(k)
    const index = read('contributing', 'index.mdx')
    for (const s of ['development', 'plugin-authoring', 'docs'])
      expect(index, s).toContain(`/docs/contributing/${s}`)
  })

  it('support says where to ask, how to file an issue and links troubleshooting', () => {
    const t = read('support', 'index.mdx')
    expect(t).toMatch(/^## Where to ask/m)
    expect(t).toMatch(/^## File an issue/m)
    expect(t).toMatch(/^## Troubleshooting/m)
    expect(t).toContain('https://github.com/rucka/gilberto/issues/new')
    expect(t).toContain('/docs/getting-started/install')
    expect(t).toContain('/docs/reference/faq')
    expect([...t.matchAll(/\]\(\/docs\/guides\/[^)]+\)/g)].length).toBeGreaterThanOrEqual(3)
  })

  it('releases page exists, is in the nav and links GitHub Releases', () => {
    expect(pages('.')).toContain('releases')
    const t = read('releases.mdx')
    expect(t).toContain('<Releases')
    expect(t).toContain('https://github.com/rucka/gilberto/releases')
  })

  it('release notes are linked, never copied', () => {
    const src = readFileSync(join(REPO, 'apps', 'website', 'lib', 'releases.ts'), 'utf8')
    expect(src).not.toMatch(/\.body\b/)
  })
})

const mdx = (d: string): string[] =>
  readdirSync(d).flatMap(n =>
    statSync(join(d, n)).isDirectory() ? mdx(join(d, n)) : n.endsWith('.mdx') ? [join(d, n)] : [],
  )

describe('markdown table integrity', () => {
  it.each(mdx(DOCS))('%s', p => {
    const L = readFileSync(p, 'utf8').split('\n')
    const row = (s = ''): boolean => s.startsWith('|')
    const sep = (s = ''): boolean => /^\|[\s:|-]+\|$/.test(s) && s.includes('-')
    let fence = false
    L.forEach((l, i) => {
      if (l.startsWith('```')) fence = !fence
      if (fence || !row(l)) return
      const p0 = L[i - 1]
      if (sep(l)) expect(row(p0), `separator ${i + 1} lacks header`).toBe(true)
      else if (!row(p0) && p0?.trim())
        throw new Error(`line ${i + 1}: pipe row after non-table text`)
    })
    L.forEach((l, i) => {
      if (sep(l) && L[i + 1] !== undefined && !row(L[i + 1]))
        throw new Error(`line ${i + 1}: separator not followed by row`)
    })
  })
})
