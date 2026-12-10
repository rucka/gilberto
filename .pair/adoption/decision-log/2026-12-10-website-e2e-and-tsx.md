# Decision: Website Playwright e2e + axe sweep, tsx for docs-staleness

## Date

2026-12-10

## Status

Active

## Category

Tooling Preference

## Context

Story #227. `tech-stack.md` allowed Playwright website E2E "only if/when complexity warrants"; the site now has a landing page, legacy redirects, client search and `/llms.txt`, which component tests cannot cover. The docs-staleness check needs a TypeScript script runner.

> Amended by [2026-12-10-website-cloudflare-pages](2026-12-10-website-cloudflare-pages.md): e2e serves the static `out/`, not `next start`; redirects are asserted on `out/_redirects`.

## Decision

- `@playwright/test` (pinned to the lockfile's Playwright, 1.62.1) runs `apps/website` e2e: production build + `next start`, Chromium only, retries 1, every non-localhost request aborted and failing the test.
- `@axe-core/playwright` sweeps landing, docs home and one guide in light and dark against WCAG 2.1 AA (`wcag2a`, `wcag2aa`, `wcag21a`, `wcag21aa`).
- `tsx` runs `lib/docs-staleness-check.ts` (`pnpm --filter @gilberto/website docs:staleness`).
- CI runs both after `pnpm quality-gate:ci`, reusing the cached Chromium.

## Alternatives Considered

- **Component tests only**: cannot exercise redirects, server routes or real search.
- **Multi-browser e2e**: slower CI for a docs site; Chromium matches the ct setup.
- **node --experimental-strip-types instead of tsx**: needs `.ts` import extensions and tsconfig changes; tsx was already in the lockfile.

## Consequences

CI time grows by one production build plus 12 e2e tests. A new docs page with an axe violation in the sampled pages, a drift between skills/CLI and docs, or a broken redirect fails CI.

## Adoption Impact

- `adoption/tech/tech-stack.md` (Testing): Playwright e2e + axe adopted for the website; tsx as script runner.
