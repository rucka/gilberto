# Development

Release process: [RELEASE.md](RELEASE.md). Contribution rules: [CONTRIBUTING.md](CONTRIBUTING.md). Website copy: [contributing/development.mdx](apps/website/content/docs/contributing/development.mdx).

## Setup

- Node >= 22.12, pnpm 10 (`packageManager` pinned), uv (plugin tests).

```bash
pnpm install
pnpm build
```

## Workspace map

| Path                       | Role                                          |
| -------------------------- | --------------------------------------------- |
| `apps/cli`                 | `gilberto` npm CLI (install/update/status/plugin) |
| `apps/website`             | docs site                                     |
| `packages/vault-bootstrap` | vault anatomy, pillars, hooks                 |
| `packages/brand`           | brand assets                                  |
| `plugins/*`                | marketplace plugins (skills)                  |
| `tools/*`                  | shared lint/format/TS/commit configs, skill tests |
| `scripts/`                 | release and repo hygiene scripts              |

## Scripts

| Command                  | Does                                       |
| ------------------------ | ------------------------------------------ |
| `pnpm build`             | turbo build                                |
| `pnpm test`              | turbo tests (vitest)                       |
| `pnpm lint`              | turbo lint                                 |
| `pnpm ts:check`          | type check                                 |
| `pnpm quality-gate`      | full local gate (also the pre-push hook)   |
| `pnpm release`           | release dispatch helper, see RELEASE.md    |
| `pnpm --filter <pkg> dev` | run one package                            |

## Quality gate

- `pnpm quality-gate`: ts:check, test, lint, prettier, markdownlint, hygiene check. CI runs `quality-gate:ci`.
- Hooks: `pre-commit` ts:check, `pre-push` quality-gate, `commit-msg` commitlint.

## Testing

- Vitest, co-located `*.test.ts`; TDD (failing test first).
- CLI: temp-dir fixtures; `pnpm cli:smoke` for the packed binary.
- Website: `pnpm --filter @gilberto/website e2e`.
