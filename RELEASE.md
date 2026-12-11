# Release

Source of truth: [ADL 2026-11-02-release-process](.pair/adoption/decision-log/2026-11-02-release-process.md). Dev setup: [DEVELOPMENT.md](DEVELOPMENT.md). Contribution rules: [CONTRIBUTING.md](CONTRIBUTING.md). Website copy: [contributing/development.mdx](apps/website/content/docs/contributing/development.mdx).

## Dispatch model

- Releases are dispatched by hand, never merge-triggered.
- `pnpm release <pre|rc|final> [--version X.Y.Z] [--dry-run]` prints the plan, then runs `gh workflow run version.yml`.
- `version.yml`: `changeset version`, `scripts/release-plan.js`, commit/tag, then dispatches `release.yml`.
- `release.yml`: quality gate, pack check, tarball install smoke, `scripts/publish.js`, GitHub Release, registry smoke.
- CI is authoritative: the local plan uses the same `plan()` but a refused plan never reaches CI.

```bash
pnpm release pre --dry-run       # print only: Release vX.Y.Z-pre.N (pre, base X.Y.Z) → npm next
pnpm release pre                 # dispatch version.yml channel=pre
pnpm release final --version 1.0.0
```

- Needs `gh` installed and authenticated; `--dry-run` does not.
- Only tags on `origin` count (no `origin`: local tags).
- Plan reads the local tree but CI releases `main`: refused unless `HEAD` equals freshly fetched `origin/main` (no `origin`: not checked). Also refused when `git status --porcelain` is non-empty (untracked included): CI ignores local changes.
- Refusal exits 1 with `Refused: <reason>`: `--version` not above the last final, backward channel, no pending changesets and no `--version`.

## Changesets

- Every user-facing PR carries `.changeset/<story>.md`.
- A PR with no release-relevant change takes the `no-changeset` label instead (enforced by the `changeset` CI check).
- 0.x: a breaking change is `minor`.
- Base version = `--version` or `apps/cli` version bumped by the highest pending bump (`major`/`minor`/`patch`).

## Channels

| Channel | Version       | npm dist-tag | Commit                               |
| ------- | ------------- | ------------ | ------------------------------------ |
| `pre`   | `X.Y.Z-pre.N` | `next`       | ephemeral, tag only                  |
| `rc`    | `X.Y.Z-rc.N`  | `next`       | ephemeral, tag only                  |
| `final` | `X.Y.Z`       | `latest`     | version commit + CHANGELOG on `main` |

- Forward-only `pre` → `rc` → `final`, skippable.
- A prerelease never moves `latest`.
- No cleanup step: prereleases stay on npm.
- GitHub Release body = the `## <version>` section of `apps/cli/CHANGELOG.md` (`scripts/release-notes.js`); no section: `--generate-notes` with a `::warning::`.
- Website deploys only on `final`, after a successful publish and only when repo variable `WEBSITE_DEPLOY_ENABLED == 'true'` (separate job; a deploy failure does not undo the release). The site is a static export deployed to Cloudflare Pages (`wrangler pages deploy`, secrets `CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID`, variable `CF_PAGES_PROJECT`; setup in [apps/website/README.md](apps/website/README.md)). `deploy-website.yml` stays manually dispatchable.

## Version rules

- `--version` must be strictly above the last final tag.
- Fixed group: `gilberto` + `@foomakers/gilberto-vault-bootstrap` share one version; plugin manifests are unversioned.

## Workflows

- `.github/workflows/version.yml`: dispatch entry (inputs `channel`, `version`).
- `.github/workflows/release.yml`: publish, GitHub Release, website deploy on final.
- `.github/workflows/deploy-website.yml`: production docs deploy (manual or called by `release.yml`).
- `.github/workflows/changeset.yml`: PR changeset check.

## Secrets

- `NPM_TOKEN`: npm publish. Missing token: GitHub Release is still created, npm publish skipped with a warning.
- `GITHUB_TOKEN`: workflow default; no other secrets.

## Release verification

CI builds from the versioned tag. It packs the CLI and vault bootstrap once, checks their contents, and installs both tarballs into a temporary prefix. Before publish, it checks the installed CLI version and runs the bootstrap smoke against a temporary vault. The publish step uses those same tarballs.

After publication, the smoke matrix checks the npm dist-tag for both packages and runs the CLI from the registry on Linux and macOS with Node.js 22 and 24. It retries while npm makes a newly published version available.

If a run failed before either package was published, dispatch `release.yml` from `main` with the same tag. If npm accepted one package, inspect both versions in the registry before retrying.

## Rollback

- Not yet released: fix forward on `main`, dispatch a new prerelease.
- Bad prerelease: leave it (ADL: prereleases stay); dispatch the next `pre`/`rc`.
- Bad final: `npm deprecate gilberto@X.Y.Z "<reason>"`, move `latest` back with `npm dist-tag add gilberto@<good> latest`, then ship a patch final.
- Hotfix: branch off `main`, fix + changeset, merge, dispatch `final`.
