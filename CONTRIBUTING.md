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

## Temporary test fixtures

Test-only allocations belong to the invocation that created them. Do not scan or remove
other tests' temporary paths by name, age or prefix. Never point a test at a real vault,
active assistant runtime, shared cache, or external account. Use a unique disposable root. Allocate in a test or setup hook, not during module collection.

| Allocator or suite                                                                                  | Owner and teardown                                                                                                                                                  |
| --------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| CLI install `wizard/test-utils/index.ts` (`tmpRoot`, 14 test files at baseline)                     | `apps/cli` test-file fixture registry; register at allocation, dispose in Vitest `afterAll`.                                                                        |
| CLI plugin `testkit.ts` (`makeVault`, `makePlugin` default parent; 20 consumer files)               | Registry; explicit `makePlugin(..., parent)` borrows its parent, whose allocator owns cleanup.                                                                      |
| Plugin handler, source, manifest, marketplace, registry, update and cleanup tests                   | Registry for each inline root, including outer `cleanup-tmp-` and nested roots. Production `resolveSource` temporary clones retain their existing explicit cleanup. |
| Shell hook dispatcher tests                                                                         | Registry; wait until test-owned detached process groups have exited before removing roots; preserve on unconfirmed release.                                         |
| Other CLI tests (release scripts and prettier probe)                                                | Registry for confirmed leaked inline roots. Existing explicit `finally`/`afterAll` for anatomy and registry contract tests remains.                                 |
| Website docs staleness and docs IA                                                                  | `apps/website` test-file fixture registry; translation coverage already uses explicit `finally`.                                                                    |
| Python connector GitHub `test_fetch.py`, core `test_backup_restore.py`, and skill `synthetic_vault` | pytest `tmp_path`/runner manages their temporary bases and retention. Use a private `--basetemp` in repeat/overlap probes.                                          |
| Status / restore / fetch `agent-*` directory prefixes from disk audit                               | No tracked allocator for these exact prefixes found at the baseline. Do not infer ownership or purge historical directories.                                        |

Example from a CLI Vitest file (the setup file registers file-level teardown):

```ts
import { fixtures, ownedTempRoot } from './test-utils/owned-temp.js'
import { it } from 'vitest'

it('uses a synthetic fixture', () => {
  const root = ownedTempRoot('example-')
  // Register cleanup immediately, before assertions or subsequent setup can fail.
  fixtures.releaseBeforeRemoval(root, async () => {
    // Await the close/stop of resources owned by this fixture here.
  })
  // Populate the synthetic root and run assertions. Teardown also runs on failure.
  // To deliberately keep diagnostic evidence: fixtures.retain(root)
})
```

The shared `OwnedTempFixtures` tracks exact newly created paths and filesystem identity,
checks that the path is still the directory it allocated, and never follows symlinks when
removing it. Releases finish before any deletion. A retained or unsafe root protects its owned
ancestors and descendants. Missing roots are harmless; independent cleanup continues even if an owned release or removal fails,
and Vitest reports cleanup errors without replacing the test's original failure.
Retained evidence must be reported separately and cleaned only with a later explicit decision.

Run repeated/overlapping tests against a private temporary base and compare all entries,
directory counts and allocated disk blocks before and after. Exclude only explicit retained
paths; report runner caches and deliberately retained evidence separately. Child-probe Vitest suites validate success,
assertion/setup failures and peer isolation without touching existing temporary directories.
A forcibly killed process cannot promise teardown: preserve its state for investigation.
Unrelated migration fixtures and historical QA leftovers are not garbage-collected by this contract.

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
