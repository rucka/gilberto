# Contributing to gilberto

> Draft — expanded incrementally as the project matures.

## Workflow

Single-contributor (Gianluca) on Kanban — see [way-of-working.md](.pair/adoption/tech/way-of-working.md). External contributors: open an issue first; PRs welcome after alignment.

## Committing

gilberto enforces [Conventional Commits](https://www.conventionalcommits.org/) via commitlint + Husky.

### Format

```text
<type>(<scope>): <subject> [#<issue>]
```

- **type** — one of: `feat`, `fix`, `docs`, `chore`, `refactor`, `test`, `build`, `ci`, `perf`, `style`
- **scope** — one of: `cli`, `dataset`, `website`, `plugin`, `docs`, `infra`
- **subject** — imperative, lowercase, ≤72 chars, no trailing period; sacrifice grammar for concision
- **issue ref** — `(#NNN)` inline when useful; `Closes #NNN` in body for auto-close on merge

### Examples

- `feat(infra): bootstrap monorepo skeleton (#31)`
- `chore(infra): install husky 9 + commitlint deps (#33)`
- `fix(cli): handle missing GILBERTO_ROOT (#88)`
- `test(cli): cover wizard topic seeding (#45)`

### Merge commits

Merge commits (`Merge branch …`) bypass commitlint via the `ignores` rule.

## Hooks

Installed by Husky on `pnpm install` (`prepare` script):

| Hook         | Command                                                         | Purpose                                             |
| ------------ | --------------------------------------------------------------- | --------------------------------------------------- |
| `commit-msg` | `./tools/commitlint-config/bin/commitlint-check.sh --edit "$1"` | Reject non-conventional messages                    |
| `pre-commit` | `pnpm ts:check`                                                 | Fast type-check before commit                       |
| `pre-push`   | `pnpm quality-gate`                                             | Full gate (type + test + lint + format) before push |

### `--no-verify` bypass

Discouraged. Use only for true emergencies (e.g., shipping a hotfix when CI is broken). CI runs the same gate and is the mandatory fallback.

If you bypass, fix the underlying issue in the next commit. Repeated bypasses defeat the gate.

## Branching

`feat/<issue>-<slug>` from `main`. Short-lived; squash-merge; branch deleted post-merge. See [way-of-working.md](.pair/adoption/tech/way-of-working.md#branching).

## Pull Requests

Use [`.github/pull_request_template.md`](.github/pull_request_template.md). Body includes `Closes #<issue>` for auto-close.

Setup and scripts: [DEVELOPMENT.md](DEVELOPMENT.md). Releasing: [RELEASE.md](RELEASE.md).

## Skill tests

Skill tests run with pytest via workspace `tools/skill-tests` (part of `pnpm quality-gate`).

- Prerequisite: [uv](https://docs.astral.sh/uv/getting-started/installation/) (`brew install uv`); it provisions Python >=3.11 and pinned deps (`uv.lock`).
- Location: `plugins/<p>/skills/<s>/tests/test_*.py` (colocated; excluded from the marketplace package).
- Fixture `synthetic_vault`: tmp-dir vault skeleton (`inbox/`, `notes/`, `projects/`, `journal/`, `README.md`) from `tools/skill-tests/conftest.py`.
- Run: `pnpm --filter @gilberto/skill-tests test` or `pnpm test`.
- Coverage report: `tools/skill-tests/coverage/` (no threshold).
- No skill tests present: passes (pytest exit 5 mapped to 0).

## Behavioral skill evals

Eval suites live beside `SKILL.md` as `<skill>.eval.yaml`. Add prompts with both
trigger and near-miss cases. Include an outcome grader and keep deterministic
regex graders before model criteria. The initial ingest and reflect cases use
synthetic vault snapshots to check decisions without touching a real vault.

- `pnpm evals --validate-only` checks suite definitions in the quality gate,
  before releases, and in the manual and nightly Skill evals workflow.
- `pnpm evals --skill gilberto-process-ingest` runs one suite using a signed-in
  Claude Code with `claude plugin eval` support.
- `pnpm evals --changed` runs suites for changed skills, relative to
  `origin/main` by default. Override with `--base <ref>`.
- `pnpm evals --runs 3 --threshold 0.8 --max-cost-usd 5 --out /tmp/gilberto-evals`
  sets the sample count, minimum case score, spending limit and report directory.

Live runs check skill routing and outcomes. Reports are local. Exit codes
indicate success (0), failure (1), or budget limit (2). The build excludes
suite definitions from the npm package.

## Code of Conduct

TBD — until then, follow common sense: be kind, technical, specific.
