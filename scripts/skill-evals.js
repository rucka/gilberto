const { execFileSync, spawnSync } = require('node:child_process')
const {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} = require('node:fs')
const { tmpdir } = require('node:os')
const { basename, dirname, join, relative, resolve, sep } = require('node:path')
const { parseArgs } = require('node:util')
const { parse } = require('yaml')

const root = resolve(__dirname, '..')
const plugins = join(root, 'plugins')
const suiteFile = /\.eval\.ya?ml$/
const slug = /^[a-z0-9][a-z0-9-]*$/
const nonempty = value => typeof value === 'string' && value.trim().length > 0

function parseSuite(text, file) {
  function check(condition, message) {
    if (!condition) throw Error(`${file}: ${message}`)
  }
  const suite = parse(text)
  check(
    nonempty(suite?.skill) && slug.test(suite.skill) && Array.isArray(suite.cases),
    'expected skill and cases',
  )
  check(
    suite.skill === basename(dirname(file)) &&
      basename(file).replace(suiteFile, '') === suite.skill,
    'suite, skill directory and filename must use the same name',
  )
  const ids = new Set()
  for (const entry of suite.cases) {
    check(
      nonempty(entry?.id) && slug.test(entry.id) && !ids.has(entry.id),
      'case IDs must be unique slugs',
    )
    ids.add(entry.id)
    check(['trigger', 'non-trigger', 'behavior'].includes(entry.kind), `${entry.id}: invalid kind`)
    check(nonempty(entry.prompt), `${entry.id}: missing prompt`)
    check(!('vault' in entry) || nonempty(entry.vault), `${entry.id}: invalid vault snapshot`)
    check(
      !('sources' in entry) ||
        (Array.isArray(entry.sources) &&
          entry.sources.length &&
          entry.sources.every(source => nonempty(source?.name) && nonempty(source?.content))),
      `${entry.id}: sources need a name and content`,
    )
    check(
      !('stubs' in entry) ||
        (Array.isArray(entry.stubs) &&
          entry.stubs.length &&
          entry.stubs.every(stub => slug.test(stub?.name) && nonempty(stub?.description))),
      `${entry.id}: stubs need a slug name and description`,
    )
    check(
      !entry.stubs?.some(stub => stub.name === suite.skill),
      `${entry.id}: stub must not shadow the suite skill`,
    )
    check(
      Array.isArray(entry.graders) && entry.graders.length,
      `${entry.id}: needs an outcome grader`,
    )
    let seenJudge = false
    for (const grader of entry.graders) {
      if (grader?.type === 'regex') {
        check(!seenJudge && nonempty(grader.pattern), `${entry.id}: invalid regex grader or order`)
        try {
          new RegExp(grader.pattern, grader.flags ?? 'i')
        } catch {
          check(false, `${entry.id}: invalid regex grader pattern or flags`)
        }
      } else if (grader?.type === 'tool_used') {
        check(
          !seenJudge &&
            entry.kind === 'behavior' &&
            nonempty(grader.tool) &&
            nonempty(grader.input_match) &&
            Number.isInteger(grader.min) &&
            grader.min >= 0,
          `${entry.id}: invalid tool_used grader or order`,
        )
      } else {
        check(grader?.type === 'llm' && nonempty(grader.criteria), `${entry.id}: invalid grader`)
        seenJudge = true
      }
    }
  }
  for (const kind of ['trigger', 'non-trigger']) {
    check(
      suite.cases.some(entry => entry.kind === kind),
      `missing a ${kind} case`,
    )
  }
  return suite
}

function discover() {
  const names = new Set()
  return readdirSync(plugins, { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile() && suiteFile.test(entry.name))
    .map(entry => join(entry.parentPath, entry.name))
    .sort()
    .map(file => {
      const folder = dirname(file)
      const location = relative(plugins, folder).split(sep)
      const source = join(folder, 'SKILL.md')
      if (location.length !== 3 || location[1] !== 'skills' || !existsSync(source)) {
        throw Error(`${relative(root, file)}: colocate the suite with its SKILL.md`)
      }
      const skill = readFileSync(source, 'utf8')
      const suite = parseSuite(readFileSync(file, 'utf8'), file)
      const header = /^---\r?\n([\s\S]*?)\r?\n---/.exec(skill)?.[1] ?? ''
      if (parse(header)?.name !== suite.skill || names.has(suite.skill)) {
        throw Error(`${relative(root, file)}: skill name must match frontmatter and be unique`)
      }
      names.add(suite.skill)
      return { ...suite, folder, skillContent: skill }
    })
}

function changedFiles(base) {
  const git = (...args) =>
    execFileSync('git', args, { cwd: root, encoding: 'utf8' }).split('\0').filter(Boolean)
  const mergeBase = execFileSync('git', ['merge-base', base, 'HEAD'], {
    cwd: root,
    encoding: 'utf8',
  }).trim()
  return [
    ...git('diff', '--name-only', '-z', mergeBase, '--', 'plugins'),
    ...git('ls-files', '--others', '--exclude-standard', '-z', '--', 'plugins'),
  ].map(file => join(root, file))
}

function write(file, content) {
  mkdirSync(dirname(file), { recursive: true })
  writeFileSync(file, content)
}

function writeMatter(file, metadata, body = '') {
  // JSON scalars and arrays are valid YAML, including when a pattern needs escaping.
  const header = Object.entries(metadata).map(([key, value]) => `${key}: ${JSON.stringify(value)}`)
  write(file, `---\n${header.join('\n')}\n---\n\n${body.trim()}\n`)
}

function render(plugin, suites, runs) {
  write(
    join(plugin, '.claude-plugin/plugin.json'),
    JSON.stringify({ name: 'gilberto-skill-evals', version: '0.0.0' }),
  )
  for (const suite of suites) {
    write(join(plugin, 'skills', suite.skill, 'SKILL.md'), suite.skillContent)
    for (const entry of suite.cases) {
      const name = `${suite.skill}--${entry.id}`
      const folder = join(plugin, 'evals', name)
      const vault = entry.vault ? `\n\nSynthetic vault snapshot:\n\n${entry.vault}` : ''
      const sources = entry.sources
        ? '\n\nRead-only sources (declared fixtures; the only sources available in this run). ' +
          'A source not listed here, including the docs site, is not available: report it as not checked, never as checked.\n\n' +
          entry.sources.map(source => `### ${source.name}\n\n${source.content.trim()}`).join('\n\n')
        : ''
      for (const stub of entry.stubs ?? []) {
        // Safe stub: the owning skill is really registered, but only acknowledges the handover.
        writeMatter(
          join(plugin, 'skills', stub.name, 'SKILL.md'),
          { name: stub.name, description: stub.description },
          `Eval stub for ${stub.name}. Reply only "stub ${stub.name} invoked" and do nothing else.`,
        )
      }
      writeMatter(
        join(folder, 'prompt.md'),
        {
          name,
          runs,
          max_turns: 5,
          timeout_seconds: 75,
          allowed_tools: ['Read', 'Glob', 'Grep', 'Skill'],
        },
        entry.prompt + vault + sources,
      )
      entry.graders.forEach((grader, i) => {
        const { criteria, ...metadata } = grader
        writeMatter(join(folder, 'graders', `${i + 1}-${grader.type}.md`), metadata, criteria)
      })
      if (entry.kind !== 'behavior') {
        const trigger = entry.kind === 'trigger'
        writeMatter(join(folder, 'graders', 'routing.md'), {
          type: 'tool_used',
          tool: 'Skill',
          input_match: suite.skill,
          min: trigger ? 1 : 0,
          max: trigger ? 99 : 0,
        })
      }
    }
  }
}

function main(args) {
  const { values } = parseArgs({
    args,
    options: {
      'validate-only': { type: 'boolean' },
      changed: { type: 'boolean' },
      base: { type: 'string', default: 'origin/main' },
      skill: { type: 'string', multiple: true, default: [] },
      runs: { type: 'string', default: '3' },
      threshold: { type: 'string', default: '0.8' },
      'max-cost-usd': { type: 'string', default: '5' },
      model: { type: 'string', default: 'haiku' },
      out: { type: 'string' },
    },
  })
  const runs = Number(values.runs)
  const threshold = Number(values.threshold)
  const budget = Number(values['max-cost-usd'])
  if (
    !Number.isInteger(runs) ||
    runs < 1 ||
    !nonempty(values.threshold) ||
    !Number.isFinite(threshold) ||
    threshold < 0 ||
    threshold > 1 ||
    !Number.isFinite(budget) ||
    budget <= 0
  ) {
    throw Error('Expected positive runs and budget and a threshold from 0 to 1')
  }
  let suites = discover()
  if (!suites.length) throw Error('No skill eval suites found')
  for (const skill of values.skill) {
    if (!suites.some(suite => suite.skill === skill)) throw Error(`Unknown eval suite: ${skill}`)
  }
  if (values.skill.length) suites = suites.filter(suite => values.skill.includes(suite.skill))
  if (values.changed) {
    const changed = changedFiles(values.base)
    suites = suites.filter(suite => changed.some(file => file.startsWith(suite.folder + sep)))
  }
  if (!suites.length) {
    console.log('No suite for changed skills')
    return 0
  }
  const cases = suites.reduce((sum, suite) => sum + suite.cases.length, 0)
  console.log(`Validated ${cases} cases in ${suites.length} suites`)
  if (values['validate-only']) return 0

  const out = values.out
    ? resolve(values.out)
    : mkdtempSync(join(tmpdir(), 'gilberto-eval-results-'))
  const plugin = mkdtempSync(join(tmpdir(), 'gilberto-eval-plugin-'))
  try {
    mkdirSync(out, { recursive: true })
    render(plugin, suites, runs)
    const result = spawnSync(
      'claude',
      [
        'plugin',
        'eval',
        plugin,
        '--trust-plugin',
        '--no-publish',
        '--no-scaffold',
        '--ablation',
        'none',
        '--model',
        values.model,
        '--judge-model',
        'sonnet',
        '--max-cost-usd',
        String(budget),
        '--threshold',
        String(threshold),
        '--json',
        join(out, 'result.json'),
        '--report',
        join(out, 'report.html'),
        '--output-dir',
        out,
      ],
      { cwd: plugin, stdio: 'inherit' },
    )
    if (result.error) {
      if (result.error.code === 'ENOENT')
        throw Error('Install Claude Code with plugin eval support')
      throw result.error
    }
    const reportFile = join(out, 'result.json')
    if (existsSync(reportFile)) {
      const report = JSON.parse(readFileSync(reportFile, 'utf8'))
      for (const entry of report.cases ?? []) {
        const score = entry.aggregates?.score
        if (typeof score === 'number') {
          const outcome = score >= threshold ? 'PASS' : 'FAIL'
          console.log(outcome + ' ' + entry.name + ' (' + score.toFixed(2) + ')')
        }
      }
    }
    console.log(`Eval reports: ${out}`)
    return result.status ?? 1
  } finally {
    rmSync(plugin, { recursive: true, force: true })
  }
}

module.exports = { parseSuite }
if (require.main === module) {
  try {
    process.exitCode = main(process.argv.slice(2))
  } catch (error) {
    console.error(error.message)
    process.exitCode = 1
  }
}
