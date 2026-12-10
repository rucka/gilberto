# ADL — Website: Static Export on Cloudflare Pages (replaces Vercel)

**Date:** 2026-12-10
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `apps/website`, `scripts/workflows/deploy-website.sh`, `.github/workflows/{website-preview-deploy,deploy-website}.yml`
**Supersedes:** the Vercel hosting decisions (`infrastructure.md` "Website: Vercel", Vercel secrets, `vercel.json`)
**Amends:** [2026-12-10-website-e2e-and-tsx](2026-12-10-website-e2e-and-tsx.md): e2e serves `out/`, not `next start`

## Context

Story #247. Hosting should be free, vendor-light and previewable per PR.

## Decision

- `output: 'export'`: static site in `apps/website/out/`, no server runtime.
- Cloudflare Pages by direct upload: `wrangler pages deploy out --project-name $CF_PAGES_PROJECT --branch <ref>` from Actions (keeps the `WEBSITE_DEPLOY_ENABLED` gate, the main-ref guard and the final-only release coupling). Secrets `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`; variable `CF_PAGES_PROJECT`.
- Preview: same-repo PRs only, `--branch <pr-branch>`, URL upserted as a PR comment (marker `<!-- website-preview -->`). Fork PRs skip.
- Redirects: authored only in `redirects.mjs`; the build writes `out/_redirects` (Next `redirects` removed). Contract test: format, order, no duplicate source, Cloudflare limits (100 static / 2000 total).
- Search: build-time Orama index at `/search.json` (`staticGET`, `force-static`), client type `static`; `app/api/search` removed. `llms.txt` / `llms-full.txt` are `force-static`.
- e2e: Playwright serves `out/` with `scripts/serve-out.mjs` (clean URLs, no redirects). Redirects are asserted as the generated file plus served targets, not followed.
- `SITE_URL` default is a `*.pages.dev` placeholder.

## Alternatives Considered

- **Pages Git integration**: loses the gate, guard and release coupling.
- **Committed `public/_redirects`**: needs a drift test; generating keeps one source.
- **`wrangler pages dev out` for e2e**: honors `_redirects` but heavier.

## Consequences

Static export forbids `headers`, `rewrites`, middleware and server routes: the build fails loudly. Redirect behavior is verified only on the file, first live on the first preview deploy. Rollback: revert the PR.

## External-pending (manual)

Create the Pages project, set the secrets and variable, enable `WEBSITE_DEPLOY_ENABLED`, replace the placeholder URL, remove the Vercel project.
