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

  it('previews PRs touching the site or the brand, gated on the repo variable and same-repo PRs', () => {
    expect(preview).toMatch(/pull_request:[\s\S]*paths:[\s\S]*'apps\/website\/\*\*'/)
    expect(preview).toContain("- 'packages/brand/**'")
    expect(preview).toContain("vars.WEBSITE_DEPLOY_ENABLED == 'true'")
    expect(preview).toContain('github.event.pull_request.head.repo.full_name == github.repository')
    expect(preview).toContain('environment_url="${{ steps.deploy.outputs.url }}"')
  })

  it('previews with --branch <pr-branch> and posts or updates the URL on the PR', () => {
    expect(preview).toContain('deploy-website.sh --branch "$PR_BRANCH"')
    expect(preview).toContain('PR_BRANCH: ${{ github.head_ref || github.ref_name }}')
    expect(preview).toContain('<!-- website-preview -->')
    expect(preview).toMatch(/gh api -X (PATCH|POST)/)
  })

  it('deploys production manually, from main only, gated on the repo variable', () => {
    expect(prod).toMatch(/^on:\s+workflow_dispatch:/m)
    expect(prod).not.toMatch(/^\s+(push|pull_request):/m)
    expect(prod).toContain("if: vars.WEBSITE_DEPLOY_ENABLED == 'true'")
    expect(prod).toContain('"${{ github.ref }}" != "refs/heads/main"')
    expect(prod).toContain('deploy-website.sh --prod')
  })

  it.each([
    ['preview', preview],
    ['prod', prod],
  ])('%s passes the Cloudflare secrets and project var, no Vercel', (_n, y) => {
    expect(y).toContain('CLOUDFLARE_API_TOKEN: ${{ secrets.CLOUDFLARE_API_TOKEN }}')
    expect(y).toContain('CLOUDFLARE_ACCOUNT_ID: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}')
    expect(y).toContain('CF_PAGES_PROJECT: ${{ vars.CF_PAGES_PROJECT }}')
    expect(y).not.toMatch(/vercel/i)
  })

  it('grants no write permission beyond deployments (and PR comments on the preview)', () => {
    const writes = (y: string) => [...y.matchAll(/^\s+([a-z-]+): write$/gm)].map(m => m[1])
    expect(writes(prod)).toEqual(['deployments'])
    expect(writes(preview)).toEqual(['deployments', 'pull-requests'])
  })
})

describe('deploy enablement doc (AC-7)', () => {
  it('lists the maintainer steps for Cloudflare Pages', () => {
    const readme = read('apps', 'website', 'README.md')
    for (const k of [
      'Cloudflare Pages project',
      'CLOUDFLARE_API_TOKEN',
      'CLOUDFLARE_ACCOUNT_ID',
      'CF_PAGES_PROJECT',
      'WEBSITE_DEPLOY_ENABLED',
      '--branch',
    ])
      expect(readme, k).toContain(k)
    expect(readme).not.toMatch(/vercel/i)
  })

  it.each([
    ['RELEASE.md', ['RELEASE.md']],
    ['infrastructure.md', ['.pair', 'adoption', 'tech', 'infrastructure.md']],
  ])('%s describes Cloudflare Pages, not Vercel', (_n, p) => {
    const t = read(...p)
    expect(t).toMatch(/Cloudflare Pages/)
    expect(t).not.toMatch(/vercel/i)
  })
})
