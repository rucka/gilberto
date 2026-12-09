import { describe, expect, it } from 'vitest'
import { CTAS, GITHUB_URL, USE_CASES } from '../../app/(landing)/constants'
import { docUrls } from './docs-tree'

const normalize = (href: string): string => (href.split(/[#?]/)[0] ?? '').replace(/\/$/, '')

describe('landing links', () => {
  const urls = docUrls()
  const internal = [...USE_CASES.map(u => u.href), CTAS.start]

  it('has at least six use cases', () => {
    expect(USE_CASES.length).toBeGreaterThanOrEqual(6)
  })

  it.each(internal)('%s resolves to a docs page', href => {
    expect(urls.has(normalize(href)), href).toBe(true)
  })

  it('every other link is the GitHub repo', () => {
    expect(GITHUB_URL).toBe('https://github.com/rucka/gilberto')
  })
})
