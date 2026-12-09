import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DOCS, mdxFiles } from './docs-tree'

const DIAGRAMS = join(DOCS, '..', '..', 'public', 'diagrams')
const FIGURE = /<figure>([\s\S]*?)<\/figure>/g
const IMG = /<img\s+src="(\/diagrams\/[^"]+\.svg)"\s+alt="([^"]*)"\s*\/?>/
const CAPTION = /<figcaption>([\s\S]*?)<\/figcaption>/
const REF = /\/diagrams\/[\w-]+\.svg/g

const figures = (text: string) =>
  [...text.matchAll(FIGURE)].map(([, body = '']) => ({
    img: IMG.exec(body),
    caption: CAPTION.exec(body)?.[1]?.trim() ?? '',
  }))

const concept = (n: string): string => readFileSync(join(DOCS, 'concepts', `${n}.mdx`), 'utf8')

describe('docs diagrams', () => {
  it.each(['architecture', 'cycles'])('%s has at least one diagram figure', n => {
    expect(figures(concept(n)).filter(f => f.img).length).toBeGreaterThan(0)
  })

  it.each(mdxFiles().map(f => [f.slice(DOCS.length + 1), f] as const))(
    '%s: every diagram reference is a figure with alt text and caption',
    (_, f) => {
      const text = readFileSync(f, 'utf8')
      const refs = text.match(REF) ?? []
      const figs = figures(text)
      expect(figs.length, 'one figure per reference').toBe(refs.length)
      for (const { img, caption } of figs) {
        expect(img, 'img src=/diagrams/*.svg alt="…"').not.toBeNull()
        expect(img?.[2]?.trim(), 'alt').not.toBe('')
        expect(caption, 'caption').not.toBe('')
        expect(
          existsSync(join(DIAGRAMS, img?.[1]?.replace('/diagrams/', '') ?? '')),
          img?.[1],
        ).toBe(true)
      }
    },
  )

  it('figure contract flags a missing caption or alt', () => {
    const bad = '<figure><img src="/diagrams/x.svg" alt="" /></figure>'
    const [f] = figures(bad)
    expect(f?.caption).toBe('')
    expect(f?.img?.[2]).toBe('')
  })

  it('diagrams are text SVG using currentColor, no raster', () => {
    const files = existsSync(DIAGRAMS) ? readdirSync(DIAGRAMS) : []
    expect(files.length).toBeGreaterThanOrEqual(4)
    for (const n of files) {
      expect(n.endsWith('.svg'), n).toBe(true)
      const svg = readFileSync(join(DIAGRAMS, n), 'utf8')
      expect(svg, n).toContain('currentColor')
      expect(svg, n).not.toMatch(/<image\b|data:image|<foreignObject/)
      expect(svg, n).toMatch(/<title[^>]*>[^<]+<\/title>/)
    }
  })
})
