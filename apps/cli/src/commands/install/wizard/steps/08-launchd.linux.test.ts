import { chmod, mkdir, readdir, readFile, readlink, symlink, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import type { WizardExit } from '../exit.js'
import { makeCtx, tmpRoot } from '../test-utils/index.js'
import type { RunResult } from '../types.js'
import { launchdStep } from './08-launchd.js'

const OK: RunResult = { status: 0, stderr: '' }
const NO_BUS: RunResult = { status: 1, stderr: 'Failed to connect to bus: No medium found' }

const setup = async (
  over: { flags?: object; env?: NodeJS.ProcessEnv; systemd?: RunResult; crontab?: boolean } = {},
) => {
  const home = await tmpRoot()
  const vault = await tmpRoot()
  const bin = await tmpRoot()
  if (over.crontab !== false) {
    await writeFile(join(bin, 'crontab'), '#!/bin/sh\n')
    await chmod(join(bin, 'crontab'), 0o755)
  }
  const h = makeCtx({
    flags: { launchd: true, ...over.flags },
    env: { HOME: home, PATH: bin, ...over.env },
  })
  h.ctx.platform = 'linux'
  const calls: string[][] = []
  h.ctx.run = (cmd, args) => (calls.push([cmd, ...args]), over.systemd ?? OK)
  return {
    home,
    vault,
    bin,
    h,
    calls,
    units: join(home, '.config/systemd/user'),
    sched: join(home, '.config/gilberto/scheduler'),
  }
}
const fail = (p: Promise<unknown>) =>
  p.then(
    () => undefined,
    (e: unknown) => e as WizardExit,
  )

describe('step 8 linux', () => {
  it('AC1: systemd user manager → 5 units written, nothing enabled', async () => {
    const { vault, h, calls, units, sched } = await setup()
    const out = await launchdStep({ targetPath: vault }, h.ctx)
    expect(out.launchd).toBe('installed')
    expect((await readdir(units)).sort()).toEqual([
      'com.foomakers.gilberto.ingest.path',
      'com.foomakers.gilberto.ingest.service',
      'com.foomakers.gilberto.morning-briefing.service',
      'com.foomakers.gilberto.morning-briefing.timer',
      'com.foomakers.gilberto.reflect-day.service',
      'com.foomakers.gilberto.reflect-day.timer',
    ])
    expect(calls).toEqual([['systemctl', '--user', 'show-environment']])
    expect(await readdir(sched).catch(() => [])).toEqual([])
    const s = await readFile(join(units, 'com.foomakers.gilberto.ingest.service'), 'utf8')
    expect(s).toContain(`Environment="GILBERTO_ROOT=${vault}"`)
    expect(h.out.join('\n')).toContain('inactive')
    expect(h.lines.filter(l => l.startsWith('wrote file='))).toHaveLength(6)
  })

  it('AC2: no user bus + crontab → fragments prepared, no systemd units', async () => {
    const { vault, h, calls, units, sched, home } = await setup({ systemd: NO_BUS })
    const out = await launchdStep({ targetPath: vault }, h.ctx)
    expect(out.launchd).toBe('installed')
    expect((await readdir(sched)).sort()).toEqual([
      'com.foomakers.gilberto.ingest.cron',
      'com.foomakers.gilberto.morning-briefing.cron',
      'com.foomakers.gilberto.reflect-day.cron',
    ])
    expect(await readdir(units).catch(() => [])).toEqual([])
    expect(calls.flat()).not.toContain('crontab')
    const c = await readFile(join(sched, 'com.foomakers.gilberto.ingest.cron'), 'utf8')
    expect(c).toContain('*/5 * * * *')
    expect(h.out.join('\n')).toContain('every 5 minutes')
    expect(await readdir(home)).not.toContain('.crontab')
  })

  it('AC3: neither backend → skipped with prerequisite notice, nothing written', async () => {
    const { vault, h, home } = await setup({ systemd: NO_BUS, crontab: false })
    const out = await launchdStep({ targetPath: vault }, h.ctx)
    expect(out.launchd).toBe('skipped')
    expect(h.out.join('\n')).toMatch(/systemd user manager|crontab/)
    expect(await readdir(home)).toEqual([])
  })

  it('CI=true skips unless --launchd-in-ci; --no-launchd skips', async () => {
    const a = await setup({ env: { CI: 'true' } })
    expect((await launchdStep({ targetPath: a.vault }, a.h.ctx)).launchd).toBe('skipped')
    const b = await setup({ env: { CI: 'true' }, flags: { launchdInCi: true } })
    expect((await launchdStep({ targetPath: b.vault }, b.h.ctx)).launchd).toBe('installed')
    const c = await setup({ flags: { launchd: false } })
    expect((await launchdStep({ targetPath: c.vault }, c.h.ctx)).launchd).toBe('skipped')
    expect(await readdir(c.home)).toEqual([])
  })

  it('foreign unit → exit 1, untouched; owned re-run idempotent', async () => {
    const { vault, h, units } = await setup()
    await mkdir(units, { recursive: true })
    const p = join(units, 'com.foomakers.gilberto.ingest.path')
    await writeFile(p, 'foreign')
    expect((await fail(launchdStep({ targetPath: vault }, h.ctx)))?.code).toBe(1)
    expect(await readFile(p, 'utf8')).toBe('foreign')
    const w = await setup()
    await launchdStep({ targetPath: w.vault }, w.h.ctx)
    expect((await launchdStep({ targetPath: w.vault }, w.h.ctx)).launchd).toBe('installed')
  })

  it('keeps masked systemd units unchanged on reinstall', async () => {
    const { vault, h, units } = await setup()
    await mkdir(units, { recursive: true })
    const masked = join(units, 'com.foomakers.gilberto.reflect-day.timer')
    await symlink('/dev/null', masked)
    expect((await launchdStep({ targetPath: vault }, h.ctx)).launchd).toBe('installed')
    expect(await readlink(masked)).toBe('/dev/null')
  })

  it('keeps masked systemd services unchanged on reinstall', async () => {
    const { vault, h, units } = await setup()
    await mkdir(units, { recursive: true })
    const masked = join(units, 'com.foomakers.gilberto.reflect-day.service')
    await symlink('/dev/null', masked)
    expect((await launchdStep({ targetPath: vault }, h.ctx)).launchd).toBe('installed')
    expect(await readlink(masked)).toBe('/dev/null')
  })

  it('foreign cron fragment → exit 1', async () => {
    const { vault, h, sched } = await setup({ systemd: NO_BUS })
    await mkdir(sched, { recursive: true })
    await writeFile(join(sched, 'com.foomakers.gilberto.ingest.cron'), 'foreign')
    expect((await fail(launchdStep({ targetPath: vault }, h.ctx)))?.code).toBe(1)
  })

  it('XDG_CONFIG_HOME relocates both directories', async () => {
    const xdg = await tmpRoot()
    const { vault, h } = await setup({ env: { XDG_CONFIG_HOME: xdg } })
    await launchdStep({ targetPath: vault }, h.ctx)
    expect(await readdir(join(xdg, 'systemd/user'))).toHaveLength(6)
  })
})
