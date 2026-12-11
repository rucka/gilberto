# @gilberto/website

The gilberto documentation site (Next.js + Fumadocs).

## Scripts

| Script                | What it does                                                  |
| --------------------- | ------------------------------------------------------------- |
| `pnpm dev`            | local dev server                                              |
| `pnpm test`           | vitest (units, contracts) + Playwright component tests (`ct`) |
| `pnpm build`          | static export to `out/` + generated `out/_redirects`          |
| `pnpm e2e`            | build, serve `out/` statically, smoke and axe specs, Chromium |
| `pnpm docs:staleness` | exit 1 when docs drift from skills/CLI sources, with the list |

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
5. Attach the custom domain to Cloudflare Pages. The canonical URL defaults to
   `https://gilberto.foomakers.com`. Set `NEXT_PUBLIC_SITE_URL` at build time for other destinations.

Then:

- **Preview**: every same-repo PR touching `apps/website/**` or `packages/brand/**` deploys with
  `--branch <pr-branch>`; the URL is posted (and updated) on the PR and shows as the
  `Website Preview` deployment. Fork PRs skip: they get no secrets.
- **Production**: a final release deploys it, or run **Deploy Website (production)** manually
  (Actions → workflow dispatch); it refuses any ref other than `main`.
- **Local**: `CLOUDFLARE_API_TOKEN=… CLOUDFLARE_ACCOUNT_ID=… CF_PAGES_PROJECT=… scripts/workflows/deploy-website.sh --prod --dry-run`.

## Localizing the website

English remains at `/` and `/docs`. Italian, Spanish, German and French use `/it`, `/es`, `/de` and `/fr`. Cloudflare Pages serves the same static export for all five languages. The locale switcher keeps the current page. Pages awaiting translation show a notice and the English text.

- Edit landing copy in `lib/landing-copy.ts` and navigation or search labels in `lib/locales.ts`.
- For a source such as `content/docs/getting-started/install.mdx`, add `content/translations/getting-started/install.it.mdx`. Keep the same slug and preserve commands, flags, product names and file paths.
- Set `sourceRevision` to the first 12 hexadecimal characters of the English file’s SHA-256 hash after checking the translation against the current source. Use `shasum -a 256 content/docs/getting-started/install.mdx` to get that hash. Keep the revision unchanged until a reviewer checks the update.
- Use relative-to-origin links such as `/docs/getting-started/quickstart` for the matching page in the current locale. Use the full English URL when intentionally referring readers to the English edition.
- Run `pnpm --filter @gilberto/website docs:translations` to see coverage and stale files. CI publishes the report with its docs staleness check. Missing translations fall back to English and stay visible in the report.

The first translated sections cover the landing, documentation home, Getting Started, installation and the quickstart. Review remaining pages in batches and check the exported routes before publishing.

Keep `gilberto`, `Claude Code`, command names and paths unchanged. Use `vault` in all languages and use the existing localized names for installation and quickstart. Check terminology against the neighboring pages and verify commands and links in the preview before merging. CI publishes the resulting static export through the existing website workflow.
