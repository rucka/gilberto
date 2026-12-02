import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { parseConfig } from './src/config.js'
import { nodeFsImpl } from './src/fs.js'
import { registerTopics, renderTopicReport } from './src/topics.js'
import { applyPlan, buildPlan, renderReport } from './src/plan.js'

export function run(argv: string[], out: (s: string) => void = console.log): number {
  const cfgPath = argv.find(a => !a.startsWith('--'))
  if (!cfgPath) {
    out('usage: import-intelligence <config.json> [--dry-run | --apply]')
    return 2
  }
  const apply = argv.includes('--apply')
  if (apply && argv.includes('--dry-run')) {
    out('error: --apply and --dry-run are mutually exclusive')
    return 2
  }
  try {
    const cfg = parseConfig(JSON.parse(readFileSync(cfgPath, 'utf8')))
    const plan = buildPlan(cfg, nodeFsImpl)
    out(renderReport(plan))
    if (apply) out(`applied: ${applyPlan(plan, cfg, nodeFsImpl).length} file(s)`)
    else out('dry-run: nothing written (use --apply)')
    const topics = registerTopics(cfg, { vault: cfg.vault, dryRun: !apply })
    out(renderTopicReport(topics))
    return topics.exitCode
  } catch (e) {
    out(`error: ${(e as Error).message}`)
    return 1
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) process.exit(run(process.argv.slice(2)))
