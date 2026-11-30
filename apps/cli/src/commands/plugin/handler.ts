import { installPlugin, PluginInstallError, type InstallResult } from './install.js'
import { marketplaceHas } from './marketplace.js'
import { assertVault, readRows } from './registry.js'
import { removePlugin } from './remove.js'
import { updatePlugin } from './update.js'
import { disablePlugin, enablePlugin } from './toggle.js'
import { resolveSource } from './source.js'
import type { CommandDeps } from '../types.js'
import type { PluginCommandConfig } from './parser.js'

const skillsHint = ({ name, skills }: InstallResult, deps: CommandDeps): string[] => {
  if (!skills.length) return []
  return [
    marketplaceHas(name, deps.env)
      ? `${name}: skills present (marketplace)`
      : `${name}: skills not copied, run: /plugin install ${name}`,
  ]
}

function install(config: PluginCommandConfig, deps: CommandDeps): void {
  const [arg] = config.args
  if (!arg) throw new Error('plugin install: missing <name|repo-url>')
  const source = resolveSource(arg, deps.env['GILBERTO_PLUGINS_DIR'])
  const failures: string[] = []
  try {
    for (const dir of source.dirs) {
      try {
        const r = installPlugin(deps.cwd, dir, {
          force: config.force,
          dryRun: config.dryRun,
          source: arg,
        })
        const verb = r.dryRun ? 'would install' : 'installed'
        deps.write(`${verb} ${r.name} ${r.version}\n`)
        for (const f of r.files) deps.write(`  ${f}\n`)
        for (const h of skillsHint(r, deps)) deps.write(`${h}\n`)
      } catch (e) {
        if (!(e instanceof PluginInstallError) || source.dirs.length === 1) throw e
        failures.push(e.message)
        deps.logger.error(e.message)
      }
    }
  } finally {
    source.cleanup()
  }
  if (failures.length) throw new Error(`${failures.length} plugin(s) failed to install`)
}

function remove(config: PluginCommandConfig, deps: CommandDeps): void {
  const [name] = config.args
  if (!name) throw new Error('plugin remove: missing <name>')
  const r = removePlugin(deps.cwd, name, { purge: config.purge, dryRun: config.dryRun })
  deps.write(`${r.dryRun ? 'would remove' : 'removed'} ${r.name}\n`)
  for (const f of r.removed) deps.write(`  ${f}\n`)
  for (const w of r.warnings) deps.logger.warn(w)
  for (const f of r.kept) deps.logger.warn(`kept modified file (use --purge to delete): ${f}`)
}

function update(config: PluginCommandConfig, deps: CommandDeps): void {
  const [name] = config.args
  assertVault(deps.cwd)
  const names = name
    ? [name]
    : readRows(deps.cwd)
        .filter(r => r.enabled)
        .map(r => r.name)
  const bundledRoot = deps.env['GILBERTO_PLUGINS_DIR']
  const would = config.dryRun ? 'would ' : ''
  let failed = 0
  for (const n of names) {
    try {
      const r = updatePlugin(deps.cwd, n, { dryRun: config.dryRun, bundledRoot })
      if (r.upToDate) deps.write(`${r.name} up to date\n`)
      else {
        deps.write(`${would}update ${r.name} ${r.version}\n`)
        for (const c of r.changes) deps.write(`  ${would}${c.kind} ${c.path}\n`)
      }
      for (const w of r.warnings) deps.logger.warn(w)
    } catch (e) {
      if (name) throw e
      failed++
      deps.logger.error((e as Error).message)
    }
  }
  if (failed) throw new Error(`${failed} plugin(s) failed to update`)
}

function list(deps: CommandDeps): void {
  assertVault(deps.cwd)
  const rows = readRows(deps.cwd)
  if (!rows.length) return deps.write('no plugins installed\n')
  for (const r of rows) deps.write(`${r.name} ${r.version} ${r.enabled ? 'enabled' : 'disabled'}\n`)
}

function toggle(config: PluginCommandConfig, deps: CommandDeps): void {
  const [name] = config.args
  const on = config.action === 'enable'
  if (!name) throw new Error(`plugin ${config.action}: missing <name>`)
  const run = on ? enablePlugin : disablePlugin
  const r = run(deps.cwd, name, { dryRun: config.dryRun })
  if (!r.changed) return deps.write(`already ${on ? 'enabled' : 'disabled'}\n`)
  const verb = config.action
  deps.write(`${r.dryRun ? `would ${verb}` : `${verb}d`} ${r.name}\n`)
  for (const m of r.moves) deps.write(`  ${m}\n`)
  for (const w of r.warnings) deps.logger.warn(w)
}

export const handlePluginCommand = async (
  config: PluginCommandConfig,
  deps: CommandDeps,
): Promise<void> => {
  switch (config.action) {
    case 'install':
      return install(config, deps)
    case 'remove':
      return remove(config, deps)
    case 'list':
      return list(deps)
    case 'enable':
    case 'disable':
      return toggle(config, deps)
    case 'update':
      return update(config, deps)
    default: {
      const unreachable: never = config.action
      throw new Error(`unknown plugin action: ${String(unreachable)}`)
    }
  }
}
