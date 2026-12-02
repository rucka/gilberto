import { basename, join, relative, sep } from 'node:path'
import type { ImportConfig } from './config.js'
import { isDenied } from './deny.js'
import { textDiff } from './diff.js'
import { type Fs } from './fs.js'
import { matchesAny } from './glob.js'
import { normalizeFrontmatter, renderDocument, splitFrontmatter } from './frontmatter.js'

export type Action = 'create' | 'update' | 'skip' | 'denied'

export interface PlanEntry {
  source: string
  target: string
  action: Action
  reason: string
  diff?: string
  content?: string
}

export interface Plan {
  entries: PlanEntry[]
  warnings: string[]
}

export class ImportError extends Error {}

const slash = (p: string): string => p.split(sep).join('/')

interface Walk {
  fs: Fs
  root: string
  found: string[]
  escaped: string[]
}

function walk(w: Walk, dir: string): void {
  const { fs, root, found, escaped } = w
  for (const e of fs.readdir(dir)) {
    const full = join(dir, e.name)
    if (e.isSymlink) {
      const real = fs.realpath(full)
      if (real !== root && !real.startsWith(root + sep)) escaped.push(slash(relative(root, full)))
      else if (!fs.isDir(real)) found.push(slash(relative(root, full)))
    } else if (e.isDir) walk(w, full)
    else found.push(slash(relative(root, full)))
  }
}

function targetFor(rel: string, topics: Record<string, string>): string | undefined {
  const folder = Object.keys(topics)
    .filter(k => rel.startsWith(`${k}/`))
    .sort((a, b) => b.length - a.length)[0]
  return folder === undefined
    ? undefined
    : `intelligence/${topics[folder]}/${rel.slice(folder.length + 1)}`
}

function resolveRoot(cfg: ImportConfig, fs: Fs): string {
  if (!fs.isDir(cfg.source))
    throw new ImportError(`source path missing or not a directory: ${cfg.source}`)
  try {
    return fs.realpath(cfg.source)
  } catch (e) {
    throw new ImportError(`source path unreadable: ${cfg.source} (${(e as Error).message})`)
  }
}

function planFile(
  fs: Fs,
  f: { abs: string; rel: string; target: string; dest: string },
): PlanEntry {
  const { abs, rel, target, dest } = f
  const raw = fs.read(abs)
  let content = raw
  if (rel.endsWith('.md')) {
    const { data, body } = splitFrontmatter(raw)
    const date = fs.mtime(abs).toISOString().slice(0, 10)
    content = renderDocument(
      normalizeFrontmatter(data, { title: basename(rel, '.md'), date }),
      body,
    )
  }
  if (!fs.exists(dest))
    return { source: rel, target, action: 'create', reason: 'new file', content }
  const existing = fs.read(dest)
  if (existing === content) return { source: rel, target, action: 'skip', reason: 'unchanged' }
  return {
    source: rel,
    target,
    action: 'update',
    reason: 'target exists, content differs',
    diff: textDiff(existing, content),
    content,
  }
}

export function buildPlan(cfg: ImportConfig, fs: Fs): Plan {
  const root = resolveRoot(cfg, fs)
  const w: Walk = { fs, root, found: [], escaped: [] }
  walk(w, root)

  const entries: PlanEntry[] = w.escaped.sort().map(s => ({
    source: s,
    target: '',
    action: 'skip' as const,
    reason: 'symlink escapes source root',
  }))
  const targets = new Map<string, string>()
  const selected = w.found
    .sort()
    .filter(r => matchesAny(r, cfg.include) && !matchesAny(r, cfg.exclude))

  for (const rel of selected) {
    const target = targetFor(rel, cfg.topics)
    if (isDenied(rel, cfg.deny))
      entries.push({
        source: rel,
        target: '',
        action: 'denied',
        reason: 'matches secrets deny-list',
      })
    else if (target === undefined)
      entries.push({
        source: rel,
        target: '',
        action: 'skip',
        reason: 'no topic mapping for folder',
      })
    else {
      const prev = targets.get(target)
      if (prev !== undefined)
        throw new ImportError(`topic mapping collision: ${prev} and ${rel} -> ${target}`)
      targets.set(target, rel)
      entries.push(
        planFile(fs, { abs: join(root, rel), rel, target, dest: join(cfg.vault, target) }),
      )
    }
  }
  return { entries, warnings: selected.length === 0 ? ['no files matched include globs'] : [] }
}

export function renderReport(plan: Plan): string {
  const lines = plan.entries.map(e => {
    const head = `${e.action.padEnd(6)} ${e.source} -> ${e.target || '-'} (${e.reason})`
    return e.diff === undefined ? head : `${head}\n${e.diff.replace(/^/gm, '    ')}`
  })
  return [...plan.warnings.map(w => `warning: ${w}`), ...lines].join('\n')
}

export function applyPlan(plan: Plan, cfg: ImportConfig, fs: Fs): string[] {
  const written: string[] = []
  for (const e of plan.entries)
    if ((e.action === 'create' || e.action === 'update') && e.content !== undefined) {
      fs.write(join(cfg.vault, e.target), e.content)
      written.push(e.target)
    }
  return written
}
