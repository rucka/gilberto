import { createHash } from 'node:crypto'
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { expect, it } from 'vitest'
import { translationCoverage } from './translation-coverage'

it('reports missing and outdated translations by locale', () => {
  const root = mkdtempSync(join(tmpdir(), 'locale-coverage-'))
  try {
    mkdirSync(join(root, 'docs'))
    mkdirSync(join(root, 'translations'))

    const source = 'English source\n'
    const revision = createHash('sha256').update(source).digest('hex').slice(0, 12)
    writeFileSync(join(root, 'docs/install.mdx'), source)
    writeFileSync(
      join(root, 'translations/install.it.mdx'),
      `---\ntitle: Installazione\nsourceRevision: ${revision}\n---\n\nItaliano\n`,
    )

    const summary = translationCoverage(root)
    expect(summary.invalid).toEqual([])
    expect(summary.report.find(locale => locale.language === 'it')?.translated.size).toBe(1)
    expect(summary.report.find(locale => locale.language === 'fr')?.missing).toEqual([
      'install.mdx',
    ])

    writeFileSync(join(root, 'docs/install.mdx'), 'Revised English source\n')
    writeFileSync(
      join(root, 'translations/unknown.de.mdx'),
      `---\nsourceRevision: ${revision}\n---\n`,
    )
    const revised = translationCoverage(root)
    expect(revised.report.find(locale => locale.language === 'it')?.stale[0]).toMatch(
      /^install\.mdx/,
    )
    expect(revised.invalid).toEqual(['unknown.de.mdx'])
  } finally {
    rmSync(root, { force: true, recursive: true })
  }
})
