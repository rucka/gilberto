# Infrastructure

## Hosting

- CLI: npm registry (`gilberto`)
- Website: static export on Cloudflare Pages (direct upload via wrangler) — [ADL](../decision-log/2026-12-10-website-cloudflare-pages.md)
- Source: `github.com/rucka/gilberto`
- No application backend; no database hosting

## CI/CD

- GitHub Actions
- `ci.yml` on PR + main: install · type-check · lint · format-check · test · build
- `version.yml` (dispatch: channel pre/rc/final) → version + tag → dispatches `release.yml` (build from tag · npm publish · GitHub Release · smoke) — [ADL](../decision-log/2026-11-02-release-process.md)
- Cache: pnpm store + turbo
- Merge gate: `pnpm quality-gate`

## Release & Distribution

- SemVer via Changesets; release dispatch-only
- CLI on npm as `gilberto` + `@foomakers/gilberto-vault-bootstrap` (fixed group): finals on `latest`, pre/rc on `next`
- Website deploys to Cloudflare Pages on final release (gated by `WEBSITE_DEPLOY_ENABLED`)
- Marketplaces: Claude Code (primary) · self-hosted `marketplace.json` · skills.sh · Codex (best-effort)
- Alt installers post-v1: `curl ... | sh`, Homebrew

## Environments

- dev: developer machine (`gilberto install --dry-run` reads source directly)
- prod: end-user machines (each `$GILBERTO_ROOT` independent)
- No staging (Cloudflare Pages PR previews via `--branch` substitute)

## Secrets

- No central secret store
- OAuth tokens/secrets in OS keychain (fallback `~/.config/gilberto/secrets/`, outside the vault) — see [ADR-0003](adr/0003-connector-plugins.md)
- CI: `NPM_TOKEN`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` as repo secrets (`CF_PAGES_PROJECT` as repo variable)
- No telemetry by default (opt-in only post-v1)

## User-Side Scheduling

- macOS: launchd plists (user-scope LaunchAgents)
- Linux: systemd user units in `~/.config/systemd/user/` (primary), cron fragments in `~/.config/gilberto/scheduler/` merged into the user crontab on activation (fallback); backend detected, not configured (#302)
- Cadences: 07:00 morning-briefing · 22:00 reflect-day · Sun 22:00 · 1st-of-month · Jan 1 · periodic `fetch`
- Override via `anatomy/preferences.md > ## Cadences`

## Backup & Recovery

- Vault: user-managed (Dropbox / iCloud / git)
- Pre-upgrade snapshot via `gilberto-process-vault-migrate`; rollback supported
- Fork-on-write preserves user customizations across `gilberto update`
- No author-side backup of user data

## Monitoring (Post-Launch)

- GitHub stars / forks (weekly)
- npm install count (weekly)
- Issue triage weekly; SLA: critical ≤1 week, others ≤1 month
- No APM (no backend)

## Security

- Data sovereignty: no data leaves user filesystem unless explicitly initiated
- OAuth2 to external providers; tokens user-managed
- pnpm lockfile integrity
- npm publish via short-lived token
- Dependabot enabled
- `pnpm audit` in CI

## DevOps

- No IaC (Cloudflare Pages project managed in the dashboard)
- No containers in v1
- Reproducibility via lockfile

## References

- [`../product/PRD.md`](../product/PRD.md) §13
- Peers: [`architecture.md`](architecture.md) · [`tech-stack.md`](tech-stack.md) · [`way-of-working.md`](way-of-working.md)
