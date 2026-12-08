# @gilberto/brand

Private workspace package (never published): design tokens, React components and Tailwind preset for gilberto surfaces. See [BRAND.md](./BRAND.md).

Exports: `.` (tokens + components), `./tokens.css`, `./tailwind-preset`.

```bash
pnpm --filter @gilberto/brand ts:check
pnpm --filter @gilberto/brand test   # vitest + Playwright ct (needs: pnpm exec playwright install chromium)
pnpm --filter @gilberto/brand dev    # gallery
```
