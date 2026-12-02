import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  symlinkSync,
  writeFileSync,
} from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { beforeEach, describe, expect, it } from 'vitest'
import { run } from '../import-intelligence.js'
import { parseConfig } from './config.js'
import { isDenied } from './deny.js'
import { nodeFsImpl } from './fs.js'
import { normalizeFrontmatter, splitFrontmatter } from './frontmatter.js'
import { applyPlan, buildPlan } from './plan.js'

let src: string
let vault: string
let tmp: string
const put = (base: string, rel: string, c: string | Buffer): void => {
  mkdirSync(join(base, rel, '..'), { recursive: true })
  writeFileSync(join(base, rel), c)
}
const cfg = (over: Record<string, unknown> = {}) =>
  parseConfig({ source: src, vault, topics: { notes: 'alpha' }, ...over })
const vaultFiles = (): string[] =>
  existsSync(vault)
    ? readdirSync(vault, { recursive: true })
        .map(String)
        .filter(f => !f.startsWith('anatomy'))
        .sort()
    : []
const action = (c: ReturnType<typeof cfg>, source: string) =>
  buildPlan(c, nodeFsImpl).entries.find(e => e.source === source)
const cli = (extra: string[] = [], over: Record<string, unknown> = {}) => {
  const p = join(tmp, 'c.json')
  writeFileSync(p, JSON.stringify({ source: src, vault, topics: { notes: 'alpha' }, ...over }))
  const out: string[] = []
  const code = run([p, ...extra], s => out.push(s))
  return { code, text: out.join('\n') }
}
const imported = (rel: string): Record<string, unknown> =>
  splitFrontmatter(readFileSync(join(vault, rel), 'utf8')).data

beforeEach(() => {
  tmp = mkdtempSync(join(tmpdir(), 'rem-'))
  src = join(tmp, 'src')
  vault = join(tmp, 'vault')
  mkdirSync(src)
  mkdirSync(vault)
  mkdirSync(join(vault, 'anatomy'))
  writeFileSync(
    join(vault, 'anatomy/topics.md'),
    '| Topic | Description |\n| ----- | ----------- |\n',
  )
  writeFileSync(join(vault, 'anatomy/preferences.md'), '# Preferences\n')
})

describe('r0-1 deny-list resolves symlink targets', () => {
  it('W-r0-1a symlink to .env is denied and nothing is written', () => {
    put(src, '.env', 'API_KEY=supersecret')
    mkdirSync(join(src, 'notes'))
    symlinkSync('../.env', join(src, 'notes/innocent.md'))
    const c = cfg()
    const plan = buildPlan(c, nodeFsImpl)
    expect(plan.entries.find(e => e.source === 'notes/innocent.md')?.action).toBe('denied')
    applyPlan(plan, c, nodeFsImpl)
    expect(vaultFiles()).toEqual([])
  })
  it('W-r0-1b symlink to in-root .pem is denied', () => {
    put(src, 'notes/server.pem', 'KEY')
    symlinkSync('server.pem', join(src, 'notes/innocent.md'))
    const c = cfg()
    expect(action(c, 'notes/innocent.md')?.action).toBe('denied')
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    expect(vaultFiles().some(f => f.endsWith('innocent.md'))).toBe(false)
  })
  it('I-r0-1-cli CLI dry-run reports denied and --apply writes nothing', () => {
    put(src, '.env', 'API_KEY=supersecret')
    mkdirSync(join(src, 'notes'))
    symlinkSync('../.env', join(src, 'notes/innocent.md'))
    const dry = cli()
    expect(dry.code).toBe(0)
    expect(dry.text).toMatch(/denied\s+notes\/innocent\.md/)
    expect(vaultFiles()).toEqual([])
    const applied = cli(['--apply'])
    expect(applied.code).toBe(0)
    expect(vaultFiles()).toEqual([])
  })
  it('B-r0-1c symlink to file matched by config deny glob is denied', () => {
    put(src, 'private/x.md', 'p')
    mkdirSync(join(src, 'notes'))
    symlinkSync('../private/x.md', join(src, 'notes/link.md'))
    expect(action(cfg({ deny: ['private/**'] }), 'notes/link.md')?.action).toBe('denied')
  })
  it('C-r0-1d symlink to ordinary in-root file is still planned create', () => {
    put(src, 'notes/a.md', 'a')
    symlinkSync('a.md', join(src, 'notes/alias.md'))
    expect(action(cfg(), 'notes/alias.md')?.action).toBe('create')
  })
  it('C-r0-1f symlink with denied link name to ordinary target is denied, nothing written', () => {
    put(src, 'notes/a.md', 'a')
    symlinkSync('a.md', join(src, 'notes/.env'))
    symlinkSync('a.md', join(src, 'notes/credentials.json'))
    const c = cfg()
    const plan = buildPlan(c, nodeFsImpl)
    for (const n of ['.env', 'credentials.json']) {
      expect(plan.entries.find(e => e.source === `notes/${n}`)?.action).toBe('denied')
    }
    applyPlan(plan, c, nodeFsImpl)
    expect(vaultFiles().some(f => f.endsWith('.env') || f.endsWith('credentials.json'))).toBe(false)
  })
  it('I-r0-1e symlink to upper-case .ENV is denied (deny x case)', () => {
    put(src, '.ENV', 'S=1')
    mkdirSync(join(src, 'notes'))
    symlinkSync('../.ENV', join(src, 'notes/innocent.md'))
    expect(action(cfg(), 'notes/innocent.md')?.action).toBe('denied')
  })
})

describe('r0-2 binary files are copied byte-identical', () => {
  const bytes = Buffer.from('89504e47ffd80080', 'hex')
  it('W-r0-2a apply preserves binary bytes', () => {
    put(src, 'notes/img.png', bytes)
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const out = readFileSync(join(vault, 'intelligence/alpha/img.png'))
    expect(out.toString('hex')).toBe(bytes.toString('hex'))
  })
  it('W-r0-2b CLI --apply preserves binary bytes', () => {
    put(src, 'notes/img.png', bytes)
    const p = join(tmp, 'c.json')
    writeFileSync(p, JSON.stringify({ source: src, vault, topics: { notes: 'alpha' } }))
    expect(run([p, '--apply'], () => {})).toBe(0)
    const out = readFileSync(join(vault, 'intelligence/alpha/img.png'))
    expect(out.toString('hex')).toBe(bytes.toString('hex'))
  })
  it('W-r0-2a-upd existing target with different bytes is planned update and overwritten', () => {
    put(src, 'notes/img.png', bytes)
    put(vault, 'intelligence/alpha/img.png', Buffer.from('00010203', 'hex'))
    const c = cfg()
    expect(action(c, 'notes/img.png')?.action).toBe('update')
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const out = readFileSync(join(vault, 'intelligence/alpha/img.png'))
    expect(out.toString('hex')).toBe(bytes.toString('hex'))
  })
  it('C-r0-2e CLI dry-run over a binary exits 0, names it, writes nothing', () => {
    put(src, 'notes/img.png', bytes)
    const dry = cli()
    expect(dry.code).toBe(0)
    expect(dry.text).toContain('notes/img.png')
    expect(vaultFiles()).toEqual([])
  })
  it('C-r0-2c text non-md file is still copied verbatim', () => {
    put(src, 'notes/d.txt', 'raw ünï\n')
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    expect(readFileSync(join(vault, 'intelligence/alpha/d.txt'), 'utf8')).toBe('raw ünï\n')
  })
  it('I-r0-2d re-run on identical binary reports skip (unchanged)', () => {
    put(src, 'notes/img.png', bytes)
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    expect(action(c, 'notes/img.png')?.action).toBe('skip')
  })
})

describe('r0-3 frontmatter carries mandatory topics', () => {
  it('W-r0-3a existing topics is kept, not demoted', () => {
    const out = normalizeFrontmatter({ topics: ['x'] }, { title: 't', date: '2020-01-01' })
    expect(out['topics']).toEqual(['x'])
    expect(Object.keys(out).some(k => k.includes('legacy_topics'))).toBe(false)
  })
  it('W-r0-3b imported note with topics survives apply without $legacy_topics', () => {
    put(src, 'notes/n.md', '---\ntopics: [ai]\n---\nbody')
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const { data } = splitFrontmatter(readFileSync(join(vault, 'intelligence/alpha/n.md'), 'utf8'))
    expect(data['topics']).toEqual(['ai'])
    expect(data['$legacy_topics']).toBeUndefined()
  })
  it('W-r0-3c imported note without topics gets the mapped topic', () => {
    put(src, 'notes/n.md', '---\ntitle: N\n---\nbody')
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const { data } = splitFrontmatter(readFileSync(join(vault, 'intelligence/alpha/n.md'), 'utf8'))
    expect(data['topics']).toEqual(['alpha'])
  })
  it('B-r0-3d note without any frontmatter gets the mapped topic', () => {
    put(src, 'notes/bare.md', 'no frontmatter\n')
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const { data } = splitFrontmatter(
      readFileSync(join(vault, 'intelligence/alpha/bare.md'), 'utf8'),
    )
    expect(data['topics']).toEqual(['alpha'])
  })
  it('W-r0-3f scalar topics: ai is kept exactly (not nested, dropped or duplicated)', () => {
    put(src, 'notes/n.md', '---\ntopics: ai\n---\nbody')
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const data = imported('intelligence/alpha/n.md')
    expect([['ai'], 'ai']).toContainEqual(data['topics'])
    expect(data['$legacy_topics']).toBeUndefined()
  })
  it('B-r0-3g empty or null topics falls back to the mapped topic', () => {
    for (const [n, fm] of [
      ['e', 'topics: []'],
      ['z', 'topics:'],
    ] as const) {
      put(src, `notes/${n}.md`, `---\n${fm}\n---\nbody`)
    }
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    for (const n of ['e', 'z']) {
      const data = imported(`intelligence/alpha/${n}.md`)
      expect(data['topics']).toEqual(['alpha'])
      expect(data['$legacy_topics']).toBeUndefined()
    }
  })
  it('W-r0-3h CLI --apply keeps source topics and fills mapped topic', () => {
    put(src, 'notes/a.md', '---\ntopics: [ai]\n---\nbody')
    put(src, 'notes/b.md', 'bare\n')
    expect(cli(['--apply']).code).toBe(0)
    expect(imported('intelligence/alpha/a.md')['topics']).toEqual(['ai'])
    expect(imported('intelligence/alpha/b.md')['topics']).toEqual(['alpha'])
  })
  it('C-r0-3e other mandatory keys and unknown-key legacy handling unchanged', () => {
    put(src, 'notes/n.md', '---\nauthor: bob\n---\nbody')
    const c = cfg()
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    const { data } = splitFrontmatter(readFileSync(join(vault, 'intelligence/alpha/n.md'), 'utf8'))
    expect(data).toMatchObject({ title: 'n', type: 'entity', $legacy_author: 'bob' })
    expect(data['created']).toBeDefined()
    expect(data['updated']).toBeDefined()
  })
})

describe('r0-4 deny-list is case-insensitive', () => {
  it('W-r0-4a upper/mixed-case secrets are denied', () => {
    for (const s of ['SERVER.PEM', 'Credentials-prod.json', '.ENV']) put(src, `notes/${s}`, 's')
    const c = cfg()
    for (const s of ['SERVER.PEM', 'Credentials-prod.json', '.ENV'])
      expect(action(c, `notes/${s}`)?.action).toBe('denied')
    applyPlan(buildPlan(c, nodeFsImpl), c, nodeFsImpl)
    expect(vaultFiles()).toEqual([])
  })
  it('B-r0-4b config deny glob also case-insensitive', () => {
    put(src, 'notes/Extra.SECRET', 's')
    expect(action(cfg({ deny: ['*.secret'] }), 'notes/Extra.SECRET')?.action).toBe('denied')
  })
  it('B-r0-4d directory-qualified config deny glob is case-insensitive', () => {
    put(src, 'notes/Private/x.md', 'p')
    expect(action(cfg({ deny: ['notes/private/**'] }), 'notes/Private/x.md')?.action).toBe('denied')
  })
  it('C-r0-4e include/exclude globs stay case-sensitive (pinned at base)', () => {
    put(src, 'notes/Readme.MD', 'r')
    put(src, 'notes/a.md', 'a')
    put(src, 'notes/Skip.MD', 's')
    const c = cfg({ include: ['**/*.md'] })
    expect(action(c, 'notes/Readme.MD')).toBeUndefined()
    expect(action(c, 'notes/a.md')?.action).toBe('create')
    const e = cfg({ exclude: ['**/*.md'] })
    expect(action(e, 'notes/a.md')).toBeUndefined()
    expect(action(e, 'notes/Skip.MD')?.action).toBe('create')
  })
  it('W-r0-4f CLI dry-run reports SERVER.PEM as denied and writes nothing', () => {
    put(src, 'notes/SERVER.PEM', 'k')
    const dry = cli()
    expect(dry.code).toBe(0)
    expect(dry.text).toMatch(/denied\s+notes\/SERVER\.PEM/)
    expect(vaultFiles()).toEqual([])
  })
  it('C-r0-4c ordinary names stay allowed', () => {
    expect(isDenied('notes/Readme.MD')).toBe(false)
    expect(isDenied('notes/environment.md')).toBe(false)
  })
})

describe('r0-5 dangling symlinks are skipped, not fatal', () => {
  it('W-r0-5a dangling symlink skipped, siblings planned', () => {
    put(src, 'notes/a.md', 'a')
    symlinkSync('nope.md', join(src, 'notes/broken.md'))
    const c = cfg()
    let plan: ReturnType<typeof buildPlan> | undefined
    expect(() => (plan = buildPlan(c, nodeFsImpl))).not.toThrow()
    const broken = plan?.entries.find(e => e.source === 'notes/broken.md')
    expect(broken?.action).toBe('skip')
    expect(broken?.reason).toMatch(/broken/i)
    expect(plan?.entries.find(e => e.source === 'notes/a.md')?.action).toBe('create')
  })
  it('W-r0-5b CLI exits 0 with a dangling symlink', () => {
    put(src, 'notes/a.md', 'a')
    symlinkSync('nope.md', join(src, 'notes/broken.md'))
    const p = join(tmp, 'c.json')
    writeFileSync(p, JSON.stringify({ source: src, vault, topics: { notes: 'alpha' } }))
    const out: string[] = []
    expect(run([p], s => out.push(s))).toBe(0)
    expect(out.join('\n')).toContain('notes/broken.md')
  })
  it('I-r0-5c dangling symlink beside a denied symlink: both handled', () => {
    put(src, '.env', 'S=1')
    mkdirSync(join(src, 'notes'))
    symlinkSync('../.env', join(src, 'notes/innocent.md'))
    symlinkSync('nope.md', join(src, 'notes/broken.md'))
    const c = cfg()
    expect(action(c, 'notes/innocent.md')?.action).toBe('denied')
    expect(action(c, 'notes/broken.md')?.action).toBe('skip')
    symlinkSync('loop.md', join(src, 'notes/loop.md'))
    let plan: ReturnType<typeof buildPlan> | undefined
    expect(() => (plan = buildPlan(c, nodeFsImpl))).not.toThrow()
    expect(plan?.entries.find(e => e.source === 'notes/innocent.md')?.action).toBe('denied')
    expect(plan?.entries.find(e => e.source === 'notes/loop.md')?.action).toBe('skip')
  })
  it('W-r0-5d self-referential symlink (ELOOP) is skipped, sibling planned', () => {
    put(src, 'notes/a.md', 'a')
    symlinkSync('loop.md', join(src, 'notes/loop.md'))
    const c = cfg()
    let plan: ReturnType<typeof buildPlan> | undefined
    expect(() => (plan = buildPlan(c, nodeFsImpl))).not.toThrow()
    expect(plan?.entries.find(e => e.source === 'notes/loop.md')?.action).toBe('skip')
    expect(plan?.entries.find(e => e.source === 'notes/a.md')?.action).toBe('create')
  })
})
