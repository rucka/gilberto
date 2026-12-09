import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { REPO } from './docs-tree'

/**
 * Vercel runs apps/website/vercel.json's buildCommand literally. Every other build goes through
 * turbo (`build` dependsOn `^build`), so the deploy must too: a direct package-script build skips
 * the workspace dependencies' builds and fails only on Vercel (ported from pair).
 */
const WEBSITE = join(REPO, 'apps', 'website')
const pkg = JSON.parse(readFileSync(join(WEBSITE, 'package.json'), 'utf8')) as {
  name: string
  dependencies?: Record<string, string>
  devDependencies?: Record<string, string>
}
const vercel = JSON.parse(readFileSync(join(WEBSITE, 'vercel.json'), 'utf8')) as {
  buildCommand?: string
}
const cmd = String(vercel.buildCommand)

describe('vercel.json deploy build command', () => {
  it('routes the build through turbo, filtered on the website package name', () => {
    expect(vercel.buildCommand, 'vercel.json declares no buildCommand').toBeTypeOf('string')
    expect(cmd).toMatch(/^pnpm turbo run build\b/)
    expect(/--filter[= ](\S+)/.exec(cmd)?.[1], 'turbo filter ≠ package name').toBe(pkg.name)
    expect(cmd).not.toMatch(/pnpm --filter \S+ build/)
  })

  it('turbo schedules the site build after every workspace dependency build', () => {
    const args = cmd
      .replace(/^pnpm turbo run /, '')
      .split(/\s+/)
      .filter(Boolean)
    let out: string
    try {
      out = execFileSync('pnpm', ['turbo', 'run', ...args, '--dry=json'], {
        cwd: REPO,
        encoding: 'utf8',
        stdio: ['ignore', 'pipe', 'pipe'],
        timeout: 45_000,
      })
    } catch (e) {
      const err = e as { stdout?: string; stderr?: string; message?: string }
      throw new Error(
        `turbo rejected ${cmd}: ${[err.stdout, err.stderr].join('\n').trim() || err.message}`,
      )
    }
    const plan = JSON.parse(out) as { tasks: { taskId: string; dependencies?: string[] }[] }
    const site = plan.tasks.find(t => t.taskId === `${pkg.name}#build`)
    expect(site, `${pkg.name}#build not in the turbo graph`).toBeDefined()
    const deps = Object.entries({ ...pkg.dependencies, ...pkg.devDependencies })
      .filter(([, v]) => v.startsWith('workspace:'))
      .map(([k]) => `${k}#build`)
    expect(deps.length).toBeGreaterThan(0)
    for (const d of deps) expect(site?.dependencies ?? [], d).toContain(d)
  }, 60_000)
})
