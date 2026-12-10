# @gilberto/website

The gilberto documentation site (Next.js + Fumadocs).

## Scripts

| Script                | What it does                                                   |
| --------------------- | -------------------------------------------------------------- |
| `pnpm dev`            | local dev server                                               |
| `pnpm test`           | vitest (units, contracts) + Playwright component tests (`ct`)  |
| `pnpm build`          | static export to `out/` + generated `out/_redirects`           |
| `pnpm e2e`            | build, serve `out/` statically, smoke and axe specs, Chromium  |
| `pnpm docs:staleness` | exit 1 when docs drift from skills/CLI sources, with the list  |

## Hosting

The site is a static export (`output: 'export'`) deployed to Cloudflare Pages by direct upload
(`wrangler pages deploy out`). Redirects are authored only in `redirects.mjs`; the build writes
`out/_redirects` from it. Search is a build-time Orama index (`/search.json`) queried in the browser.

## Enable deploys (maintainer, once)

Deploy workflows are gated: until step 4 they skip and CI stays green.

1. Create the Cloudflare Pages project: Workers & Pages → Create → Pages → Direct Upload, production
   branch `main`.
2. Create an API token with the Pages edit permission and read the account id.
3. Add repository secrets (Settings → Secrets and variables → Actions → Secrets):
   - `CLOUDFLARE_API_TOKEN`: the token
   - `CLOUDFLARE_ACCOUNT_ID`: the account id
4. Add repository variables (same page → Variables): `CF_PAGES_PROJECT` = the project name, then
   `WEBSITE_DEPLOY_ENABLED` = `true`.
5. Replace the `*.pages.dev` placeholder in `lib/site.ts` and `scripts/workflows/deploy-website.sh`
   with the real project URL (or set `NEXT_PUBLIC_SITE_URL`).

Then:

- **Preview**: every same-repo PR touching `apps/website/**` or `packages/brand/**` deploys with
  `--branch <pr-branch>`; the URL is posted (and updated) on the PR and shows as the
  `Website Preview` deployment. Fork PRs skip: they get no secrets.
- **Production**: a final release deploys it, or run **Deploy Website (production)** manually
  (Actions → workflow dispatch); it refuses any ref other than `main`.
- **Local**: `CLOUDFLARE_API_TOKEN=… CLOUDFLARE_ACCOUNT_ID=… CF_PAGES_PROJECT=… scripts/workflows/deploy-website.sh --prod --dry-run`.
