import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { REPO } from './docs-tree'

const OLD = ['gilberto-process', 'vault', 'bootstrap'].join('-')
const ALLOW = [
  /^\.changeset\//,
  /^packages\/vault-bootstrap\/CHANGELOG\.md$/,
  /^\.pair\/adoption\/decision-log\//,
  /^\.pair\/adoption\/tech\/adr\/0002-/,
  /^plugins\/gilberto-core\/skills\/gilberto\/tests\/test_bootstrap\.py$/,
  /^apps\/website\/lib\/contracts\/docs-commands\.test\.ts$/,
]

describe('no alias for the removed bootstrap skill (AC6)', () => {
  it('allows the release changelog but not current documentation', () => {
    expect(ALLOW.some(a => a.test('packages/vault-bootstrap/CHANGELOG.md'))).toBe(true)
    expect(ALLOW.some(a => a.test('apps/website/content/docs/reference/skills.mdx'))).toBe(false)
  })

  it('old skill name appears only in allowlisted history', () => {
    const files = execFileSync('git', ['ls-files', '-z'], { cwd: REPO, encoding: 'utf8' })
      .split('\0')
      .filter(f => f && !ALLOW.some(a => a.test(f)))
    const hits = files.filter(f => {
      try {
        return readFileSync(join(REPO, f), 'utf8').includes(OLD)
      } catch {
        return false
      }
    })
    expect(hits).toEqual([])
  })
})
