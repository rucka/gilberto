# ADL — Website Docs Theme: Brand Tokens Mapped onto Fumadocs 14

**Date:** 2026-12-09
**Status:** Accepted
**Type:** Non-architectural (ADL)
**Scope:** `apps/website` (`tailwind.config.ts`, `lib/fumadocs-theme.ts`, `lib/docs-layout.tsx`, `app/layout.tsx`, ct harness)

## Context

Story #218 themes the docs with `@gilberto/brand`. Catalog pins fumadocs 14.7.7, whose colors are `hsl(var(--fd-*) / alpha)` triplets, not hex.

## Decision

- Keep fumadocs 14. `createPreset({ preset })` receives light/dark triplets derived from `LIGHT`/`DARK` (`@gilberto/brand/colors`), so `colors.ts` stays the single source. Mapping: `muted`, `secondary`, `accent`, `border` -> palette `border`; `muted-foreground` -> `muted`; `card`, `popover` -> `bg`; `ring` -> `primary`.
- Fonts via `next/font/google` as `--font-jakarta` / `--font-jetbrains`; Tailwind `font-sans`/`font-mono` read them with the brand family as fallback.
- Theme: fumadocs `RootProvider` (next-themes), class attribute, `system` default.
- Fumadocs 14 built-in theme switch and `githubUrl` menu render unlabeled buttons (axe `button-name`). Built-in switch disabled; a labeled fumadocs `ThemeToggle` and a GitHub link live in `nav.children`. The brand `ThemeToggle` is not used (fixed top-right, collides with the nav).
- ct (Chromium) mounts `DocsLayout` with a fixture tree and `next/link`/`next/navigation` mocks; `test` = `vitest run && pnpm ct`.

## When to revisit

- fumadocs upgrade (separate story): drop the nav.children workaround if labels are fixed upstream.

## References

- Story: rucka/gilberto#218 · Epic: #29
