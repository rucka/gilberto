import { describe, expect, it } from 'vitest'
import { cutBlocks, hasMarkers, insertBlocks, parseSections } from './preferences.js'

const PREFS = '# Prefs\n\n## Tone\n\nbe nice\n\n## Style\n\nshort\n'
const secs = parseSections('intro\n## Tone\n\nfun\n\n## New\nbrand new\nlines\n')

describe('preferences blocks', () => {
  it('parseSections: ## sections, trimmed, preamble ignored', () => {
    expect(secs).toEqual([
      { section: 'Tone', body: 'fun' },
      { section: 'New', body: 'brand new\nlines' },
    ])
  })

  it('insert at end of existing section, create missing at file end', () => {
    const out = insertBlocks(PREFS, 'p', secs)
    expect(out).toBe(
      '# Prefs\n\n## Tone\n\nbe nice\n\n<!-- plugin:p -->\nfun\n<!-- /plugin:p -->\n\n## Style\n\nshort\n\n## New\n\n<!-- plugin:p -->\nbrand new\nlines\n<!-- /plugin:p -->\n',
    )
  })

  it('insert∘cut byte-identical (existing sections, two plugins, no trailing newline)', () => {
    const one = [secs[0]!]
    for (const base of [PREFS, PREFS.trimEnd(), '## Tone\nx\n']) {
      const a = insertBlocks(base, 'a', one)
      const ab = insertBlocks(a, 'b', one)
      const cutA = cutBlocks(ab, 'a')
      expect(cutA).not.toBe('missing')
      expect(cutBlocks(insertBlocks(base, 'a', one), 'a')).toEqual({
        prefs: base,
        blocks: [{ section: 'Tone', body: 'fun' }],
      })
      expect((cutA as { prefs: string }).prefs).toBe(insertBlocks(base, 'b', one))
    }
  })

  it('cut returns blocks that re-insert identically (created section)', () => {
    const installed = insertBlocks(PREFS, 'p', secs)
    const cut = cutBlocks(installed, 'p')
    if (cut === 'missing') throw new Error('unexpected')
    expect(cut.blocks).toEqual(secs)
    expect(insertBlocks(cut.prefs, 'p', cut.blocks)).toBe(installed)
  })

  it('markers missing/unbalanced -> missing', () => {
    expect(cutBlocks(PREFS, 'p')).toBe('missing')
    expect(cutBlocks('## T\n<!-- plugin:p -->\nx\n', 'p')).toBe('missing')
    expect(cutBlocks('## T\nx\n<!-- /plugin:p -->\n', 'p')).toBe('missing')
    expect(cutBlocks('<!-- plugin:p -->\n<!-- plugin:p -->\n<!-- /plugin:p -->', 'p')).toBe(
      'missing',
    )
  })

  it('hasMarkers detects injection', () => {
    expect(hasMarkers('<!-- plugin:x -->')).toBe(true)
    expect(hasMarkers('<!-- /plugin:x -->')).toBe(true)
    expect(hasMarkers('<!-- other -->')).toBe(false)
  })
})
