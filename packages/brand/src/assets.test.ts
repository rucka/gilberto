import { readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, it, expect } from 'vitest'

const dir = join(process.cwd(), 'public')
const FILES = ['favicon.svg', 'logo-navbar.svg', 'logo-full.svg', 'og-template.svg'] as const
const read = (f: string): string => readFileSync(join(dir, f), 'utf8')

describe('brand SVG assets', () => {
  it('public holds exactly the four logo SVGs', () => {
    expect(readdirSync(dir).sort()).toEqual([...FILES].sort())
  })

  describe.each(FILES)('%s', f => {
    it('is a well-formed SVG with a viewBox', () => {
      const svg = read(f)
      expect(svg).toMatch(/^<svg\b[^>]*xmlns="http:\/\/www\.w3\.org\/2000\/svg"/)
      expect(svg.trimEnd()).toMatch(/<\/svg>$/)
      expect(svg).toMatch(/viewBox="0 0 \d+ \d+"/)
    })

    it('embeds no raster and no script', () => {
      const svg = read(f)
      expect(svg).not.toMatch(/<image\b|data:image|<script\b|<foreignObject\b/i)
    })

    it('has a title for assistive tech', () => {
      expect(read(f)).toMatch(/<title>gilberto<\/title>/)
    })
  })

  it('og template is 1200x630', () => {
    expect(read('og-template.svg')).toContain('viewBox="0 0 1200 630"')
  })

  it('favicon mark is a single shape (one path) with a dark-mode color', () => {
    const svg = read('favicon.svg')
    expect(svg.match(/<path\b/g)).toHaveLength(1)
    expect(svg).toContain('prefers-color-scheme: dark')
  })

  it('wordmark is always lowercase', () => {
    for (const f of ['logo-navbar.svg', 'logo-full.svg', 'og-template.svg']) {
      const texts = [...read(f).matchAll(/<text\b[^>]*>([^<]*)<\/text>/g)].map(m => m[1] ?? '')
      expect(texts).toContain('gilberto')
      for (const t of texts) expect(t).toBe(t.toLowerCase())
    }
  })
})
