import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { REPO } from './docs-tree'

const read = (...p: string[]): string => readFileSync(join(REPO, ...p), 'utf8')
const wf = (name: string): string => read('.github', 'workflows', name)
const runs = (y: string): string[] =>
  [...y.matchAll(/^\s*(?:- )?run: (.+)$/gm)].map(m => m[1] ?? '')
const site = JSON.parse(read('apps', 'website', 'package.json')) as {
  scripts: Record<string, string>
}

describe('CI runs the website gates (AC-5)', () => {
  const ci = wf('ci.yml')
  const cmds = runs(ci)

  it('runs the quality gate, whose website test step includes ct', () => {
    expect(cmds).toContain('pnpm quality-gate:ci')
    expect(site.scripts.test).toContain('pnpm ct')
  })

  it('runs e2e and docs-staleness on the website', () => {
    expect(cmds).toContain('pnpm --filter @gilberto/website e2e')
    expect(cmds).toContain('pnpm --filter @gilberto/website docs:staleness')
    expect(site.scripts.e2e).toContain('playwright.e2e.config.ts')
    expect(site.scripts['docs:staleness']).toContain('docs-staleness-check.ts')
  })

  it('installs Chromium only, from a cached browser dir', () => {
    const installs = cmds.filter(c => c.includes('playwright install'))
    expect(installs.length).toBeGreaterThan(0)
    for (const c of installs) expect(c).toMatch(/playwright install --with-deps chromium$/)
    expect(ci).toMatch(/uses: actions\/cache@v4\s+with:\s+path: ~\/\.cache\/ms-playwright/)
  })
})

describe('website deploy workflows (AC-6)', () => {
  const preview = wf('website-preview-deploy.yml')
  const prod = wf('deploy-website.yml')

  it('previews PRs touching the site or the brand, gated on the repo variable', () => {
    expect(preview).toMatch(/pull_request:[\s\S]*paths:[\s\S]*'apps\/website\/\*\*'/)
    expect(preview).toContain("- 'packages/brand/**'")
    expect(preview).toContain("if: vars.WEBSITE_DEPLOY_ENABLED == 'true'")
    expect(preview).toContain('environment_url="${{ steps.deploy.outputs.url }}"')
  })

  it('deploys production manually, from main only, gated on the repo variable', () => {
    expect(prod).toMatch(/^on:\s+workflow_dispatch:\s*$/m)
    expect(prod).not.toMatch(/^\s+(push|pull_request):/m)
    expect(prod).toContain("if: vars.WEBSITE_DEPLOY_ENABLED == 'true'")
    expect(prod).toContain('"${{ github.ref }}" != "refs/heads/main"')
  })

  it.each([preview, prod])('grants no write permission beyond deployments', y => {
    const writes = [...y.matchAll(/^\s+([a-z-]+): write$/gm)].map(m => m[1])
    expect(writes).toEqual(['deployments'])
  })
})

describe('deploy enablement doc (AC-7)', () => {
  it('lists the maintainer steps', () => {
    const readme = read('apps', 'website', 'README.md')
    for (const k of [
      'Vercel project',
      'VERCEL_TOKEN',
      'VERCEL_ORG_ID',
      'VERCEL_PROJECT_ID',
      'WEBSITE_DEPLOY_ENABLED',
    ])
      expect(readme, k).toContain(k)
  })
})
