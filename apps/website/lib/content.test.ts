import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'

const DOCS = join(__dirname, '..', 'content', 'docs')
const PLUGINS = join(__dirname, '..', '..', '..', 'plugins')

const metaDirs = (dir: string): string[] =>
  readdirSync(dir)
    .filter(n => statSync(join(dir, n)).isDirectory())
    .flatMap(n => metaDirs(join(dir, n)))
    .concat(existsSync(join(dir, 'meta.json')) ? [dir] : [])

describe('docs content tree', () => {
  it.each(metaDirs(DOCS))('every meta.json page exists in %s', dir => {
    const { pages } = JSON.parse(readFileSync(join(dir, 'meta.json'), 'utf8')) as {
      pages: string[]
    }
    for (const p of pages.filter(p => !p.startsWith('---'))) {
      expect(existsSync(join(dir, `${p}.mdx`)) || existsSync(join(dir, p)), `${dir}/${p}`).toBe(
        true,
      )
    }
  })

  it('skills catalog lists every skill of every plugin', () => {
    const catalog = readFileSync(join(DOCS, 'reference', 'skills.mdx'), 'utf8')
    const skills = readdirSync(PLUGINS).flatMap(p => {
      const dir = join(PLUGINS, p, 'skills')
      return existsSync(dir)
        ? readdirSync(dir).filter(n => existsSync(join(dir, n, 'SKILL.md')))
        : []
    })
    expect(skills.length).toBeGreaterThan(40)
    for (const s of skills) expect(catalog, s).toContain(`\`${s}\``)
  })

  it('skills catalog groups skills by category', () => {
    const catalog = readFileSync(join(DOCS, 'reference', 'skills.mdx'), 'utf8')
    for (const h of ['Processes', 'Capabilities', 'Utilities', 'Mechanics'])
      expect(catalog, h).toMatch(new RegExp(`^## ${h}`, 'm'))
  })
})
