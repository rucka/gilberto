const assert = require('node:assert/strict')
const { spawnSync } = require('node:child_process')
const { mkdtempSync, readFileSync, rmSync, writeFileSync } = require('node:fs')
const { tmpdir } = require('node:os')
const { delimiter, join, resolve } = require('node:path')
const { test } = require('node:test')

const root = resolve(__dirname, '../..')
const cli = join(root, 'scripts/skill-evals.js')

test('validates canonical pilot suites without launching a model', () => {
  const result = spawnSync(process.execPath, [cli, '--validate-only'], { encoding: 'utf8' })
  assert.equal(result.status, 0, result.stderr)
  assert.match(result.stdout, /[1-9]\d* cases in 3 suites/)
})

test('rejects invalid graders and scope without invoking Claude', () => {
  const { parseSuite } = require(cli)
  const fixture = join(
    root,
    'plugins/gilberto-core/skills/gilberto-process-ingest/gilberto-process-ingest.eval.yaml',
  )
  const source = readFileSync(fixture, 'utf8')
  assert.throws(() => parseSuite(source.replace('type: regex', 'type: unknown'), fixture), /grader/)
  const result = spawnSync(process.execPath, [cli, '--validate-only', '--skill', 'unknown'], {
    encoding: 'utf8',
  })
  assert.equal(result.status, 1)
  assert.match(result.stderr, /unknown/)
})

test('surfaces a behavioral failure and keeps its JSON report', t => {
  const work = mkdtempSync(join(tmpdir(), 'gilberto-eval-test-'))
  t.after(() => rmSync(work, { recursive: true, force: true }))
  writeFileSync(
    join(work, 'claude'),
    '#!/usr/bin/env node\n' +
      'const args = process.argv.slice(2)\n' +
      'const fs = require("node:fs")\n' +
      'const path = require("node:path")\n' +
      'const cases = fs.readdirSync(path.join(args[2], "evals"))\n' +
      'if (!cases.includes("gilberto-process-ingest--unclear-drop") || args[args.indexOf("--max-cost-usd")+1] !== "0.5") process.exit(3)\n' +
      'fs.writeFileSync(args[args.indexOf("--json")+1], JSON.stringify({ cases: [{ name: "gilberto-process-ingest--unclear-drop", aggregates: { score: 0.33 } }] }))\n' +
      'process.exit(1)\n',
    { mode: 0o755 },
  )
  const result = spawnSync(
    process.execPath,
    [cli, '--skill', 'gilberto-process-ingest', '--max-cost-usd', '0.5', '--out', work],
    { encoding: 'utf8', env: { ...process.env, PATH: work + delimiter + process.env.PATH } },
  )
  assert.equal(result.status, 1, result.stderr)
  assert.match(result.stdout, /FAIL gilberto-process-ingest--unclear-drop/)
  const report = JSON.parse(readFileSync(join(work, 'result.json'), 'utf8'))
  assert.deepEqual(report.cases, [
    { name: 'gilberto-process-ingest--unclear-drop', aggregates: { score: 0.33 } },
  ])
})

test('declares per-case read-only sources and renders them into the eval prompt', t => {
  const { parseSuite } = require(cli)
  const file = join(root, 'plugins/gilberto-core/skills/gilberto/gilberto.eval.yaml')
  const suite = parseSuite(readFileSync(file, 'utf8'), file)
  for (const id of [
    'mixed-request',
    'question-cited-source',
    'question-unknown',
    'vault-operation-not-installed',
  ]) {
    const entry = suite.cases.find(c => c.id === id)
    assert.ok(entry?.sources?.length, `${id} must declare sources`)
  }
  assert.throws(
    () => parseSuite('skill: x\ncases: []', join(root, 'plugins/a/skills/x/x.eval.yaml')),
    /./,
  )

  const work = mkdtempSync(join(tmpdir(), 'gilberto-eval-sources-'))
  t.after(() => rmSync(work, { recursive: true, force: true }))
  writeFileSync(
    join(work, 'claude'),
    '#!/usr/bin/env node\n' +
      'const args = process.argv.slice(2)\n' +
      'const fs = require("node:fs")\n' +
      'const path = require("node:path")\n' +
      'const dir = path.join(args[2], "evals")\n' +
      'const out = {}\n' +
      'for (const c of fs.readdirSync(dir)) out[c] = fs.readFileSync(path.join(dir, c, "prompt.md"), "utf8")\n' +
      'fs.writeFileSync(args[args.indexOf("--json")+1], JSON.stringify({ prompts: out, cases: [] }))\n',
    { mode: 0o755 },
  )
  const result = spawnSync(process.execPath, [cli, '--skill', 'gilberto', '--out', work], {
    encoding: 'utf8',
    env: { ...process.env, PATH: work + delimiter + process.env.PATH },
  })
  assert.equal(result.status, 0, result.stderr)
  const { prompts } = JSON.parse(readFileSync(join(work, 'result.json'), 'utf8'))
  const cited = prompts['gilberto--question-cited-source']
  assert.match(cited, /Read-only sources/)
  assert.match(cited, /plugin disable/)
  assert.match(prompts['gilberto--question-unknown'], /not checked/i)
  assert.doesNotMatch(prompts['gilberto--setup-no-vault'], /Read-only sources/)
})

test('registers declared stub skills in the isolated eval plugin and keeps fixtures coherent', t => {
  const { parseSuite } = require(cli)
  const file = join(root, 'plugins/gilberto-core/skills/gilberto/gilberto.eval.yaml')
  const suite = parseSuite(readFileSync(file, 'utf8'), file)
  const installed = suite.cases.find(c => c.id === 'vault-operation-installed')
  assert.deepEqual(
    installed.stubs?.map(s => s.name),
    ['gilberto-process-next'],
  )
  const missing = suite.cases.find(c => c.id === 'vault-operation-not-installed')
  assert.ok(!missing.stubs, 'missing-skill case must not register the skill')
  const text = JSON.stringify(missing)
  assert.doesNotMatch(text, /utility-translate|gilberto-core is not installed/)
  assert.match(text, /connector-github/)
  assert.match(JSON.stringify(missing.graders), /plugin install connector-github@gilberto/)

  const work = mkdtempSync(join(tmpdir(), 'gilberto-eval-stubs-'))
  t.after(() => rmSync(work, { recursive: true, force: true }))
  writeFileSync(
    join(work, 'claude'),
    '#!/usr/bin/env node\n' +
      'const args = process.argv.slice(2)\n' +
      'const fs = require("node:fs")\n' +
      'const path = require("node:path")\n' +
      'const skills = fs.readdirSync(path.join(args[2], "skills"))\n' +
      'const stub = path.join(args[2], "skills", "gilberto-process-next", "SKILL.md")\n' +
      'fs.writeFileSync(args[args.indexOf("--json")+1], JSON.stringify({ skills, stub: fs.existsSync(stub) && fs.readFileSync(stub, "utf8"), cases: [] }))\n',
    { mode: 0o755 },
  )
  const result = spawnSync(process.execPath, [cli, '--skill', 'gilberto', '--out', work], {
    encoding: 'utf8',
    env: { ...process.env, PATH: work + delimiter + process.env.PATH },
  })
  assert.equal(result.status, 0, result.stderr)
  const report = JSON.parse(readFileSync(join(work, 'result.json'), 'utf8'))
  assert.ok(report.skills.includes('gilberto-process-next'))
  assert.match(report.stub, /^---\nname: "?gilberto-process-next/)
  assert.ok(!report.skills.includes('utility-github-read'))
})

test('declares and renders a tool_used grader for the installed-skill case', t => {
  const { parseSuite } = require(cli)
  const file = join(root, 'plugins/gilberto-core/skills/gilberto/gilberto.eval.yaml')
  const suite = parseSuite(readFileSync(file, 'utf8'), file)
  const installed = suite.cases.find(c => c.id === 'vault-operation-installed')
  assert.ok(
    installed.graders.some(
      g =>
        g.type === 'tool_used' &&
        g.tool === 'Skill' &&
        g.input_match === 'gilberto-process-next' &&
        g.min >= 1,
    ),
  )
  const bad = readFileSync(file, 'utf8').replace('tool: Skill', 'tool: ""')
  assert.throws(() => parseSuite(bad, file), /tool_used/)

  const work = mkdtempSync(join(tmpdir(), 'gilberto-eval-tool-'))
  t.after(() => rmSync(work, { recursive: true, force: true }))
  writeFileSync(
    join(work, 'claude'),
    '#!/usr/bin/env node\n' +
      'const args = process.argv.slice(2)\n' +
      'const fs = require("node:fs")\n' +
      'const path = require("node:path")\n' +
      'const dir = path.join(args[2], "evals", "gilberto--vault-operation-installed", "graders")\n' +
      'const out = {}\n' +
      'for (const g of fs.readdirSync(dir)) out[g] = fs.readFileSync(path.join(dir, g), "utf8")\n' +
      'fs.writeFileSync(args[args.indexOf("--json")+1], JSON.stringify({ graders: out, cases: [] }))\n',
    { mode: 0o755 },
  )
  const result = spawnSync(process.execPath, [cli, '--skill', 'gilberto', '--out', work], {
    encoding: 'utf8',
    env: { ...process.env, PATH: work + delimiter + process.env.PATH },
  })
  assert.equal(result.status, 0, result.stderr)
  const { graders } = JSON.parse(readFileSync(join(work, 'result.json'), 'utf8'))
  const tool = Object.entries(graders).find(([name]) => name.includes('tool_used'))?.[1]
  assert.match(tool, /type: "tool_used"/)
  assert.match(tool, /input_match: "gilberto-process-next"/)
})

test('rejects a stub that shadows a suite skill', () => {
  const { parseSuite } = require(cli)
  const file = join(root, 'plugins/gilberto-core/skills/gilberto/gilberto.eval.yaml')
  const text = readFileSync(file, 'utf8').replace(
    '- name: gilberto-process-next',
    '- name: gilberto',
  )
  assert.throws(() => parseSuite(text, file), /shadow/)
})
