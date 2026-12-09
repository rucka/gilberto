import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { DOCS, mdxFiles } from './docs-tree'

/** token-like strings; fixtures are assembled so this file never holds a real-looking secret */
export const SECRET_PATTERNS: Record<string, RegExp> = {
  slack: /xox[abprs]-[A-Za-z0-9-]{10,}/,
  aws: /AKIA[0-9A-Z]{16}/,
  github: /gh[pousr]_[A-Za-z0-9]{20,}/,
  pem: /-----BEGIN [A-Z ]*PRIVATE KEY-----/,
  age: /AGE-SECRET-KEY-1[A-Z0-9]{10,}/,
}

export const secretHits = (text: string): string[] =>
  Object.entries(SECRET_PATTERNS).flatMap(([k, re]) => (re.test(text) ? [k] : []))

describe('docs contain no token-like strings (AC-7)', () => {
  it('detector flags each pattern and passes placeholders', () => {
    const fixtures: Record<string, string> = {
      slack: ['xo', 'xb-', '1234567890-abcdef'].join(''),
      aws: ['AK', 'IA', 'ABCDEFGHIJKLMNOP'].join(''),
      github: ['gh', 'p_', 'a'.repeat(24)].join(''),
      pem: ['-----BEGIN ', 'PRIVATE KEY-----'].join(''),
      age: ['AGE-SECRET', '-KEY-1', 'QQQQQQQQQQQQ'].join(''),
    }
    for (const [k, v] of Object.entries(fixtures)) expect(secretHits(v), k).toEqual([k])
    expect(secretHits('token: <token>, bob@example.com, #<channel>')).toEqual([])
  })

  it.each(mdxFiles().map(f => [f.slice(DOCS.length + 1), f] as const))('%s', (_, f) => {
    expect(secretHits(readFileSync(f, 'utf8'))).toEqual([])
  })
})
