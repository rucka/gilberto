// pnpm release <pre|rc|final> [--version X.Y.Z] [--dry-run]: print the release plan, dispatch version.yml.
// Same plan() as CI (release-plan.js); CI stays authoritative.
const { execFileSync, spawnSync } = require('node:child_process')
const { readdirSync, readFileSync } = require('node:fs')
const { join, resolve } = require('node:path')
const { plan } = require('./release-plan.js')

const USAGE = 'Usage: pnpm release <pre|rc|final> [--version X.Y.Z] [--dry-run]'
const RANK = { patch: 1, minor: 2, major: 3 }

function parseBumps(texts) {
  let best = null
  for (const t of texts) {
    const fm = /^---\r?\n([\s\S]*?)\r?\n---/.exec(t)
    if (!fm) continue
    for (const m of fm[1].matchAll(/^\s*['"]?[^:'"]+['"]?\s*:\s*(major|minor|patch)\s*$/gm))
      if (!best || RANK[m[1]] > RANK[best]) best = m[1]
  }
  return best
}

function nextBase(version, bump) {
  const [ma, mi, pa] = version.split('.').map(Number)
  if (bump === 'major') return `${ma + 1}.0.0`
  if (bump === 'minor') return `${ma}.${mi + 1}.0`
  return `${ma}.${mi}.${pa + 1}`
}

function buildPlan({ channel, version, bump, override, tags }) {
  if (override !== undefined && !/^\d+\.\d+\.\d+$/.test(override))
    return { ok: false, reason: `--version '${override}' is not X.Y.Z` }
  if (override === undefined && !bump)
    return { ok: false, reason: 'no pending changesets and no --version' }
  const base = override ?? nextBase(version, bump)
  try {
    const p = plan(channel, base, tags)
    const args = ['workflow', 'run', 'version.yml', '-f', `channel=${channel}`]
    if (override !== undefined) args.push('-f', `version=${override}`)
    return {
      ok: true,
      line: `Release ${p.tag} (${channel}, base ${base}) → npm ${p.distTag}`,
      args,
    }
  } catch (e) {
    return { ok: false, reason: e.message }
  }
}

function parseArgs(argv) {
  const o = { dryRun: false }
  const rest = [...argv]
  while (rest.length) {
    const a = rest.shift()
    if (a === '--dry-run') o.dryRun = true
    else if (a === '--version') {
      o.override = rest.shift()
      if (!o.override) return null
    } else if (a.startsWith('--version=')) o.override = a.slice(10)
    else if (a.startsWith('-') || o.channel) return null
    else o.channel = a
  }
  return ['pre', 'rc', 'final'].includes(o.channel) ? o : null
}

function run(argv, deps) {
  const o = parseArgs(argv)
  if (!o) {
    deps.error(USAGE)
    return 1
  }
  if (!deps.atOriginMain()) {
    deps.error('Refused: HEAD is not origin/main (CI releases main): checkout and pull main')
    return 1
  }
  if (!deps.clean()) {
    deps.error('Refused: working tree is not clean (CI plans from main): commit or stash changes')
    return 1
  }
  const bump = parseBumps(deps.changesets)
  const p = buildPlan({
    channel: o.channel,
    version: deps.version,
    bump,
    override: o.override,
    tags: deps.tags,
  })
  if (!p.ok) {
    deps.error(`Refused: ${p.reason}`)
    return 1
  }
  deps.log(p.line)
  if (o.dryRun) {
    deps.log('Dry run: nothing dispatched')
    return 0
  }
  if (!deps.authed()) {
    deps.error('gh missing or not authenticated: install gh and run "gh auth login"')
    return 1
  }
  if (deps.gh(p.args) !== 0) {
    deps.error('gh workflow run failed')
    return 1
  }
  deps.log('Dispatched version.yml')
  return 0
}

function realDeps(root) {
  const git = (...a) => execFileSync('git', a, { cwd: root, encoding: 'utf8' })
  const hasOrigin = git('remote').split('\n').includes('origin')
  // Only tags on origin count; no origin -> local tags.
  const tags = (
    hasOrigin
      ? git('ls-remote', '--tags', '--refs', 'origin', 'v*')
          .split('\n')
          .map(l => l.split('refs/tags/')[1])
      : git('tag', '--list', 'v*').split('\n')
  ).filter(Boolean)
  const dir = join(root, '.changeset')
  const atOriginMain = () => {
    if (!hasOrigin) return true
    git('fetch', '--quiet', 'origin', 'main')
    return git('rev-parse', 'HEAD').trim() === git('rev-parse', 'origin/main').trim()
  }
  const clean = () => git('status', '--porcelain').trim() === ''
  return {
    atOriginMain,
    clean,
    version: JSON.parse(readFileSync(join(root, 'apps/cli/package.json'), 'utf8')).version,
    changesets: readdirSync(dir)
      .filter(f => f.endsWith('.md') && f !== 'README.md')
      .map(f => readFileSync(join(dir, f), 'utf8')),
    tags,
    authed: () => spawnSync('gh', ['auth', 'status'], { cwd: root, stdio: 'ignore' }).status === 0,
    gh: args => spawnSync('gh', args, { cwd: root, stdio: 'inherit' }).status ?? 1,
    log: s => console.log(s),
    error: s => console.error(s),
  }
}

module.exports = { parseBumps, nextBase, buildPlan, run, realDeps, USAGE }

if (require.main === module) {
  const argv = process.argv.slice(2)
  if (!parseArgs(argv)) {
    console.error(USAGE)
    process.exit(1)
  }
  try {
    process.exit(run(argv, realDeps(resolve(__dirname, '..'))))
  } catch (e) {
    console.error(`Error: ${e.message}`)
    process.exit(1)
  }
}
