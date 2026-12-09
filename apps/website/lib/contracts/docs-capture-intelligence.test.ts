import { existsSync, readFileSync, readdirSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, REPO, SKILL_NAME, skillNames } from './docs-tree'

const GUIDES = join(DOCS, 'guides')
const CAPTURE = [
  'drop-a-file',
  'capture-a-session',
  'rss-feed',
  'web-page',
  'youtube-and-video',
  'browse-a-site',
  'capture-a-source',
]
const INTELLIGENCE = ['structure-ingested', 'summarize-and-distill', 'promote-archive-refresh']
const VAULT = [
  'bootstrap-a-vault',
  'add-a-topic',
  'create-an-entity',
  'promote-and-collapse',
  'define-a-type',
  'define-a-playbook',
]
const PAGES = [
  ...CAPTURE.map(p => ['capture', p] as const),
  ...INTELLIGENCE.map(p => ['intelligence', p] as const),
  ...VAULT.map(p => ['vault', p] as const),
]
const read = (f: string): string => readFileSync(f, 'utf8')
const page = (g: string, p: string): string => read(join(GUIDES, g, `${p}.mdx`))
const meta = (g: string): string[] =>
  (JSON.parse(read(join(GUIDES, g, 'meta.json'))) as { pages: string[] }).pages
const plugins = (): string[] => readdirSync(join(REPO, 'plugins'))
const pluginOf = (skill: string): string | undefined =>
  plugins().find(p => existsSync(join(REPO, 'plugins', p, 'skills', skill)))
const skillDoc = (skill: string): string => {
  const p = pluginOf(skill)
  return p ? read(join(REPO, 'plugins', p, 'skills', skill, 'SKILL.md')) : ''
}
const named = (t: string): string[] => [...new Set(t.match(SKILL_NAME) ?? [])]
const FLAG = /(?<![\w-])--[a-z][a-z0-9-]*/g
const CODE = /`([A-Z][A-Z_]{3,})`/g
const flagsIn = (t: string): string[] => [...new Set(t.match(FLAG) ?? [])]
const codesIn = (t: string): string[] => [...new Set([...t.matchAll(CODE)].map(m => m[1] ?? ''))]
const INSTALL_META = join(REPO, 'apps', 'cli', 'src', 'commands', 'install', 'metadata.ts')

/** flags and error codes a page may cite: those of the skills it names (+ the CLI for install) */
const sourceOf = (t: string): string =>
  [...named(t).map(skillDoc), t.includes('gilberto install') ? read(INSTALL_META) : ''].join('\n')

describe('capture and intelligence guides: pages (AC-1, AC-2)', () => {
  it.each(PAGES)('guides/%s/%s exists', (g, p) => {
    expect(existsSync(join(GUIDES, g, `${p}.mdx`))).toBe(true)
  })

  it.each([
    ['capture', CAPTURE],
    ['intelligence', INTELLIGENCE],
    ['vault', VAULT],
  ] as const)('%s meta lists index then its pages, and the index links each', (g, pages) => {
    expect(meta(g)).toEqual(['index', ...pages])
    const index = read(join(GUIDES, g, 'index.mdx'))
    for (const p of pages) expect(index, p).toContain(`/docs/guides/${g}/${p}`)
  })
})

describe('capture and intelligence guides: content (AC-3, AC-4)', () => {
  it.each(PAGES)('guides/%s/%s states its plugin prerequisites', (g, p) => {
    const t = page(g, p)
    const line = /^Requires: (.+)$/m.exec(t)?.[1] ?? ''
    expect(line, 'Requires: line').not.toBe('')
    const needed = new Set(named(t).map(pluginOf).filter(Boolean))
    for (const pl of needed) expect(line, `${pl}`).toContain(`\`${pl}\``)
  })

  it('connector-backed pages name their connector plugin', () => {
    expect(page('capture', 'youtube-and-video')).toMatch(/^Requires: .*`connector-media`/m)
    expect(page('capture', 'browse-a-site')).toMatch(/^Requires: .*`connector-browser`/m)
  })

  it('every page says which paths it writes', () => {
    for (const [g, p] of PAGES) {
      const w =
        page(g, p)
          .split(/^## What it writes$/m)[1]
          ?.split(/^## /m)[0] ?? ''
      expect(w, `${g}/${p}`).toMatch(/`[^`]*\/[^`]*`|nothing/i)
    }
  })

  it('drop-a-file explains classification, the sidecar and the low-confidence path', () => {
    const t = page('capture', 'drop-a-file')
    for (const s of [
      '_ingest/',
      'me, pulse, projects, intelligence, journey',
      '.ingest.json',
      '.classification.json',
      'ingest-confidence',
      '0.7',
      'script.py confirm',
      'script.py reject',
      '.error.md',
      'UNSUPPORTED',
      'gilberto-process-structure',
    ])
      expect(t, s).toContain(s)
  })

  it('edge cases: no captions falls back to Whisper; a login needs a browser session', () => {
    const v = page('capture', 'youtube-and-video')
    expect(v).toMatch(/Whisper/)
    expect(v).toContain('--no-whisper')
    const b = page('capture', 'browse-a-site')
    expect(b).toContain('--needs-login')
    expect(b).toContain('browseros')
  })
})

describe('capture and intelligence guides: parity (AC-5, AC-6)', () => {
  it.each(PAGES)('guides/%s/%s names only existing skills or plugins', (g, p) => {
    const known = new Set([...skillNames(), ...plugins()])
    expect(named(page(g, p)).filter(s => !known.has(s))).toEqual([])
  })

  it.each(PAGES)('guides/%s/%s cites only flags of the skills it names', (g, p) => {
    const t = page(g, p)
    const src = sourceOf(t)
    expect(flagsIn(t).filter(f => !src.includes(f))).toEqual([])
  })

  it.each(PAGES)('guides/%s/%s cites only error codes of the skills it names', (g, p) => {
    const t = page(g, p)
    const src = sourceOf(t)
    expect(codesIn(t).filter(c => !src.includes(c))).toEqual([])
  })

  it('parity checker flags an unknown flag and code', () => {
    const t = 'Run `mechanic-forge-topic --slug=x --nope`, fails `NOPE_CODE`.'
    const src = sourceOf(t)
    expect(flagsIn(t).filter(f => !src.includes(f))).toEqual(['--nope'])
    expect(codesIn(t).filter(c => !src.includes(c))).toEqual(['NOPE_CODE'])
  })

  it('no Planned mention survives on these pages: everything they describe ships', () => {
    for (const [g, p] of PAGES) expect(page(g, p), `${g}/${p}`).not.toContain('**Planned**')
  })

  it('business rule: generic examples only, no personal paths', () => {
    for (const [g, p] of PAGES) expect(page(g, p), `${g}/${p}`).not.toMatch(/\/(Users|home)\//)
  })
})
