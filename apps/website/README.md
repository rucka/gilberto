# @gilberto/website

The gilberto documentation site (Next.js + Fumadocs).

## Scripts

| Script                | What it does                                                   |
| --------------------- | -------------------------------------------------------------- |
| `pnpm dev`            | local dev server                                               |
| `pnpm test`           | vitest (units, contracts) + Playwright component tests (`ct`)  |
| `pnpm e2e`            | production build + `next start`, smoke and axe specs, Chromium |
| `pnpm docs:staleness` | exit 1 when docs drift from skills/CLI sources, with the list  |

## Enable deploys (maintainer, once)

Deploy workflows are gated: until step 4 they skip and CI stays green.

1. Create the Vercel project: import the repo in Vercel, set **Root Directory** to `apps/website`,
   framework Next.js. `vercel.json` supplies install and build commands.
2. Read the IDs: run `vercel link` from the repo root; `.vercel/project.json` holds `orgId` and
   `projectId` (do not commit it).
3. Add repository secrets (Settings → Secrets and variables → Actions → Secrets):
   - `VERCEL_TOKEN`: a Vercel access token
   - `VERCEL_ORG_ID`: the `orgId`
   - `VERCEL_PROJECT_ID`: the `projectId`
4. Add the repository variable `WEBSITE_DEPLOY_ENABLED` = `true` (same page → Variables).

Then:

- **Preview**: every PR touching `apps/website/**` or `packages/brand/**` deploys a preview; its URL
  shows on the PR as the `Website Preview` deployment and in the job summary.
- **Production**: run **Deploy Website (production)** manually (Actions → workflow dispatch); it
  refuses any ref other than `main`.
