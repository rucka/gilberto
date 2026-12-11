import { spawnSync } from 'node:child_process'
import { chmodSync, existsSync, mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { tmpdir } from 'node:os'
import { delimiter, dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../../..')
const require = createRequire(import.meta.url)
const { checkReleaseConfig, checkEngines } = require(join(root, 'scripts/release-check.js')) as {
  checkReleaseConfig: (c: unknown, preExists: boolean) => string[]
  checkEngines: (m: unknown) => string[]
}
const { plan } = require(join(root, 'scripts/release-plan.js')) as {
  plan: (
    channel: string,
    base: string,
    tags: string[],
  ) => { version: string; tag: string; distTag: string; prerelease: boolean }
}
const readJson = (p: string): Record<string, unknown> =>
  JSON.parse(readFileSync(join(root, p), 'utf8')) as Record<string, unknown>
const config = readJson('.changeset/config.json')
const preExists = existsSync(join(root, '.changeset/pre.json'))
const { extractNotes } = require(join(root, 'scripts/release-notes.js')) as {
  extractNotes: (changelog: string, version: string) => string | null
}
const PKGS = ['gilberto', '@foomakers/gilberto-vault-bootstrap']

describe('release config (AC2/AC3, r0-4)', () => {
  it('real config passes', () => expect(checkReleaseConfig(config, preExists)).toEqual([]))
  it.each([
    ['fixed empty', { ...config, fixed: [] }, false],
    ['fixed partial', { ...config, fixed: [['gilberto']] }, false],
    ['fixed split', { ...config, fixed: [['gilberto'], [PKGS[1]]] }, false],
    ['changesets pre mode', config, true],
  ])('%s fails', (_n, c, p) => expect(checkReleaseConfig(c, p).length).toBeGreaterThan(0))
})

describe('release plan (channels pre/rc/final)', () => {
  it.each([
    ['pre', [], '0.1.0-pre.0', 'next'],
    ['pre', ['v0.1.0-pre.0', 'v0.1.0-pre.1'], '0.1.0-pre.2', 'next'],
    ['rc', ['v0.1.0-pre.3'], '0.1.0-rc.0', 'next'],
    ['final', ['v0.1.0-rc.1'], '0.1.0', 'latest'],
    ['pre', ['v0.0.9', 'v0.1.0-pre.0'], '0.1.0-pre.1', 'next'],
  ])('%s over %j -> %s on %s', (ch, tags, version, distTag) =>
    expect(plan(ch, '0.1.0', tags)).toEqual({
      version,
      tag: `v${version}`,
      distTag,
      prerelease: distTag === 'next',
    }),
  )
  it.each([
    ['unknown channel', 'beta', '0.1.0', []],
    ['backward rc->pre', 'pre', '0.1.0', ['v0.1.0-rc.0']],
    ['base already final', 'pre', '0.1.0', ['v0.1.0']],
    ['base below last final', 'final', '0.1.0', ['v0.2.0']],
    ['base not semver', 'final', '0.1', []],
  ])('%s throws', (_n, ch, base, tags) => expect(() => plan(ch, base, tags)).toThrow())
})

describe('engines (r0-3)', () => {
  it.each(['apps/cli/package.json', 'packages/vault-bootstrap/package.json'])(
    '%s declares node >=22.12.0',
    f => expect(checkEngines(readJson(f))).toEqual([]),
  )
  it.each([{}, { engines: { node: '>=20' } }])('rejects %j', m =>
    expect(checkEngines(m).length).toBeGreaterThan(0),
  )
})

// The npm stub records the exact tarballs sent to the registry and their assigned dist-tags.
function runPublish(
  state: Record<string, Record<string, string>>,
  setLatest = '',
  version = '0.1.0-pre.0',
  missingArtifact = false,
) {
  const dir = mkdtempSync(join(tmpdir(), 'publish-'))
  const stateFile = join(dir, 'state.json')
  writeFileSync(stateFile, JSON.stringify(state))
  const artifacts = [`gilberto-${version}.tgz`, `foomakers-gilberto-vault-bootstrap-${version}.tgz`]
  for (const name of missingArtifact ? artifacts.slice(0, 1) : artifacts) {
    writeFileSync(join(dir, name), '')
  }
  const npm = `#!/usr/bin/env node
const fs=require('fs');const path=require('path');const f=process.env.STUB_STATE;
const s=JSON.parse(fs.readFileSync(f));const [command,spec,field]=process.argv.slice(2);
if(command==='publish'){
  const name=path.basename(spec).startsWith('foomakers-')?'@foomakers/gilberto-vault-bootstrap':'gilberto';
  fs.appendFileSync(f+'.log',process.argv.slice(2).join(' ')+'\\n');
  const tag=process.argv[process.argv.indexOf('--tag')+1];
  s[name]=s[name]||{};s[name][tag]=process.env.STUB_VERSION;s[name]['v:'+process.env.STUB_VERSION]='1';
  if(process.env.STUB_SET_LATEST)s[name].latest=process.env.STUB_SET_LATEST;
  fs.writeFileSync(f,JSON.stringify(s));process.exit(0);
}
const at=spec.lastIndexOf('@');
if(field==='version'){const [n,v]=[spec.slice(0,at),spec.slice(at+1)];if(s[n]&&s[n]['v:'+v])console.log(v);process.exit(0)}
const t=(s[spec]||{})[field.replace('dist-tags.','')];if(t)console.log(t)`
  writeFileSync(join(dir, 'npm'), npm)
  chmodSync(join(dir, 'npm'), 0o755)
  const r = spawnSync('node', [join(root, 'scripts/publish.js'), version, dir], {
    cwd: root,
    encoding: 'utf8',
    env: {
      ...process.env,
      PATH: dir + delimiter + process.env['PATH'],
      STUB_STATE: stateFile,
      STUB_SET_LATEST: setLatest,
      STUB_VERSION: version,
    },
  })
  let log = ''
  try {
    log = readFileSync(stateFile + '.log', 'utf8')
  } catch {
    /* not called */
  }
  return { status: r.status, log }
}

describe('publish (r0-1/r0-2)', () => {
  it('final publishes both on latest', () => {
    const { status, log } = runPublish({}, '', '0.1.0')
    expect(status).toBe(0)
    expect(log.trim().split('\n')).toEqual([
      expect.stringMatching(/foomakers-gilberto-vault-bootstrap-0\.1\.0\.tgz --tag latest/),
      expect.stringMatching(/gilberto-0\.1\.0\.tgz --tag latest/),
    ])
  })
  it('prerelease publishes both with --tag next --access public, exit 0', () => {
    const { status, log } = runPublish({})
    expect(status).toBe(0)
    expect(log).toMatch(/publish/)
    expect(log).toMatch(/--tag next/)
    expect(log).toMatch(/--access public/)
    expect(log).not.toMatch(/changeset/)
  })
  it('fails before publishing if either release artifact is missing', () => {
    const { status, log } = runPublish({}, '', '0.1.0-pre.0', true)
    expect(status).not.toBe(0)
    expect(log).toBe('')
  })
  it('fails when latest is moved', () => {
    const state = Object.fromEntries(PKGS.map(n => [n, { latest: '0.0.9' }]))
    expect(runPublish(state, '0.1.0-pre.0').status).not.toBe(0)
  })
  it('fails without publishing when version already exists', () => {
    const state = { gilberto: { 'v:0.1.0-pre.0': '1' } }
    const { status, log } = runPublish(state)
    expect(status).not.toBe(0)
    expect(log).toBe('')
  })
  it('release.yml uses publish.js, not changeset publish', () => {
    const wf = readFileSync(join(root, '.github/workflows/release.yml'), 'utf8')
    expect(wf).toMatch(/node scripts\/publish\.js/)
    expect(wf).not.toMatch(/changeset publish/)
  })
  it('version.yml is dispatch-only (a merge never releases)', () => {
    const wf = readFileSync(join(root, '.github/workflows/version.yml'), 'utf8')
    expect(wf).toMatch(/workflow_dispatch/)
    expect(wf).not.toMatch(/^\s*push:/m)
  })
})

const CHANGELOG = `# gilberto

## 0.2.0

### Minor Changes

- feat b

## 0.2.0-pre.0

- pre note

## 0.1.0

### Patch Changes

- last note
`

describe('release notes extractor (AC1/AC2)', () => {
  it('returns the section body up to the next heading', () => {
    const n = extractNotes(CHANGELOG, '0.2.0')
    expect(n).toContain('feat b')
    expect(n).not.toContain('pre note')
    expect(n).not.toMatch(/^## /m)
  })
  it('does not confuse a version with its prerelease', () =>
    expect(extractNotes(CHANGELOG, '0.2.0-pre.0')).toMatch(/^- pre note$/m))
  it('returns the last section to end of file', () =>
    expect(extractNotes(CHANGELOG, '0.1.0')).toContain('last note'))
  it('returns null when the section is missing', () => {
    expect(extractNotes(CHANGELOG, '0.3.0')).toBeNull()
    expect(extractNotes(CHANGELOG, '0.2')).toBeNull()
    expect(extractNotes('', '0.1.0')).toBeNull()
  })
  it('CLI prints the section, exit 1 when missing', () => {
    const dir = mkdtempSync(join(tmpdir(), 'notes-'))
    const f = join(dir, 'CHANGELOG.md')
    writeFileSync(f, CHANGELOG)
    const run = (v: string) =>
      spawnSync('node', [join(root, 'scripts/release-notes.js'), v, f], { encoding: 'utf8' })
    const ok = run('0.1.0')
    expect(ok.status).toBe(0)
    expect(ok.stdout).toContain('last note')
    expect(run('9.9.9').status).toBe(1)
  })
})

it('pre-push isolates Git fixtures from the repository being pushed', () => {
  const dir = mkdtempSync(join(tmpdir(), 'release-hook-'))
  const pnpm = join(dir, 'pnpm')
  writeFileSync(pnpm, '#!/bin/sh\n[ -z "$GIT_DIR" ] && [ -z "$GIT_WORK_TREE" ]\n')
  chmodSync(pnpm, 0o755)
  const result = spawnSync('sh', [join(root, '.husky/pre-push')], {
    cwd: root,
    env: {
      ...process.env,
      PATH: dir + delimiter + process.env['PATH'],
      GIT_DIR: '.git',
      GIT_WORK_TREE: root,
    },
  })
  expect(result.status).toBe(0)
})

describe('release workflows (AC1-AC5)', () => {
  const wf = (n: string) => readFileSync(join(root, '.github/workflows', n), 'utf8')
  const release = wf('release.yml')
  const deploy = wf('deploy-website.yml')
  const jobBlock = (y: string, job: string) => {
    const m = new RegExp(`^  ${job}:\\n([\\s\\S]*?)(?=^  \\S|(?![\\s\\S]))`, 'm').exec(y)
    return m?.[1] ?? ''
  }
  it('provisions Python, uv and Chromium before running the release quality gate', () => {
    const releaseJob = jobBlock(release, 'release')
    const beforeGate = releaseJob.split('run: pnpm quality-gate:ci')[0]
    expect(releaseJob).toContain('run: pnpm quality-gate:ci')
    expect(beforeGate).toContain('uses: actions/setup-python@')
    expect(beforeGate).toContain('uses: astral-sh/setup-uv@')
    expect(beforeGate).toContain('playwright install --with-deps chromium')
  })
  it('smokes the release artifacts before passing them to npm publication', () => {
    const releaseJob = jobBlock(release, 'release')
    expect(releaseJob).toMatch(/node scripts\/pack-check\.js[^\n]*release-packages/)
    expect(releaseJob).toMatch(
      /smoke-release-artifacts\.sh[\s\S]*node scripts\/publish\.js[^\n]*release-packages/,
    )
  })
  it('release uses the changelog notes file, falling back to generate-notes with a warning', () => {
    expect(release).toMatch(/node scripts\/release-notes\.js/)
    expect(release).toMatch(/--notes-file/)
    expect(release).toMatch(/--generate-notes/)
    expect(release).toMatch(/::warning::[^\n]*notes/i)
  })
  it('release exposes the prerelease output', () =>
    expect(jobBlock(release, 'release')).toMatch(
      /prerelease: \$\{\{ steps\.version\.outputs\.prerelease \}\}/,
    ))
  it('deploy-website job needs release, published and final only, reusable call', () => {
    const j = jobBlock(release, 'deploy-website')
    expect(j).toMatch(/needs: release/)
    expect(j).toMatch(/needs\.release\.outputs\.published == 'true'/)
    expect(j).toMatch(/needs\.release\.outputs\.prerelease == 'false'/)
    expect(j).toMatch(/uses: \.\/\.github\/workflows\/deploy-website\.yml/)
    expect(j).toMatch(/secrets: inherit/)
    expect(j).toMatch(/deployments: write/)
  })
  it('deploy-website.yml keeps manual dispatch, adds workflow_call and stays gated on main', () => {
    expect(deploy).toMatch(/^\s+workflow_dispatch:/m)
    expect(deploy).toMatch(/^\s+workflow_call:/m)
    expect(deploy).toMatch(/WEBSITE_DEPLOY_ENABLED == 'true'/)
    expect(deploy).toMatch(/refs\/heads\/main/)
  })
})
