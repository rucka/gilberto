import { execFile, execFileSync } from 'node:child_process'
import { cpSync, mkdirSync, readdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { promisify } from 'node:util'
import { describe, expect, it } from 'vitest'
import { ownedTempRoot } from './test-utils/owned-temp.js'

const root = join(dirname(fileURLToPath(import.meta.url)), '../../..')
const run = (cmd: string, args: string[]) =>
  execFileSync(cmd, args, { cwd: root, encoding: 'utf8', stdio: 'pipe', timeout: 60_000 })

describe('generated apps/cli/plugins (r1-5)', () => {
  it('keeps a complete plugin tree across concurrent builds', async () => {
    const checkout = ownedTempRoot('postbuild-')
    const cli = join(checkout, 'apps', 'cli')
    const plugins = join(checkout, 'plugins')
    mkdirSync(join(cli, 'dist'), { recursive: true })
    writeFileSync(join(cli, 'dist', 'cli.js'), '')
    for (const file of ['package.json', 'scripts/postbuild.js']) {
      cpSync(join(root, 'apps', 'cli', file), join(cli, file))
    }
    for (let i = 0; i < 12; i++) {
      const dir = join(plugins, `plugin-${i}`)
      mkdirSync(dir, { recursive: true })
      for (let j = 0; j < 40; j++) writeFileSync(join(dir, `note-${j}.md`), 'data')
    }
    const build = () =>
      promisify(execFile)(process.execPath, ['scripts/postbuild.js'], { cwd: cli })
    await build()
    const results = await Promise.allSettled(Array.from({ length: 5 }, build))
    expect(results.filter(r => r.status === 'rejected')).toEqual([])
    expect(readdirSync(join(cli, 'plugins'), { recursive: true }).sort()).toEqual(
      readdirSync(plugins, { recursive: true }).sort(),
    )
    expect(readdirSync(cli).filter(name => name.startsWith('plugins.'))).toEqual([])
  }, 60_000)

  it('is gitignored', () => {
    expect(() =>
      run('git', [
        'check-ignore',
        '-q',
        'apps/cli/plugins/gilberto-core/.claude-plugin/plugin.json',
      ]),
    ).not.toThrow()
  })

  it('is a cached build output keyed on root plugins/', () => {
    const dry = JSON.parse(
      run('pnpm', ['exec', 'turbo', 'run', 'build', '--filter=gilberto', '--dry=json']),
    ) as { tasks: { taskId: string; outputs: string[]; inputs: Record<string, string> }[] }
    const task = dry.tasks.find(t => t.taskId === 'gilberto#build')!
    expect(task.outputs).toContain('plugins/**')
    expect(Object.keys(task.inputs)).toContain(
      '../../plugins/gilberto-core/.claude-plugin/plugin.json',
    )
  }, 60_000)
})
