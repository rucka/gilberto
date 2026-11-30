import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { installPlugin } from './install.js'
import { readRecord } from './record.js'
import { readRows } from './registry.js'
import { gitRepo, makePlugin, makeVault, pillarFiles, pillarManifest, write } from './testkit.js'
import { updatePlugin } from './update.js'

const PB = 'anatomy/playbooks/surface/daily/p.md'
const A = 'anatomy/templates/pulse/habit/a.md'
const B = 'anatomy/templates/pulse/habit/sub/b.md'
const UP = 'anatomy/.plugins/p.upstream'
const now = () => '2026-02-03'

const snapshot = (root: string): string[] =>
  (readdirSync(root, { recursive: true, withFileTypes: true }) as import('node:fs').Dirent[])
    .map(e => join(e.parentPath, e.name))
    .map(p => `${p}:${statSync(p).isFile() ? readFileSync(p, 'utf8') : 'dir'}`)
    .sort()

const read = (vault: string, rel: string): string => readFileSync(join(vault, rel), 'utf8')

/** bundled root holding plugin `p`, installed in a fresh vault */
function setup(extra: Record<string, unknown> = {}, files: Record<string, string> = pillarFiles) {
  const root = mkdtempSync(join(tmpdir(), 'bundled-'))
  const publish = (m: Record<string, unknown>, f: Record<string, string>): void => {
    rmSync(join(root, 'p'), { recursive: true, force: true })
    makePlugin(m, f, root, 'p')
  }
  publish(pillarManifest('p', extra), files)
  const vault = makeVault()
  installPlugin(vault, join(root, 'p'), {
    force: false,
    dryRun: false,
    source: 'p',
    now: () => '2026-01-01',
  })
  const update = (dryRun = false, onMove?: (i: number) => void) =>
    updatePlugin(vault, 'p', { dryRun, bundledRoot: root, now, ...(onMove ? { onMove } : {}) })
  return { root, vault, publish, update }
}

const v2 = { ...pillarManifest('p', {}), version: '2.0.0' }
const kinds = (r: { changes: { kind: string; path: string }[] }) =>
  r.changes.map(c => `${c.kind} ${c.path}`).sort()

describe('updatePlugin files', () => {
  it('AC1 clean update: updated/added/removed, record + row refreshed', () => {
    const s = setup()
    s.publish(
      { ...v2, skills: ['./skills/sk'], gilberto: { ...v2.gilberto, routes: { surface: 'sk' } } },
      {
        'playbooks/daily.md': 'PLAYBOOK2',
        'templates/habit/a.md': 'A',
        'templates/habit/c.md': 'C',
        'skills/sk/SKILL.md': 'S',
      },
    )
    const r = s.update()
    expect(kinds(r)).toEqual([
      `added anatomy/templates/pulse/habit/c.md`,
      `removed ${B}`,
      `updated ${PB}`,
    ])
    expect(read(s.vault, PB)).toBe('PLAYBOOK2')
    expect(existsSync(join(s.vault, B))).toBe(false)
    expect(existsSync(join(s.vault, 'anatomy/templates/pulse/habit/sub'))).toBe(false)
    expect(Object.keys(readRecord(s.vault, 'p')!.files)).not.toContain(B)
    expect(readRecord(s.vault, 'p')!.source).toBe('p')
    expect(readRows(s.vault)).toEqual([
      {
        name: 'p',
        version: '2.0.0',
        installed: '2026-02-03',
        enabled: true,
        routes: { surface: 'sk' },
      },
    ])
  })

  it('AC2 modified file kept, upstream copy forked, recorded hash unchanged', () => {
    const s = setup()
    const before = readRecord(s.vault, 'p')!.files[PB]
    write(s.vault, PB, 'MINE')
    s.publish(v2, { ...pillarFiles, 'playbooks/daily.md': 'NEW' })
    const r = s.update()
    expect(kinds(r)).toEqual([`forked ${PB}`])
    expect(read(s.vault, PB)).toBe('MINE')
    expect(read(s.vault, `${UP}/playbooks/surface/daily/p.md`)).toBe('NEW')
    expect(readRecord(s.vault, 'p')!.files[PB]).toBe(before)
    expect(existsSync(join(s.vault, 'anatomy/playbooks/surface/daily/p.upstream'))).toBe(false)
  })

  it('stale .upstream cleared each update', () => {
    const s = setup()
    write(s.vault, `${UP}/old.md`, 'OLD')
    s.publish(v2, { ...pillarFiles, 'templates/habit/a.md': 'A2' })
    s.update()
    expect(existsSync(join(s.vault, UP))).toBe(false)
  })

  it('AC3 modified + dropped upstream -> kept, out of record', () => {
    const s = setup()
    write(s.vault, B, 'MINE')
    const rest: Record<string, string> = { ...pillarFiles }
    delete rest['templates/habit/sub/b.md']
    s.publish(v2, rest)
    const r = s.update()
    expect(kinds(r)).toEqual([`kept ${B}`])
    expect(read(s.vault, B)).toBe('MINE')
    expect(Object.keys(readRecord(s.vault, 'p')!.files)).not.toContain(B)
  })

  it('AC6 nothing changed -> up to date, no writes', () => {
    const s = setup()
    const before = snapshot(s.vault)
    const r = s.update()
    expect(r.upToDate).toBe(true)
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('AC7 dry-run reports, writes nothing', () => {
    const s = setup()
    s.publish(v2, { ...pillarFiles, 'playbooks/daily.md': 'NEW' })
    const before = snapshot(s.vault)
    const r = s.update(true)
    expect(r.dryRun).toBe(true)
    expect(kinds(r)).toEqual([`updated ${PB}`])
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('AC8 unknown name -> not installed; disabled -> enable first', () => {
    const s = setup()
    expect(() => updatePlugin(s.vault, 'zz', { dryRun: false })).toThrow('not installed')
    write(
      s.vault,
      'anatomy/plugins.md',
      read(s.vault, 'anatomy/plugins.md').replace('| yes |', '| no |'),
    )
    expect(() => s.update()).toThrow('disabled, enable first')
  })

  it('invalid upstream manifest / renamed -> error, nothing written', () => {
    const s = setup()
    const before = snapshot(s.vault)
    s.publish({ name: 'p', gilberto: { kind: 'zzz' } }, {})
    expect(() => s.update()).toThrow(/gilberto\.kind/)
    s.publish(pillarManifest('other'), pillarFiles)
    expect(() => s.update()).toThrow(/name changed/)
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('new upstream file colliding with a non-owned file is refused', () => {
    const s = setup()
    write(s.vault, 'anatomy/templates/pulse/habit/c.md', 'USER')
    s.publish(v2, { ...pillarFiles, 'templates/habit/c.md': 'C' })
    expect(() => s.update()).toThrow(/collision/)
    expect(read(s.vault, 'anatomy/templates/pulse/habit/c.md')).toBe('USER')
  })

  it('failure injection leaves the vault byte-identical', () => {
    const s = setup()
    write(s.vault, A, 'MINE')
    s.publish(v2, {
      'playbooks/daily.md': 'N',
      'templates/habit/a.md': 'A2',
      'templates/habit/z.md': 'Z',
    })
    write(s.vault, `${UP}/old.md`, 'OLD')
    const before = snapshot(s.vault)
    expect(() =>
      s.update(false, i => {
        if (i === 2) throw new Error('boom')
      }),
    ).toThrow('boom')
    expect(snapshot(s.vault)).toEqual(before)
  })

  it('legacy record without source -> bundled by name; not bundled -> install --force hint', () => {
    const s = setup()
    const rec = readRecord(s.vault, 'p')!
    delete rec.source
    write(s.vault, 'anatomy/.plugins/p.json', JSON.stringify(rec))
    s.publish(v2, { ...pillarFiles, 'playbooks/daily.md': 'NEW' })
    expect(s.update().changes).toHaveLength(1)
    rmSync(join(s.root, 'p'), { recursive: true })
    write(s.vault, 'anatomy/.plugins/p.json', JSON.stringify(rec))
    expect(() => s.update()).toThrow('plugin install <url> --force')
  })

  it('URL source in a multi-plugin repo picks the dir by manifest name', () => {
    const parent = mkdtempSync(join(tmpdir(), 'multi-'))
    makePlugin(pillarManifest('other'), pillarFiles, parent, 'other')
    makePlugin(pillarManifest('p'), pillarFiles, parent, 'p')
    const url = gitRepo(parent)
    const vault = makeVault()
    installPlugin(vault, join(parent, 'p'), { force: false, dryRun: false, source: url })
    write(parent, 'p/playbooks/daily.md', 'URL2')
    gitRepo(parent)
    const r = updatePlugin(vault, 'p', { dryRun: false })
    expect(kinds(r)).toEqual([`updated ${PB}`])
    expect(read(vault, PB)).toBe('URL2')
  })
})

const prefsOf = (md: string) => ({ 'preferences.md': md })
const PREFS1 = '## Tone\n\nformal'
const withPrefs = (md: string) => ({
  manifest: { ...pillarManifest('p', { preferences: './preferences.md' }), version: '2.0.0' },
  files: { ...pillarFiles, ...prefsOf(md) },
})
const prefsSetup = () => {
  const s = setup({ preferences: './preferences.md' }, { ...pillarFiles, ...prefsOf(PREFS1) })
  const next = (md: string) => {
    const w = withPrefs(md)
    s.publish(w.manifest, w.files)
  }
  return { ...s, next }
}
const PREFS = 'anatomy/preferences.md'

describe('updatePlugin preferences', () => {
  it('install records prefsHash', () => {
    expect(readRecord(prefsSetup().vault, 'p')!.prefsHash).toMatch(/^[0-9a-f]{64}$/)
  })

  it('unedited block replaced, hash refreshed; rerun up to date', () => {
    const s = prefsSetup()
    const h = readRecord(s.vault, 'p')!.prefsHash
    s.next('## Tone\n\ncasual')
    const r = s.update()
    expect(kinds(r)).toEqual([`updated ${PREFS}`])
    expect(read(s.vault, PREFS)).toContain('casual')
    expect(read(s.vault, PREFS)).not.toContain('formal')
    expect(readRecord(s.vault, 'p')!.prefsHash).not.toBe(h)
    expect(s.update().upToDate).toBe(true)
  })

  it('AC4 edited block kept, upstream sections forked, hash unchanged', () => {
    const s = prefsSetup()
    const h = readRecord(s.vault, 'p')!.prefsHash
    write(s.vault, PREFS, read(s.vault, PREFS).replace('formal', 'mine'))
    s.next('## Tone\n\ncasual')
    const r = s.update()
    expect(kinds(r)).toEqual([`forked ${PREFS}`])
    expect(read(s.vault, PREFS)).toContain('mine')
    expect(read(s.vault, `${UP}/preferences.md`)).toContain('## Tone\n\ncasual')
    expect(readRecord(s.vault, 'p')!.prefsHash).toBe(h)
  })

  it('legacy record (preferences:true, no hash) -> fork', () => {
    const s = prefsSetup()
    const rec = readRecord(s.vault, 'p')!
    delete rec.prefsHash
    write(s.vault, 'anatomy/.plugins/p.json', JSON.stringify(rec))
    s.next('## Tone\n\ncasual')
    expect(kinds(s.update())).toEqual([`forked ${PREFS}`])
  })

  it('markers missing -> warning, no prefs write', () => {
    const s = prefsSetup()
    write(s.vault, PREFS, '# Preferences\n')
    s.next('## Tone\n\ncasual')
    const r = s.update()
    expect(r.warnings.join('')).toContain('markers missing')
    expect(read(s.vault, PREFS)).toBe('# Preferences\n')
  })

  it('upstream drops prefs: unedited cut, edited kept', () => {
    const s = prefsSetup()
    s.publish(v2, pillarFiles)
    expect(kinds(s.update())).toEqual([`removed ${PREFS}`])
    expect(read(s.vault, PREFS)).not.toContain('formal')
    expect(readRecord(s.vault, 'p')!.preferences).toBeUndefined()
    const e = prefsSetup()
    write(e.vault, PREFS, read(e.vault, PREFS).replace('formal', 'mine'))
    e.publish(v2, pillarFiles)
    expect(kinds(e.update())).toEqual([`kept ${PREFS}`])
    expect(read(e.vault, PREFS)).toContain('mine')
  })

  it('rollback restores preferences.md', () => {
    const s = prefsSetup()
    s.next('## Tone\n\ncasual')
    const before = snapshot(s.vault)
    expect(() =>
      s.update(false, () => {
        throw new Error('boom')
      }),
    ).toThrow('boom')
    expect(snapshot(s.vault)).toEqual(before)
  })
})
