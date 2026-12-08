# ADL — Brand Identity: Reuse pair's Brand System, New Palette

**Date:** 2026-12-08
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `packages/brand`, `.pair/adoption/tech/ux-ui.md` (Brand Identity), `.pair/adoption/product/subdomain/distribution-onboarding.md`

## Context

Brand identity was planned as a dedicated Claude Design study (curated brief, ≥2 concept iterations). Epic #29 is rewritten: pair already ships a tested brand system (`@pair/brand`: tokens, Tailwind preset, React components, a11y tests).

## Decision

- Port `@pair/brand` into `packages/brand` as private `@gilberto/brand`; rename `pair` to `gilberto` (variables `--gilberto-*`, classes, exports). Typography (Plus Jakarta Sans + JetBrains Mono) and component API are kept.
- New palette, not pair's: warm amber primary + deep indigo secondary, warm off-white / near-black neutrals (PRD §9 "warmth + structure"). Exact hues fixed by the AA contrast test. Pair blue `#0062FF` and teal `#00D1FF` are forbidden (test).
- Claude Design study dropped. Revisits `ux-ui.md` Brand Identity.
- Package is private: no changeset, never published (npm scope not owned, see 2026-10-29-npm-scope-foomakers).
- Playwright ct (Chromium only) with axe in light/dark runs inside `pnpm quality-gate:ci`; CI installs Chromium.
- pair's oxlint config not ported: gilberto eslint/prettier/ts-config apply (2026-05-21-verbatim-from-pair-tooling).
- Not ported: Logo, ToolLogos (no gilberto mark yet).

## Consequences

- One brand system for website, CLI banner and README; changes land in `colors.ts` (+ this ADL if the palette changes).
- CI gains a Chromium install step (time cost; browsers cached).
- Logo system and OG card remain open (follow-up stories).

## When to revisit

- A designed logo/illustration set is commissioned.
- Palette fails AA after a token change (test fails first).
- pair changes component API in a way worth re-syncing.

## References

- Story: rucka/gilberto#216 · Epic: #29
- Source: `~/projects/pair/packages/brand`
